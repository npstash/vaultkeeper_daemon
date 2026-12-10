"""Component tests of the vault reader with temporary vaults of maya-auth."""
from __future__ import annotations

from pathlib import Path

import pytest

from vaults import RECIPIENT, SYSTEMS, VAULT, make_vault
from vaultkeeper_daemon.vault_reader import EntryNotFound, VaultUnavailable, vault_secrets_reader


def test_reads_each_secret_of_a_system(tmp_path: Path) -> None:
    home = make_vault(tmp_path / VAULT)
    reader = vault_secrets_reader({VAULT: home}, RECIPIENT)
    assert dict(reader.read(VAULT, "Example API 01")) == SYSTEMS["Example API 01"]
    with pytest.raises(EntryNotFound) as unknown:
        reader.read(VAULT, "Example Gone 01")
    assert "Example Gone 01" not in str(unknown.value)
    with pytest.raises(EntryNotFound):
        reader.read("vault-other", "Example API 01")      # not configured


def test_only_the_clone_key_of_the_recipient_opens_the_vault(tmp_path: Path) -> None:
    home = make_vault(tmp_path / VAULT, recipient="other-clone")   # a key of another clone opens the vault
    reader = vault_secrets_reader({VAULT: home}, RECIPIENT)
    with pytest.raises(VaultUnavailable) as error:
        reader.read(VAULT, "Example API 01")
    assert "Example API 01" not in str(error.value)
    assert dict(vault_secrets_reader({VAULT: home}, "other-clone").read(VAULT, "Example API 01"))


def test_missing_mount_does_not_open(tmp_path: Path) -> None:
    reader = vault_secrets_reader({VAULT: tmp_path / "missing"}, RECIPIENT)
    with pytest.raises(VaultUnavailable):
        reader.read(VAULT, "Example API 01")


def test_writes_no_access_log(tmp_path: Path) -> None:
    home = make_vault(tmp_path / VAULT)
    before = (home / "access.log").read_text() if (home / "access.log").exists() else ""
    vault_secrets_reader({VAULT: home}, RECIPIENT).read(VAULT, "Example API 01")
    after = (home / "access.log").read_text() if (home / "access.log").exists() else ""
    assert after == before


def test_entry_id_only_for_a_vault_that_opens(tmp_path: Path) -> None:
    home = make_vault(tmp_path / VAULT)
    locked = make_vault(tmp_path / "vault-locked", approve=False)
    reader = vault_secrets_reader({VAULT: home, "vault-locked": locked}, RECIPIENT)
    first = reader.entry_id(vault=VAULT, entry="Example API 01")
    assert first is not None and len(first) == 32 and first == reader.entry_id(vault=VAULT, entry="Example API 01")
    assert reader.entry_id(vault=VAULT, entry="Example Gone 01") not in (None, first)   # it does not tell if the system exists
    assert reader.entry_id(vault="vault-locked", entry="Example API 01") is None
    assert reader.entry_id(vault="vault-other", entry="Example API 01") is None
    with pytest.raises(VaultUnavailable):
        reader.read("vault-locked", "Example API 01")
