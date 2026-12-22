"""secrets.get end to end: the real server of peercred-rpc with a test caller, and a temporary vault of maya-creds."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from peercred_rpc import ContainerMount

from daemons import assert_no_names, audit_records, caller_of, running_daemon, write_grants
from vaults import SYSTEMS, VAULT, make_vault

# maya-creds allows one credential store in each process: each test runs in its own process.
pytestmark = pytest.mark.forked

GRANTED = "secrets.get:\n  - {vault: vault-example}\n"
NOT_GRANTED = {"code": -32001, "message": "not granted"}
FAILED = {"code": -32002, "message": "failed"}
INVALID = {"code": -32602, "message": "invalid params"}


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


def error_of(response: dict[str, object]) -> dict[str, object]:
    error = response.get("error")
    assert isinstance(error, dict) and "result" not in response
    return {"code": error["code"], "message": error["message"]}


def test_granted_vault_gives_the_secrets(root: Path) -> None:
    home = make_vault(root / "vaults" / VAULT)
    write_grants(root / "app", GRANTED)
    with running_daemon(root, {VAULT: home}, caller_of(root / "app")) as daemon, daemon.client() as client:
        first = client.get(VAULT, "Example API 01")
        second = client.get(VAULT, "Example DB 01")      # one connection, more requests
    assert first == {"jsonrpc": "2.0", "id": 1, "result": {"url": None, "authority_info": [], "secrets": SYSTEMS["Example API 01"]}}
    assert second["result"] == {"url": None, "authority_info": [], "secrets": SYSTEMS["Example DB 01"]}
    records = audit_records(daemon)
    assert [list(record) for record in records] == [["time", "vault", "function", "entry_id", "caller", "result", "reason"]] * 2
    assert [(r["vault"], r["function"], r["caller"], r["result"], r["reason"]) for r in records] == \
        [(VAULT, "secrets.get", "c" * 64, "allowed", "")] * 2
    ids = [r["entry_id"] for r in records]
    assert all(isinstance(i, str) and len(i) == 32 for i in ids) and ids[0] != ids[1]
    text = "\n".join(daemon.audit.lines)
    for forbidden in ("Example API 01", "Example DB 01", "example-token-1", "example-password-1"):
        assert forbidden not in text


def test_vault_that_is_not_granted_is_refused(root: Path) -> None:
    home = make_vault(root / "vaults" / VAULT)
    other = make_vault(root / "vaults" / "vault-other")
    write_grants(root / "app", "secrets.get:\n  - {vault: vault-other}\n")
    write_grants(root / "none", None)                    # no grants file
    vaults = {VAULT: home, "vault-other": other}
    with running_daemon(root, vaults, caller_of(root / "app")) as daemon, daemon.client() as client:
        refused = client.get(VAULT, "Example API 01")
        allowed = client.get("vault-other", "Example API 01")
    with running_daemon(root, vaults, caller_of(root / "none")) as empty, empty.client() as client:
        no_grants = client.get(VAULT, "Example API 01")
    assert error_of(refused) == error_of(no_grants) == NOT_GRANTED
    assert "example-token-1" not in json.dumps([refused, no_grants])
    assert "result" in allowed
    refusals = [r for r in audit_records(daemon) + audit_records(empty) if r["result"] == "refused"]
    assert len(refusals) == 2 and all(r["entry_id"] for r in refusals)   # the entry ID before the grant check


def test_unknown_system_and_vault_that_is_not_configured_are_refused(root: Path) -> None:
    home = make_vault(root / "vaults" / VAULT)
    write_grants(root / "app", GRANTED + "  - {vault: vault-missing}\n")
    with running_daemon(root, {VAULT: home}, caller_of(root / "app")) as daemon, daemon.client() as client:
        unknown = client.get(VAULT, "Example Gone 01")
        not_configured = client.get("vault-missing", "Example API 01")
    assert error_of(unknown) == error_of(not_configured) == NOT_GRANTED
    assert "Example Gone 01" not in "\n".join(daemon.audit.lines)


@pytest.mark.parametrize("state", ["request", "no-key", "no-vault"])
def test_granted_vault_that_does_not_open_fails(root: Path, state: str) -> None:
    home = root / "vaults" / VAULT
    if state == "request":
        make_vault(home, approve=False)                  # the enrolment of the daemon is not approved
    elif state == "no-key":
        make_vault(home, recipient=None)                 # the daemon has no clone key in the vault
    else:
        home.mkdir(parents=True)                         # the mount holds no vault
    write_grants(root / "app", GRANTED)
    with running_daemon(root, {VAULT: home}, caller_of(root / "app")) as daemon, daemon.client() as client:
        failed = client.get(VAULT, "Example API 01")
        refused = client.get("vault-other", "Example API 01")
    assert error_of(failed) == FAILED
    assert error_of(refused) == NOT_GRANTED              # the failure shows only for a granted vault
    failure = next(record for record in audit_records(daemon) if record["result"] == "failed")
    assert failure["vault"] == VAULT and failure["entry_id"] == "" and "Example API 01" not in json.dumps(failure)


@pytest.mark.parametrize("params", [
    {"vault": VAULT},                                    # no entry
    {"entry": "Example API 01"},                         # no vault
    {"vault": VAULT, "entry": "Example API 01", "key": "token"},   # an unknown parameter
    {"vault": "../vault", "entry": "Example API 01"},    # not a vault name
    {"vault": VAULT, "entry": ""},                       # an empty entry
    {"vault": VAULT, "entry": "x" * 257},                # an entry that is too long
    {"vault": VAULT, "entry": 1},                        # a wrong type
])
def test_invalid_params(root: Path, params: dict[str, object]) -> None:
    home = make_vault(root / "vaults" / VAULT)
    write_grants(root / "app", GRANTED)
    with running_daemon(root, {VAULT: home}, caller_of(root / "app")) as daemon, daemon.client() as client:
        response = client.call("secrets.get", params)
        after = client.get(VAULT, "Example API 01")      # the connection stays open
    assert error_of(response) == INVALID
    assert "result" in after


def test_unknown_method_and_invalid_grants_file(root: Path) -> None:
    home = make_vault(root / "vaults" / VAULT)
    write_grants(root / "app", GRANTED)
    write_grants(root / "bad", "secrets.get:\n  - {vault: vault-example, system: Example API 01}\n")
    with running_daemon(root, {VAULT: home}, caller_of(root / "app")) as daemon, daemon.client() as client:
        unknown = client.call("secrets.list", {"vault": VAULT})
    with running_daemon(root, {VAULT: home}, caller_of(root / "bad")) as daemon, daemon.client() as client:
        single_system = client.get(VAULT, "Example API 01")
    assert error_of(unknown)["code"] == -32601
    assert error_of(single_system) == NOT_GRANTED        # a grant entry gives a whole vault, not a system


@pytest.mark.parametrize("source", ["clone", "parent", "grants"])
def test_writable_container_mount_is_refused(root: Path, source: str) -> None:
    home = make_vault(root / "vaults" / VAULT)
    write_grants(root / "app", GRANTED)
    path = {"clone": home, "parent": root / "vaults", "grants": root / "app"}[source]
    mounts = [ContainerMount("d" * 64, str(path), writable=True)]
    with running_daemon(root, {VAULT: home}, caller_of(root / "app"), mounts=mounts) as daemon, \
            daemon.client() as client:
        refused = client.get(VAULT, "Example API 01")
    with running_daemon(root, {VAULT: home}, caller_of(root / "app"),
                        mounts=[ContainerMount("d" * 64, str(path), writable=False)]) as daemon, \
            daemon.client() as client:
        read_only = client.get(VAULT, "Example API 01")
    assert error_of(refused) == NOT_GRANTED
    assert read_only["result"] == {"url": None, "authority_info": [], "secrets": SYSTEMS["Example API 01"]}


def test_no_audit_line_holds_a_system_name(root: Path) -> None:
    """Each refusal and failure with a system name in the request, the parameters or a grants file.

    running_daemon() checks the audit lines of each daemon of each test the same way.
    """
    home = make_vault(root / "vaults" / VAULT)
    locked = make_vault(root / "vaults" / "vault-locked", approve=False)
    write_grants(root / "app", GRANTED + "  - {vault: vault-locked}\n")
    write_grants(root / "bad", None, "secrets.get:\n  - {vault: vault-example, system: Example API 01}\n")
    write_grants(root / "yaml", None, "secrets.get: [Example API 01\n")
    vaults = {VAULT: home, "vault-locked": locked}
    lines: list[str] = []
    for folder in ("app", "bad", "yaml"):
        with running_daemon(root, vaults, caller_of(root / folder)) as daemon, daemon.client() as client:
            client.get(VAULT, "Example API 01")
            client.get(VAULT, "Example Gone 01")
            client.get("vault-locked", "Example API 01")
            client.get("vault-other", "Example API 01")
            client.call("secrets.get", {"vault": VAULT, "entry": "Example API 01", "Example DB 01": "x"})
            client.call("secrets.get", {"vault": "Example DB 01", "entry": "Example API 01"})
            client.call("Example DB 01", {"vault": VAULT, "entry": "Example API 01"})
        lines += daemon.audit.lines
    with running_daemon(root, vaults, caller_of(root / "app"),
                        mounts=[ContainerMount("d" * 64, str(home), writable=True)]) as daemon, \
            daemon.client() as client:
        client.get(VAULT, "Example API 01")
    lines += daemon.audit.lines
    assert_no_names(lines)
    reasons = {str(record["reason"]) for record in map(json.loads, (line.removeprefix("AUDIT ") for line in lines))}
    assert "no grant entry gives the vault" in reasons and "the vault has no such system" in reasons
    assert "the vault does not open: no clone key of the recipient opens the vault" in reasons
    assert "unknown params" in reasons and any(reason.endswith("is not valid") for reason in reasons)
    assert any("writable mount" in reason for reason in reasons)
