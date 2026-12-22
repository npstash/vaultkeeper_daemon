"""Vault reader: one system of a configured vault, through the credential store of maya-creds."""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from pathlib import Path

from maya_creds import (Credential, CredentialStore, CredentialStoreError, CredentialStoreFactory, MissKind,
                       SecretNotFoundError, VaultHome)


class EntryNotFound(Exception):
    """The vault is not configured, or it has no such system. The message is a fixed text: no system name."""


class VaultUnavailable(Exception):
    """The vault does not open. The message is a fixed text: no system name and no text of maya-creds."""


class SecretsReader(ABC):
    """Gives the url, the authority information, the secrets and the entry ID of one system of one vault."""

    @abstractmethod
    def read(self, vault: str, entry: str) -> Credential:
        """Give the system `entry`: its url, its authority information and each secret.

        Raise EntryNotFound if the vault is not configured or has no such system.
        Raise VaultUnavailable if the vault does not open.
        """

    @abstractmethod
    def entry_id(self, vault: str, entry: str) -> str | None:
        """Give the entry ID of the system in the vault, or None if the vault is not configured or does not open."""


class VaultSecretsReader(SecretsReader):
    """Reads the configured vaults through a credential store with only the vault source.

    The store opens the vault at each read. Thus a new vault.json, e.g. after a git pull or a rotation of the
    master key, takes effect at the next request.
    """

    def __init__(self, vaults: Mapping[str, Path], store: CredentialStore) -> None:
        self._vaults = frozenset(vaults)
        self._store = store

    def read(self, vault: str, entry: str) -> Credential:
        if vault not in self._vaults:
            raise EntryNotFound("the vault is not configured")
        try:
            return self._store.get_credential(vault=vault, system=entry)
        except SecretNotFoundError as exc:
            kinds = {reason.kind for reason in exc.reasons}
            if MissKind.LOCKED in kinds:
                raise VaultUnavailable("no clone key of the recipient opens the vault") from None
            if MissKind.ABSENT in kinds:
                raise VaultUnavailable("the vault home is not mounted or holds no vault.json") from None
            raise EntryNotFound("the vault has no such system") from None
        except CredentialStoreError as exc:
            raise VaultUnavailable(f"the credential store failed: {type(exc).__name__}") from None

    def entry_id(self, vault: str, entry: str) -> str | None:
        return self._store.entry_id(vault=vault, system=entry) if vault in self._vaults else None


def vault_secrets_reader(vaults: Mapping[str, Path], recipient: str) -> SecretsReader:
    """The reader of the configured vaults. Only the clone key `recipient` opens a vault. No access log."""
    store = CredentialStoreFactory.vaults(homes=[VaultHome(name=name, path=path) for name, path in vaults.items()],
                                          recipient=recipient, access_log=False)
    return VaultSecretsReader(vaults=vaults, store=store)
