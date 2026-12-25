"""The admin command of the daemon on a host.

    maya-creds-vaultkeeper-daemon configure
    maya-creds-vaultkeeper-daemon add-vault NAME CLONE_PATH
    maya-creds-vaultkeeper-daemon remove-vault NAME
    maya-creds-vaultkeeper-daemon status

The package starts it as `main.py admin ...`. configure, add-vault and remove-vault need root: they write into
/etc, enrol the daemon with the systemd-creds provider and restart the units.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import yaml
from peercred_rpc import NotGranted, PathGuard, PathKind, docker_path_guard

from vaultkeeper_daemon.config import Activation, ConfigError, DaemonConfig, VaultConfig, load_config, parse_config
from vaultkeeper_daemon.constants import (CONFIG_FILE, CREDENTIAL_PREFIX, DROPIN_NAME, ENCRYPTED_FOLDER,
                                          ENROL_PROVIDER, PACKAGE, SERVICE_UNIT, SOCKET_UNIT, TMPFILES_FOLDER,
                                          UNITS_FOLDER, VAULT_MOUNT_ROOT)

HEADER = "# Written by the command maya-creds-vaultkeeper-daemon from its configuration. Do not edit it."
CONFIG_HEADER = "# Configuration of the credential daemon. The command maya-creds-vaultkeeper-daemon rewrote it.\n"
KEY_MODE = 0o644        # a root process without capabilities reads the key file only through the mode bits for others

CommandRunner = Callable[[Sequence[str]], tuple[int, str]]
"""Run a command. Give its exit code and its stdout."""


def run_command(argv: Sequence[str]) -> tuple[int, str]:
    """Run a command with stdin and stderr of this process. Give its exit code and its stdout."""
    result = subprocess.run(list(argv), stdout=subprocess.PIPE, text=True, check=False)
    return result.returncode, result.stdout


def credential_name(recipient: str) -> str:
    """The systemd credential of the key passphrase of `recipient`."""
    return CREDENTIAL_PREFIX + recipient


def service_dropin(config: DaemonConfig, encrypted: Path = ENCRYPTED_FOLDER) -> str:
    """The drop-in of the service unit: the vault mounts, the key passphrase and the deploy root.

    One systemd credential holds the key passphrase of the recipient for each vault. The deploy root is the
    only folder of /home that the unit sees, at its own path: the grants folders are at the paths of the
    compose labels.
    """
    credential = credential_name(config.recipient)
    lines = [HEADER, "[Service]"]
    lines += [f"BindReadOnlyPaths={vault.clone}:{vault.path}" for vault in config.vaults if vault.clone is not None]
    lines.append(f"LoadCredentialEncrypted={credential}:{encrypted / (credential + '.cred')}")
    lines.append(f"BindReadOnlyPaths=-{config.grants.deploy_root}")     # "-": the folder can be missing
    return "\n".join(lines) + "\n"


def socket_dropin(config: DaemonConfig) -> str:
    """The drop-in of the socket unit: the socket path and the group of the clients."""
    if config.socket.activation is not Activation.SYSTEMD:
        raise ConfigError("socket.activation is bind: the units are not used")
    return "\n".join([HEADER, "[Socket]", f"ListenStream={config.socket.path}",
                      f"SocketGroup={config.socket.group}"]) + "\n"


def tmpfiles_entry(config: DaemonConfig) -> str:
    """The tmpfiles entry of the socket folder: root and the group of the clients, mode 0750."""
    return f"{HEADER}\nd {config.socket.folder} 0750 root {config.socket.group} -\n"


def check_vault_clones(config: DaemonConfig, guard: PathGuard) -> None:
    """Raise ConfigError if a vault clone of the host is not a safe folder with a vault.json.

    The clone and each parent folder belong to root or to the owner of the clone, and no other user and no
    container can write them.
    """
    for vault in config.vaults:
        home = vault.enrol_home
        try:
            owner = home.lstat().st_uid
        except OSError as exc:
            raise ConfigError(f"the vault clone of {vault.name} cannot be read: {exc.strerror}") from None
        try:
            guard.check(str(home), kind=PathKind.FOLDER, owner=owner, parents=True)
            guard.check(str(home / "vault.json"), kind=PathKind.FILE, owner=owner)
        except NotGranted as exc:
            raise ConfigError(f"the vault clone of {vault.name} is refused: {exc.detail}") from None


def _give_to_owner(home: Path, paths: Sequence[Path]) -> None:
    """Give the new files of root to the owner of the vault clone."""
    owner = os.stat(home)
    for path in paths:
        if path.exists() and path.stat().st_uid != owner.st_uid:
            os.chown(path, owner.st_uid, owner.st_gid)


def _fingerprint(output: str) -> str:
    for line in output.splitlines():
        name, _, value = line.partition("\t")
        if name == "fingerprint" and value:
            return value
    return "unknown"


def enrol(config: DaemonConfig, creds_command: Sequence[str], run: CommandRunner = run_command) -> list[str]:
    """Enrol the daemon in each vault that has no key of it, with the enrol command of maya-creds.

    The command stores the key passphrase in the systemd credential of the recipient, or reuses it.
    Give the next steps for the deployer. The command and this function print no secret.
    """
    recipient = config.recipient
    steps: list[str] = []
    for vault in config.vaults:
        home = vault.enrol_home
        key = home / f"clone.{recipient}.key"
        if key.exists():
            print(f"{vault.name}: the daemon has a key already ({key.name})")
            continue
        code, output = run([*creds_command, "--vault-home", str(home), "enrol", recipient,
                            "--provider", ENROL_PROVIDER])
        sys.stdout.write(output)
        if code != 0 or not key.is_file():
            raise RuntimeError(f"{vault.name}: the enrol command of maya-creds failed (exit code {code})")
        key.chmod(KEY_MODE)
        recipients = home / "recipients"
        _give_to_owner(home, [key, recipients, *(recipients / f"{recipient}{ext}"
                                                 for ext in (".pub", ".inf", ".master.enc")),
                              home / ".gitignore", home / "access.log"])
        fingerprint = _fingerprint(output)
        approved = (recipients / f"{recipient}.master.enc").is_file()
        print(f"{vault.name}: recipient {recipient}, fingerprint {fingerprint}, {'approved' if approved else 'request'}")
        if approved:
            steps.append(f"{vault.name}: commit and push {recipients} in {home}")
        else:
            steps.append(f"{vault.name}: commit and push {recipients / (recipient + '.pub')} and {recipient}.inf in "
                         f"{home}, then approve the request in another clone (creds approve-enrol {recipient}); "
                         f"compare the fingerprint {fingerprint}")
    return steps


def vault_state(config: DaemonConfig, vault: VaultConfig) -> str:
    """The enrolment state of the daemon in the vault clone, from its files."""
    home = vault.enrol_home
    if not (home / "vault.json").is_file():
        return "no vault"
    if not (home / f"clone.{config.recipient}.key").is_file():
        return "no key"
    if not (home / "recipients" / f"{config.recipient}.master.enc").is_file():
        return "request"
    return "approved"


@dataclass(frozen=True)
class HostLayout:
    """The files of the daemon on the host."""

    config_file: Path = CONFIG_FILE
    units_folder: Path = UNITS_FOLDER
    tmpfiles_folder: Path = TMPFILES_FOLDER

    @property
    def service_dropin(self) -> Path:
        return self.units_folder / f"{SERVICE_UNIT}.d" / DROPIN_NAME

    @property
    def socket_dropin(self) -> Path:
        return self.units_folder / f"{SOCKET_UNIT}.d" / DROPIN_NAME

    @property
    def tmpfiles(self) -> Path:
        return self.tmpfiles_folder / f"{PACKAGE}.conf"


def _write(path: Path, text: str) -> None:
    """Replace the file `path` with `text`, mode 0644. A reader never sees a partial file."""
    path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.chmod(0o644)
    temporary.replace(path)


class Admin:
    """The verbs of the admin command."""

    def __init__(self, layout: HostLayout, guard: PathGuard, run: CommandRunner = run_command,
                 creds_command: Sequence[str] = ("creds",)) -> None:
        self._layout = layout
        self._guard = guard
        self._run = run
        self._creds = tuple(creds_command)

    def _systemctl(self, *args: str) -> None:
        code, output = self._run(["systemctl", *args])
        sys.stdout.write(output)
        if code != 0:
            raise RuntimeError(f"systemctl {' '.join(args)} failed (exit code {code})")

    def _checked(self, config: DaemonConfig) -> DaemonConfig:
        if config.socket.activation is not Activation.SYSTEMD:
            raise ConfigError("configure needs socket.activation systemd: the units take the socket")
        check_vault_clones(config, self._guard)
        return config

    def configure(self) -> list[str]:
        """Check the configuration, write the host files, enrol the daemon, then restart the units.

        Give the next steps of the enrolment.
        """
        config = self._checked(load_config(self._layout.config_file))
        _write(self._layout.socket_dropin, socket_dropin(config))
        _write(self._layout.service_dropin, service_dropin(config))
        _write(self._layout.tmpfiles, tmpfiles_entry(config))
        code, output = self._run(["systemd-tmpfiles", "--create", str(self._layout.tmpfiles)])
        sys.stdout.write(output)
        if code != 0:
            raise RuntimeError(f"systemd-tmpfiles failed (exit code {code})")
        steps = enrol(config, self._creds, self._run)      # before the start: the unit loads the credential
        self._systemctl("daemon-reload")
        self._systemctl("enable", SOCKET_UNIT, SERVICE_UNIT)
        self._systemctl("restart", SOCKET_UNIT)
        self._systemctl("restart", SERVICE_UNIT)
        return steps

    def _document(self) -> dict[str, object]:
        try:
            document: object = yaml.safe_load(self._layout.config_file.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as exc:
            raise ConfigError(f"the configuration {self._layout.config_file} cannot be read: {exc}") from None
        if not isinstance(document, dict) or not isinstance(document.get("vaults"), list):
            raise ConfigError("the configuration has no list vaults")
        return {str(key): value for key, value in document.items()}

    def _replace_config(self, document: dict[str, object]) -> None:
        text = CONFIG_HEADER + yaml.safe_dump(document, sort_keys=False, default_flow_style=False)
        self._checked(parse_config(text))
        _write(self._layout.config_file, text)

    def add_vault(self, name: str, clone: str) -> list[str]:
        """Add the vault with its clone of the host to the configuration, then configure."""
        document = self._document()
        vaults = document["vaults"]
        if not isinstance(vaults, list):
            raise ConfigError("the configuration has no list vaults")
        if any(isinstance(item, dict) and item.get("name") == name for item in vaults):
            raise ConfigError(f"the vault {name} is configured already")
        vaults.append({"name": name, "path": str(VAULT_MOUNT_ROOT / name), "clone": clone})
        self._replace_config(document)
        return self.configure()

    def remove_vault(self, name: str) -> list[str]:
        """Remove the vault from the configuration, then configure. The vault clone does not change."""
        document = self._document()
        vaults = document["vaults"]
        if not isinstance(vaults, list):
            raise ConfigError("the configuration has no list vaults")
        kept = [item for item in vaults if not (isinstance(item, dict) and item.get("name") == name)]
        if len(kept) == len(vaults):
            raise ConfigError(f"the vault {name} is not configured")
        document["vaults"] = kept
        self._replace_config(document)
        return self.configure()

    def status(self) -> list[str]:
        """Each configured vault: its name, its mount and if the daemon can open it; then the state of the units."""
        config = load_config(self._layout.config_file)
        lines: list[str] = []
        for vault in config.vaults:
            state = vault_state(config, vault)
            lines.append(f"vault {vault.name}\tmount {vault.path}\tclone {vault.enrol_home}\t"
                         f"opens {'yes' if state == 'approved' else 'no'} ({state})")
        for unit in (SOCKET_UNIT, SERVICE_UNIT):
            enabled = self._run(["systemctl", "is-enabled", unit])[1].strip() or "unknown"
            active = self._run(["systemctl", "is-active", unit])[1].strip() or "unknown"
            lines.append(f"unit {unit}\t{enabled}\t{active}")
        return lines


def main(argv: list[str], layout: HostLayout | None = None, guard: PathGuard | None = None,
         run: CommandRunner = run_command) -> int:
    parser = argparse.ArgumentParser(prog=PACKAGE, description="Configure the credential daemon on this host.")
    parser.add_argument("--config", type=Path, default=None, help=f"the configuration file; default: {CONFIG_FILE}")
    parser.add_argument("--creds-command", default="creds", help="the command creds of maya-creds; default: creds")
    verbs = parser.add_subparsers(dest="verb", required=True)
    verbs.add_parser("configure", help="check the configuration, write the host files, enrol, restart the units")
    add = verbs.add_parser("add-vault", help="add a vault to the configuration, then configure")
    add.add_argument("name")
    add.add_argument("clone", help="the vault clone on this host")
    remove = verbs.add_parser("remove-vault", help="remove a vault from the configuration, then configure")
    remove.add_argument("name")
    verbs.add_parser("status", help="the configured vaults and the state of the units")
    args = parser.parse_args(argv)
    layout = layout or HostLayout()
    if args.config is not None:
        layout = HostLayout(args.config, layout.units_folder, layout.tmpfiles_folder)
    admin = Admin(layout, guard or docker_path_guard(), run, [args.creds_command])
    try:
        if args.verb == "status":
            for line in admin.status():
                print(line)
            return 0
        if os.geteuid() != 0:
            raise RuntimeError(f"{args.verb} needs root")
        if args.verb == "configure":
            steps = admin.configure()
        elif args.verb == "add-vault":
            steps = admin.add_vault(args.name, args.clone)
        else:
            steps = admin.remove_vault(args.name)
        for step in steps:
            print(f"next step: {step}")
    except (ConfigError, OSError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0
