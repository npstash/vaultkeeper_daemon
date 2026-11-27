"""Credential handler: the operation get (DESIGN 6.1.2 and 7.3)."""
from __future__ import annotations

from gustaw_vaultkeeper.audit import ALLOWED, FAILED, REFUSED, AuditLog
from gustaw_vaultkeeper.grants import GrantsLoader
from gustaw_vaultkeeper.identity import Identity
from gustaw_vaultkeeper.protocol import Failed, InvalidRequest, JsonObject, Refused, RequestError, ok, only_fields, text
from gustaw_vaultkeeper.server import Connection, RequestHandler
from gustaw_vaultkeeper.vaultkeeper.vault_reader import VaultReader, VaultUnavailable


class CredentialHandler(RequestHandler):
    def __init__(self, grants: GrantsLoader, reader: VaultReader, audit: AuditLog) -> None:
        self._grants = grants
        self._reader = reader
        self._audit = audit

    def handle(self, request: JsonObject, identity: Identity, conn: Connection) -> None:
        details: dict[str, object] = {}
        try:
            if request["op"] != "get":
                raise InvalidRequest("unknown operation")
            only_fields(request, {"vault", "system"})
            vault, system = text(request, "vault"), text(request, "system")
            details["vault"] = vault
            details["entry_id"] = self._reader.entry_id(vault, system)
            grants = self._grants.load(identity.deploy_folder)
            if not any(e["vault"] == vault and e["system"] == system for e in grants.of("get")):
                raise Refused("no grant entry gives the pair")
            if not self._reader.known(vault):
                raise Refused("the vault is not configured")
            try:
                credential = self._reader.get(vault, system)
            except VaultUnavailable as exc:
                raise Failed(f"the vault does not open: {exc}") from None
            if credential is None:
                raise Refused("the vault has no such system")
            result = {"url": credential.url, "authority_info": list(credential.authority_info),
                      "secrets": dict(credential.secrets())}
        except RequestError as exc:
            # The detail can hold no system name: the messages above give none.
            self._audit.write("get" if request["op"] == "get" else str(request["op"])[:64], identity,
                              FAILED if isinstance(exc, Failed) else REFUSED, {**details, "reason": exc.detail})
            raise
        self._audit.write("get", identity, ALLOWED, details)
        conn.send(ok(result))
