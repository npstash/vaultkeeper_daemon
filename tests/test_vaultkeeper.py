"""Unit tests of vaultkeeper: the credential handler, the vault reader and the audit line (DESIGN 5.2 and 7.3)."""
from __future__ import annotations

import json
import socket
from pathlib import Path

import pytest

from fakes import AuditLines, CountingFactory, FakeDockerEngine, credstore_fake, identity, make_vault, touch_vault, write_grants
from gustaw_vaultkeeper.docker_state import DockerState
from gustaw_vaultkeeper.grants import VAULTKEEPER_SCHEMA, GrantsLoader
from gustaw_vaultkeeper.identity import Identity
from gustaw_vaultkeeper.protocol import JsonObject, RequestError
from gustaw_vaultkeeper.server import Connection
from gustaw_vaultkeeper.vaultkeeper.credential_handler import CredentialHandler
from gustaw_vaultkeeper.vaultkeeper.vault_reader import VaultReader

SYSTEMS = {"API 01": {"token": "secret-token-1"}, "DB 01": {"password": "secret-password-1"}}
GRANTS = "get:\n  - {vault: vault-test, system: API 01}\n"


class Keeper:
    def __init__(self, tmp_path: Path, grants: str = GRANTS) -> None:
        self.home = tmp_path / "vault-test"
        self.store = make_vault(self.home, SYSTEMS)
        self.factory = CountingFactory(credstore_fake())
        self.reader = VaultReader({"vault-test": self.home}, "vaultkeeper-host", self.factory)
        folder = tmp_path / "deploy"
        write_grants(folder, "vaultkeeper", "get: []\n", grants)
        self.audit = AuditLines("vaultkeeper")
        state = DockerState(FakeDockerEngine())
        self.handler = CredentialHandler(GrantsLoader("vaultkeeper", VAULTKEEPER_SCHEMA, state), self.reader,
                                         self.audit.log)
        self.caller: Identity = identity(str(folder))

    def get(self, system: str, vault: str = "vault-test") -> JsonObject:
        """The response line of a get request."""
        server, client = socket.socketpair()
        with server, client:
            conn = Connection(server)
            try:
                self.handler.handle({"op": "get", "vault": vault, "system": system}, self.caller, conn)
            except RequestError as exc:
                return {"ok": False, "error": exc.code}      # the socket server sends this line
            server.shutdown(socket.SHUT_WR)
            response: JsonObject = json.loads(client.makefile("rb").readline())
            return response


def test_granted_get_returns_credential(tmp_path: Path) -> None:
    keeper = Keeper(tmp_path)
    assert keeper.get("API 01") == {"ok": True, "result": {"url": "https://api-01.example", "authority_info": [],
                                                           "secrets": {"token": "secret-token-1"}}}
    assert keeper.factory.calls == [(keeper.home, "vaultkeeper-host")]      # the recipient of vaultkeeper


def test_unknown_and_ungranted_are_equal(tmp_path: Path) -> None:
    keeper = Keeper(tmp_path, GRANTS + "  - {vault: vault-test, system: Gone 01}\n  - {vault: vault-x, system: API 01}\n")
    ungranted = keeper.get("DB 01")                   # exists, not granted
    unknown = keeper.get("Gone 01")                   # granted, does not exist
    no_vault = keeper.get("API 01", vault="vault-x")  # granted, the vault is not configured
    assert ungranted == unknown == no_vault == {"ok": False, "error": "not-granted"}


def test_audit_line_has_no_system_name(tmp_path: Path) -> None:
    keeper = Keeper(tmp_path)
    keeper.get("API 01")
    keeper.get("DB 01")
    allowed, refused = (json.loads(line.removeprefix("AUDIT ")) for line in keeper.audit.lines)
    entry_id = keeper.store.entry_id("API 01")
    assert allowed["result"] == "allowed" and allowed["details"] == {"vault": "vault-test", "entry_id": entry_id}
    assert allowed["caller"]["deploy_folder"] == keeper.caller.deploy_folder and allowed["op"] == "get"
    assert refused["result"] == "refused" and refused["details"]["entry_id"] == keeper.store.entry_id("DB 01")
    text = "\n".join(keeper.audit.lines)
    for forbidden in ("API 01", "DB 01", "secret-token-1", "secret-password-1", "token"):
        assert forbidden not in text


def test_vault_reload_on_change(tmp_path: Path) -> None:
    keeper = Keeper(tmp_path)
    keeper.get("API 01")
    keeper.get("API 01")
    assert len(keeper.factory.calls) == 1             # the same vault.json: the same Store
    keeper.store.set_system("API 01", secrets={"token": "secret-token-2"})
    touch_vault(keeper.home)                          # git pull: a new vault.json
    response = keeper.get("API 01")
    assert len(keeper.factory.calls) == 2
    assert response["result"] == {"url": "https://api-01.example", "authority_info": [],
                                  "secrets": {"token": "secret-token-2"}}


def test_vault_that_does_not_open_fails_only_for_a_grant(tmp_path: Path) -> None:
    keeper = Keeper(tmp_path)
    (keeper.home / "vault.json").unlink()
    assert keeper.get("API 01") == {"ok": False, "error": "failed"}
    assert keeper.get("DB 01") == {"ok": False, "error": "not-granted"}
    assert keeper.reader.open_all() != {}


def test_invalid_request(tmp_path: Path) -> None:
    keeper = Keeper(tmp_path)
    server, client = socket.socketpair()
    with server, client:
        requests: list[JsonObject] = [{"op": "get", "vault": "vault-test"}, {"op": "list"},
                                      {"op": "get", "vault": "vault-test", "system": "API 01", "extra": 1}]
        for request in requests:
            with pytest.raises(RequestError, match="invalid-request"):
                keeper.handler.handle(request, keeper.caller, Connection(server))
