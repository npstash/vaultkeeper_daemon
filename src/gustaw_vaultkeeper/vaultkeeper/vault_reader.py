"""Vault reader: one credstore Store for each configured vault (DESIGN 5.2).

The Store uses only the clone key of vaultkeeper (`recipient`) and writes no access log. The key
file names the systemd-creds provider. A new vault.json (other modification time, size or inode)
gives a new Store, thus also a new master key after a rotation.
"""
from __future__ import annotations

import importlib
import os
import sys
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, cast

from gustaw_vaultkeeper.dependencies import find

PROJECT = Path(__file__).resolve().parents[3]       # src/gustaw_vaultkeeper/vaultkeeper/ -> the project
VAULT_TOOL_REPO = "maya-agent-kit"
VAULT_TOOL_SRC = Path("tools") / "auth" / "src"


class VaultCredential(Protocol):
    """What vaultkeeper reads from a Credential of credstore."""

    @property
    def url(self) -> str | None: ...

    @property
    def authority_info(self) -> tuple[str, ...]: ...

    def secrets(self) -> Mapping[str, str]: ...


class VaultStore(Protocol):
    """The part of credstore.Store that vaultkeeper uses."""

    def open(self) -> None: ...

    def get_credential(self, system: str) -> VaultCredential: ...

    def entry_id(self, system: str) -> str: ...


StoreFactory = Callable[[Path, str], VaultStore]
"""Store(vault home, recipient) with access_log=False."""


class _CredstoreModule(Protocol):
    def Store(self, vault_home: Path, *, recipient: str, access_log: bool) -> VaultStore: ...  # noqa: N802


def credstore_factory(start: Path = PROJECT) -> StoreFactory:
    """credstore.Store of maya-agent-kit, found with the rule submodule-dependencies."""
    src = find(VAULT_TOOL_REPO, start=start) / VAULT_TOOL_SRC
    if not (src / "credstore.py").is_file():
        raise RuntimeError(f"credstore is not found in {src}")
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))
    module = cast(_CredstoreModule, importlib.import_module("credstore"))

    def factory(home: Path, recipient: str) -> VaultStore:
        return module.Store(home, recipient=recipient, access_log=False)
    return factory


class VaultUnavailable(Exception):
    """The vault does not open, e.g. before the approval of the enrolment."""


@dataclass
class _Opened:
    store: VaultStore
    stamp: tuple[int, int, int]


def _stamp(home: Path) -> tuple[int, int, int]:
    info = os.stat(home / "vault.json")
    return info.st_mtime_ns, info.st_size, info.st_ino


class VaultReader:
    def __init__(self, vaults: Mapping[str, Path], recipient: str, factory: StoreFactory) -> None:
        self._homes = dict(vaults)
        self._recipient = recipient
        self._factory = factory
        self._opened: dict[str, _Opened] = {}
        self._lock = threading.Lock()

    def names(self) -> list[str]:
        return sorted(self._homes)

    def open_all(self) -> dict[str, str]:
        """Open each vault. Give the error of each vault that does not open."""
        errors: dict[str, str] = {}
        for name in self.names():
            try:
                self._store(name)
            except VaultUnavailable as exc:
                errors[name] = str(exc)
        return errors

    def _store(self, vault: str) -> VaultStore:
        home = self._homes[vault]
        with self._lock:
            try:
                stamp = _stamp(home)
            except OSError as exc:
                self._opened.pop(vault, None)
                raise VaultUnavailable(f"vault.json cannot be read: {exc.strerror}") from None
            opened = self._opened.get(vault)
            if opened is not None and opened.stamp == stamp:
                return opened.store
            store = self._factory(home, self._recipient)
            try:
                store.open()
            except RuntimeError as exc:      # credstore.CredentialError
                self._opened.pop(vault, None)
                raise VaultUnavailable(str(exc)) from None
            self._opened[vault] = _Opened(store, stamp)
            return store

    def known(self, vault: str) -> bool:
        return vault in self._homes

    def entry_id(self, vault: str, system: str) -> str:
        """The entry ID of (vault, system), or "" if the vault does not open or the name is not valid."""
        if vault not in self._homes:
            return ""
        try:
            return self._store(vault).entry_id(system)
        except (VaultUnavailable, RuntimeError):
            return ""

    def get(self, vault: str, system: str) -> VaultCredential | None:
        """The credential, or None if the vault has no such system. VaultUnavailable if the vault does not open."""
        store = self._store(vault)
        try:
            return store.get_credential(system)
        except RuntimeError:                 # credstore.CredentialError: an unknown system
            return None
