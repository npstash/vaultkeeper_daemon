"""Unit tests of the credential handler secrets.get, with a fake vault reader and a fake call context."""
from __future__ import annotations

from pathlib import Path

import pytest
from maya_creds import Credential
from peercred_rpc import Failed, Grants, InvalidGrant, InvalidParams, NotGranted, Params, PathKind

from fakes import FakeContext, FakeGuard
from vaultkeeper_daemon.config import VaultConfig
from vaultkeeper_daemon.secrets_get import SecretsGet, SecretsQuery
from vaultkeeper_daemon.vault_reader import EntryNotFound, SecretsReader, VaultUnavailable


class FakeReader(SecretsReader):
    """One vault with one system, or a vault that does not open."""

    def __init__(self, opens: bool = True) -> None:
        self.opens = opens
        self.reads: list[tuple[str, str]] = []

    def read(self, vault: str, entry: str) -> Credential:
        self.reads.append((vault, entry))
        if not self.opens:
            raise VaultUnavailable("no clone key opens the vault")
        if (vault, entry) != ("vault-example", "Example API 01"):
            raise EntryNotFound("the vault has no such system")
        return Credential(url="https://api.example.com", authority_info=("Example authority", "Example contact"),
                          secrets={"token": "example-token-1"})

    def entry_id(self, vault: str, entry: str) -> str | None:
        return None if not self.opens or vault != "vault-example" else "0" * 32


VAULTS = (VaultConfig("vault-example", Path("/run/vk/vault-example"), Path("/srv/example/vaults/vault-example")),
          VaultConfig("vault-other", Path("/run/vk/vault-other")))


def method(reader: SecretsReader) -> SecretsGet:
    return SecretsGet(reader, VAULTS)


def grants(*vaults: str) -> Grants:
    return Grants(entries={"secrets.get": tuple({"vault": vault} for vault in vaults)})


def test_parse_reads_vault_and_entry() -> None:
    params = Params({"vault": "vault-example", "entry": "Example API 01"})
    assert method(FakeReader()).parse(params) == SecretsQuery("vault-example", "Example API 01")
    assert params.unknown() == []
    for values in ({"vault": "vault example", "entry": "x"}, {"vault": "vault-example", "entry": "x" * 257},
                   {"vault": "vault-example"}, {"vault": "", "entry": "x"}):
        with pytest.raises(InvalidParams):
            method(FakeReader()).parse(Params(values))


def test_grant_entry_gives_exactly_one_vault() -> None:
    handler = method(FakeReader())
    handler.check_grant({"vault": "vault-example"})
    for entry in ({"vault": "vault-example", "system": "Example API 01"}, {}, {"vault": 1}, {"vault": "a b"}):
        with pytest.raises(InvalidGrant):
            handler.check_grant(entry)


def test_granted_vault_gives_the_secrets_and_audits_vault_and_entry_id() -> None:
    guard = FakeGuard()
    context = FakeContext(grants("vault-other", "vault-example"), guard)
    result = method(FakeReader()).call(SecretsQuery("vault-example", "Example API 01"), context)
    assert result == {"url": "https://api.example.com", "authority_info": ["Example authority", "Example contact"],
                      "secrets": {"token": "example-token-1"}}
    assert context.details == {"vault": "vault-example", "entry_id": "0" * 32}
    assert guard.checks == [("/run/vk/vault-example", PathKind.FOLDER, True, False),          # the mount in the unit
                            ("/srv/example/vaults/vault-example", PathKind.FOLDER, True, False)]  # the clone


@pytest.mark.parametrize("refused", ["/run/vk/vault-example", "/srv/example/vaults/vault-example"])
def test_refused_vault_path_gives_a_refusal_without_a_read(refused: str) -> None:
    reader = FakeReader()
    context = FakeContext(grants("vault-example"), FakeGuard(frozenset({refused})))
    with pytest.raises(NotGranted):
        method(reader).call(SecretsQuery("vault-example", "Example API 01"), context)
    assert reader.reads == []


def test_not_granted_and_unknown_give_the_same_refusal() -> None:
    reader = FakeReader()
    handler = method(reader)
    refused = FakeContext(grants("vault-other"))
    with pytest.raises(NotGranted):
        handler.call(SecretsQuery("vault-example", "Example API 01"), refused)
    assert reader.reads == []                            # no vault read without a grant
    assert refused.details == {"vault": "vault-example", "entry_id": "0" * 32}   # the entry ID before the grant check
    with pytest.raises(NotGranted) as unknown:
        handler.call(SecretsQuery("vault-example", "Example Gone 01"), FakeContext(grants("vault-example")))
    assert "Example Gone 01" not in unknown.value.detail
    with pytest.raises(NotGranted):                       # granted, not configured
        handler.call(SecretsQuery("vault-missing", "Example API 01"), FakeContext(grants("vault-missing")))


def test_granted_vault_that_does_not_open_fails() -> None:
    handler = method(FakeReader(opens=False))
    context = FakeContext(grants("vault-example"))
    with pytest.raises(Failed, match="the vault does not open"):
        handler.call(SecretsQuery("vault-example", "Example API 01"), context)
    assert context.details == {"vault": "vault-example", "entry_id": ""}
    with pytest.raises(NotGranted):
        handler.call(SecretsQuery("vault-example", "Example API 01"), FakeContext(grants()))
