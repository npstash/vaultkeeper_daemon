"""Credential handler: the method secrets.get of the secrets protocol."""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from peercred_rpc import (CallContext, Failed, GrantEntry, InvalidGrant, JsonValue, NotGranted, Params, PathKind,
                          RequestMethod)

from vaultkeeper_daemon.config import VaultConfig
from vaultkeeper_daemon.constants import ENTRY_LENGTH_MAX, METHOD, NAME_PATTERN
from vaultkeeper_daemon.vault_reader import EntryNotFound, SecretsReader, VaultUnavailable


@dataclass(frozen=True)
class SecretsQuery:
    """The parameters of secrets.get: the vault name and the system name."""

    vault: str
    entry: str


class SecretsGet(RequestMethod[SecretsQuery]):
    """Gives the url, the authority information and the secrets of one system if a grant entry of the caller gives
    its vault.

    A vault that is not granted and a system that does not exist give the same refusal. A granted vault that
    does not open gives a failure. The audit line gets the vault name and the entry ID, never the system name.
    """

    def __init__(self, reader: SecretsReader, vaults: Sequence[VaultConfig]) -> None:
        self._reader = reader
        self._vaults = {vault.name: vault for vault in vaults}

    def parse(self, params: Params) -> SecretsQuery:
        return SecretsQuery(params.text("vault", pattern=NAME_PATTERN),
                            params.text("entry", max_length=ENTRY_LENGTH_MAX))

    def check_grant(self, entry: GrantEntry) -> None:
        vault = entry.get("vault")
        if set(entry) != {"vault"} or not isinstance(vault, str) or not re.fullmatch(NAME_PATTERN, vault):
            raise InvalidGrant(f"an entry of {METHOD} has exactly the field vault with a vault name")

    def call(self, params: SecretsQuery, context: CallContext) -> JsonValue:
        # The entry ID goes into the audit line also for a refusal. Without an entry ID, the field is empty.
        entry_id = self._reader.entry_id(vault=params.vault, entry=params.entry)
        context.audit(vault=params.vault, entry_id=entry_id if entry_id is not None else "")
        if not any(entry.get("vault") == params.vault for entry in context.grants.of(METHOD)):
            raise NotGranted("no grant entry gives the vault")
        vault = self._vaults.get(params.vault)
        if vault is None:
            raise NotGranted("the vault is not configured")
        # A container that can write the vault clone can put another vault in its place.
        context.paths.check(str(vault.path), kind=PathKind.FOLDER, missing_ok=True)
        if vault.clone is not None:
            context.paths.check(str(vault.clone), kind=PathKind.FOLDER, missing_ok=True)
        try:
            credential = self._reader.read(params.vault, params.entry)
        except EntryNotFound as exc:
            raise NotGranted(str(exc)) from None
        except VaultUnavailable as exc:
            raise Failed(f"the vault does not open: {exc}") from None
        return {"url": credential.url, "authority_info": list(credential.authority_info),
                "secrets": dict(credential.secrets)}
