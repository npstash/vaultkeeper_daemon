"""Unit tests of the admin command and of the systemd units."""
from __future__ import annotations

import configparser
import hashlib
import os
import re
from collections.abc import Sequence
from pathlib import Path

import pytest

import yaml
from peercred_rpc import PathKind

from fakes import FakeGuard
from vaultkeeper_daemon import admin
from vaultkeeper_daemon.admin import Admin, HostLayout, enrol, service_dropin, socket_dropin, tmpfiles_entry
from vaultkeeper_daemon.config import ConfigError, load_config, parse_config

PROJECT = Path(__file__).resolve().parent.parent
CONFIG = """\
recipient: vaultkeeper-example
socket: {path: /run/example-services/vaultkeeper.sock, group: example-services}
grants: {deploy_root: /srv/example/containers}
vaults:
  - {name: vault-example, path: /run/vk/vault-example, clone: /srv/example/vaults/vault-example}
  - {name: vault-other, path: /srv/example/vaults/vault-other}
"""


def test_service_dropin_binds_each_clone_and_loads_the_one_passphrase() -> None:
    lines = service_dropin(parse_config(CONFIG)).splitlines()
    assert lines[1] == "[Service]"
    assert [line for line in lines if line.startswith("LoadCredential")] == [
        "LoadCredentialEncrypted=credstore.vaultkeeper-example:"
        "/etc/credstore.encrypted/credstore.vaultkeeper-example.cred"]      # one credential for each vault
    assert [line for line in lines if line.startswith("BindReadOnlyPaths=")] == [
        "BindReadOnlyPaths=/srv/example/vaults/vault-example:/run/vk/vault-example",   # only a vault with a clone
        "BindReadOnlyPaths=-/srv/example/containers"]                                  # the deploy root, same path


def test_socket_dropin_and_tmpfiles_entry_give_the_host_values() -> None:
    config = parse_config(CONFIG)
    assert socket_dropin(config).splitlines()[1:] == [
        "[Socket]", "ListenStream=/run/example-services/vaultkeeper.sock", "SocketGroup=example-services"]
    assert tmpfiles_entry(config).splitlines()[-1] == "d /run/example-services 0750 root example-services -"
    with pytest.raises(ConfigError):
        socket_dropin(parse_config(CONFIG.replace("example-services}", "example-services, activation: bind}")))


class FakeCreds:
    """The command creds enrol: writes a key file of mode 0600, the .pub and the .inf; a request or an approval."""

    def __init__(self, code: int = 0, approve: bool = False) -> None:
        self.calls: list[list[str]] = []
        self.code = code
        self.approve = approve

    def __call__(self, argv: Sequence[str]) -> tuple[int, str]:
        self.calls.append(list(argv))
        if self.code:
            return self.code, ""
        home, name = Path(argv[2]), argv[4]
        key = home / f"clone.{name}.key"
        key.write_text("credstore-provider: systemd-creds\n")
        key.chmod(0o600)
        (home / "recipients").mkdir(exist_ok=True)
        for ext in (".pub", ".inf", ".master.enc") if self.approve else (".pub", ".inf"):
            (home / "recipients" / f"{name}{ext}").write_text("x")
        return 0, f"recipient\t{name}\nfingerprint\tSHA256:abc\nkey\tencrypted, key passphrase in systemd-creds\n"


def enrol_config(tmp_path: Path) -> str:
    return CONFIG.replace("/srv/example/vaults", str(tmp_path))


