"""Vault reader: the secrets of one system of a configured vault, through the credential store of maya-auth."""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from pathlib import Path

from maya_auth import (CredentialStore, CredentialStoreBuilder, CredentialStoreError, MissKind, SecretNotFoundError,
                       VaultLocator)


class EntryNotFound(Exception):
    """The vault is not configured, or it has no such system. The message holds no system name."""


class VaultUnavailable(Exception):
    """The vault does not open. The message holds no system name."""


class SecretsReader(ABC):
    """Gives the secrets and the entry ID of one system of one vault."""

    @abstractmethod
    def read(self, vault: str, entry: str) -> Mapping[str, str]:
        """Give each secret of the system `entry`: secret key -> value.

        Raise EntryNotFound if the vault is not configured or has no such system.
        Raise VaultUnavailable if the vault does not open.
        """

    @abstractmethod
    def entry_id(self, vault: str, entry: str) -> str:
        """Give the entry ID of the system in the vault, or "" if the vault is not configured or does not open."""


class MountedVaults(VaultLocator):
    """The vault home of each configured vault: a fixed path. Another vault name has no vault home."""

    def __init__(self, vaults: Mapping[str, Path]) -> None:
        self._vaults = dict(vaults)

    def configured(self, vault: str) -> bool:
        """True if the configuration names the vault."""
        return vault in self._vaults

    def locate(self, vault: str) -> Path | None:
        home = self._vaults.get(vault)
        return home if home is not None and home.is_dir() else None

    def missing(self, vault: str) -> str:
        return f"the vault {vault} is not configured or not mounted"


class VaultSecretsReader(SecretsReader):
    """Reads the vaults through a credential store with only the vault source.

    The store opens the vault at each read. Thus a new vault.json, e.g. after a git pull or a rotation of the
    master key, takes effect at the next request.
    """

    def __init__(self, vaults: MountedVaults, store: CredentialStore) -> None:
        self._vaults = vaults
        self._store = store

    def read(self, vault: str, entry: str) -> Mapping[str, str]:
        if not self._vaults.configured(vault):
            raise EntryNotFound("the vault is not configured")
        try:
            return self._store.get_credential(vault, entry)
        except SecretNotFoundError as exc:
            kinds = {reason.kind for reason in exc.reasons}
            if kinds <= {MissKind.MISSING, MissKind.NOT_GRANTED}:
                raise EntryNotFound("the vault has no such system") from None
            # The texts of the other kinds hold no system name: they tell why the vault does not open.
            raise VaultUnavailable("; ".join(str(reason) for reason in exc.reasons
                                             if reason.kind in (MissKind.LOCKED, MissKind.ABSENT))) from None
        except CredentialStoreError as exc:
            raise VaultUnavailable(f"the credential store failed: {type(exc).__name__}") from None

    def entry_id(self, vault: str, entry: str) -> str:
        return self._store.entry_id(vault, entry) if self._vaults.configured(vault) else ""


def vault_secrets_reader(vaults: Mapping[str, Path], recipient: str) -> SecretsReader:
    """The reader of the configured vaults. Only the clone key `recipient` opens a vault. No access log."""
    locator = MountedVaults(vaults)
    store = CredentialStoreBuilder().with_vault(locator=locator, recipient=recipient, access_log=False).build()
    return VaultSecretsReader(locator, store)