def test_enrol_runs_the_enrol_command_for_each_vault_without_a_key(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    done, new = tmp_path / "vault-other", tmp_path / "vault-example"
    for home in (done, new):
        home.mkdir()
    (done / "clone.vaultkeeper-example.key").write_text("x")
    owner = os.stat(new)
    chowned: list[tuple[str, int, int]] = []
    monkeypatch.setattr(os, "chown", lambda path, uid, gid: chowned.append((Path(path).name, uid, gid)))
    real_stat = Path.stat

    def stat_as_root(path: Path, follow_symlinks: bool = True) -> os.stat_result:   # files of the root process
        result = real_stat(path, follow_symlinks=follow_symlinks)
        return os.stat_result((result.st_mode, result.st_ino, result.st_dev, result.st_nlink, 0, 0,
                               *tuple(result)[6:]))
    monkeypatch.setattr(Path, "stat", stat_as_root)
    creds = FakeCreds()
    steps = enrol(parse_config(enrol_config(tmp_path)), ["creds"], creds)
    monkeypatch.undo()
    assert creds.calls == [["creds", "--vault-home", str(new), "enrol", "vaultkeeper-example",
                           "--provider", "systemd-creds"]]
    assert (new / "clone.vaultkeeper-example.key").stat().st_mode & 0o777 == 0o644
    assert sorted(name for name, _, _ in chowned) == ["clone.vaultkeeper-example.key", "recipients",
                                                      "vaultkeeper-example.inf", "vaultkeeper-example.pub"]
    assert {(uid, gid) for _, uid, gid in chowned} == {(owner.st_uid, owner.st_gid)}
    assert len(steps) == 1 and "approve-enrol vaultkeeper-example" in steps[0] and "SHA256:abc" in steps[0]
    out = capsys.readouterr().out
    assert "vault-other: the daemon has a key already" in out
    assert "vault-example: recipient vaultkeeper-example, fingerprint SHA256:abc, request" in out


def test_enrol_with_an_approval_gives_only_the_push(tmp_path: Path) -> None:
    (tmp_path / "vault-example").mkdir()
    (tmp_path / "vault-other").mkdir()
    steps = enrol(parse_config(enrol_config(tmp_path)), ["creds"], FakeCreds(approve=True))
    assert len(steps) == 2 and all("approve-enrol" not in step and "commit and push" in step for step in steps)


def test_enrol_stops_when_the_enrol_command_fails(tmp_path: Path) -> None:
    (tmp_path / "vault-example").mkdir()
    with pytest.raises(RuntimeError, match="vault-example: the enrol command of maya-creds failed .exit code 1"):
        enrol(parse_config(enrol_config(tmp_path)), ["creds"], FakeCreds(code=1))


class FakeHost:
    """The commands of the host: creds through FakeCreds, systemctl and systemd-tmpfiles with exit code 0."""

    def __init__(self, creds: FakeCreds | None = None) -> None:
        self.creds = creds or FakeCreds()
        self.commands: list[list[str]] = []

    def __call__(self, argv: Sequence[str]) -> tuple[int, str]:
        self.commands.append(list(argv))
        if argv[0] == "creds":
            return self.creds(argv)
        if argv[:2] == ["systemctl", "is-enabled"]:
            return 0, "enabled\n"
        if argv[:2] == ["systemctl", "is-active"]:
            return 0, "active\n"
        return 0, ""


def host(tmp_path: Path, text: str | None = None) -> tuple[HostLayout, Path]:
    """A host layout in tmp_path with the configuration `text` and two vault clones with a vault.json."""
    for name in ("vault-example", "vault-other"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "vault.json").write_text("{}")
    layout = HostLayout(tmp_path / "etc" / "config.yaml", tmp_path / "etc" / "systemd", tmp_path / "etc" / "tmpfiles.d")
    layout.config_file.parent.mkdir(parents=True)
    layout.config_file.write_text(text if text is not None else enrol_config(tmp_path))
    return layout, tmp_path


def test_configure_writes_the_host_files_enrols_and_restarts_the_units(tmp_path: Path) -> None:
    layout, _ = host(tmp_path)
    commands = FakeHost()
    guard = FakeGuard()
    steps = Admin(layout, guard, commands).configure()
    config = load_config(layout.config_file)
    assert layout.socket_dropin.read_text() == socket_dropin(config)
    assert layout.service_dropin.read_text() == service_dropin(config)
    assert layout.tmpfiles.read_text() == tmpfiles_entry(config)
    assert str(layout.service_dropin).endswith("systemd/maya-creds-vaultkeeper-daemon.service.d/host.conf")
    assert [command[:2] for command in commands.commands] == [
        ["systemd-tmpfiles", "--create"], ["creds", "--vault-home"], ["creds", "--vault-home"],
        ["systemctl", "daemon-reload"], ["systemctl", "enable"], ["systemctl", "restart"], ["systemctl", "restart"]]
    assert commands.commands[-2:] == [["systemctl", "restart", "maya-creds-vaultkeeper-daemon.socket"],
                                      ["systemctl", "restart", "maya-creds-vaultkeeper-daemon.service"]]
    assert len(steps) == 2
    assert (str(tmp_path / "vault-example"), PathKind.FOLDER, False, True) in guard.checks
    assert (str(tmp_path / "vault-example" / "vault.json"), PathKind.FILE, False, False) in guard.checks


def test_configure_refuses_a_clone_before_a_change(tmp_path: Path) -> None:
    layout, _ = host(tmp_path)
    commands = FakeHost()
    with pytest.raises(ConfigError, match="vault-example is refused"):
        Admin(layout, FakeGuard(frozenset({str(tmp_path / "vault-example")})), commands).configure()
    (tmp_path / "vault-other" / "vault.json").unlink()
    with pytest.raises(ConfigError):
        Admin(layout, FakeGuard(), commands).configure()
    assert commands.commands == [] and not layout.service_dropin.exists()
    bind = enrol_config(tmp_path).replace("example-services}", "example-services, activation: bind}")
    layout.config_file.write_text(bind)
    with pytest.raises(ConfigError, match="activation"):
        Admin(layout, FakeGuard(), commands).configure()


def test_add_vault_and_remove_vault_change_the_configuration(tmp_path: Path) -> None:
    layout, root = host(tmp_path, enrol_config(tmp_path).split("  - {name: vault-other")[0])
    (root / "vault-new").mkdir()
    (root / "vault-new" / "vault.json").write_text("{}")
    commands = FakeHost()
    tool = Admin(layout, FakeGuard(), commands)
    tool.add_vault("vault-new", str(root / "vault-new"))
    vaults = load_config(layout.config_file).vaults
    assert [(v.name, str(v.path), str(v.clone)) for v in vaults][-1] == (
        "vault-new", "/run/maya-creds-vaultkeeper-daemon/vaults/vault-new", str(root / "vault-new"))
    assert f"BindReadOnlyPaths={root / 'vault-new'}:/run/maya-creds-vaultkeeper-daemon/vaults/vault-new" in \
        layout.service_dropin.read_text()
    with pytest.raises(ConfigError, match="configured already"):
        tool.add_vault("vault-new", str(root / "vault-new"))
    with pytest.raises(ConfigError):
        tool.add_vault("vault-bad", str(root / "missing"))          # no vault.json: the configuration stays
    tool.remove_vault("vault-example")
    assert [v.name for v in load_config(layout.config_file).vaults] == ["vault-new"]
    assert (root / "vault-example" / "vault.json").exists()        # the vault clone does not change
    assert yaml.safe_load(layout.config_file.read_text())["recipient"] == "vaultkeeper-example"
    with pytest.raises(ConfigError, match="not configured"):
        tool.remove_vault("vault-example")
    with pytest.raises(ConfigError):
        tool.remove_vault("vault-new")                              # the configuration needs one vault
    assert [command[1] for command in commands.commands].count("daemon-reload") == 2


def test_status_shows_each_vault_and_the_units(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    layout, root = host(tmp_path)
    (root / "vault-example" / "clone.vaultkeeper-example.key").write_text("x")
    code = admin.main(["--config", str(layout.config_file), "status"], layout, FakeGuard(), FakeHost())
    lines = capsys.readouterr().out.splitlines()
    assert code == 0
    assert lines[0] == (f"vault vault-example\tmount /run/vk/vault-example\tclone {root / 'vault-example'}\t"
                        "opens no (request)")
    assert lines[1].endswith("opens no (no key)")
    assert lines[2:] == ["unit maya-creds-vaultkeeper-daemon.socket\tenabled\tactive",
                         "unit maya-creds-vaultkeeper-daemon.service\tenabled\tactive"]
    (root / "vault-example" / "recipients").mkdir()
    (root / "vault-example" / "recipients" / "vaultkeeper-example.master.enc").write_text("x")
    admin.main(["--config", str(layout.config_file), "status"], layout, FakeGuard(), FakeHost())
    assert capsys.readouterr().out.splitlines()[0].endswith("opens yes (approved)")


def unit(name: str) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(strict=False, interpolation=None)
    parser.optionxform = str  # type: ignore[assignment, method-assign]
    parser.read(PROJECT / "systemd" / name)
    return parser


def test_service_unit_has_the_hardening() -> None:
    service = unit("maya-creds-vaultkeeper-daemon.service")["Service"]
    for key, value in {"User": "root", "CapabilityBoundingSet": "", "AmbientCapabilities": "",
                       "NoNewPrivileges": "yes", "ProtectSystem": "strict", "ProtectHome": "tmpfs",
                       "PrivateTmp": "yes", "SystemCallFilter": "@system-service", "IPAddressDeny": "any",
                       "RestrictAddressFamilies": "AF_UNIX", "LimitCORE": "0", "LimitMEMLOCK": "infinity",
                       "MemoryMax": "1G"}.items():
        assert service[key] == value, key
    assert service["ExecStart"].endswith("main.py serve --config /etc/maya-creds-vaultkeeper-daemon/config.yaml")
    for key in ("BindReadOnlyPaths", "LoadCredentialEncrypted"):
        assert key not in service                       # only the host drop-in gives host values
    assert unit("maya-creds-vaultkeeper-daemon.service")["Unit"]["Requires"] == "maya-creds-vaultkeeper-daemon.socket"


def test_socket_unit_has_no_host_values() -> None:
    socket = unit("maya-creds-vaultkeeper-daemon.socket")["Socket"]
    assert (socket["SocketUser"], socket["SocketMode"], socket["Accept"]) == ("root", "0660", "no")
    assert "ListenStream" not in socket and "SocketGroup" not in socket


def test_files_have_no_host_names() -> None:
    """The repository becomes public: no name of a host, a user, an existing vault or a LAN address.

    The forbidden names are SHA-256 hashes: the test itself holds no name.
    """
    forbidden = {"58c4258120c2663e502468794f3e3aa314bf966f837200e1aa3e9c50b428f870",
                 "8e26bfeb3b221ba8a66227e8baf47d99e4bafa47b756ee817177dbc317bc8292"}
    paths = [PROJECT / "README.md", PROJECT / "run.sh",
             *(PROJECT / "sdd" / name for name in ("DESIGN.md", "STP.md", "QAS.md")),
             *(PROJECT / "src").rglob("*.py"), *(PROJECT / "tests").rglob("*.py"), *(PROJECT / "systemd").iterdir()]
    for path in paths:
        text = path.read_text(encoding="utf-8").lower()
        words = set(re.findall(r"[a-z0-9]+", text)) | set(re.findall(r"[a-z0-9-]+", text))
        assert not {hashlib.sha256(word.encode()).hexdigest() for word in words} & forbidden, path
        assert not re.search(r"\b(192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+)\b", text), path
