"""QAS-001: an ungranted credential. The daemon with a temporary vault and a test caller."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from daemons import audit_records, caller_of, running_daemon, write_grants
from vaults import SYSTEMS, VAULT, make_vault

# maya-creds allows one credential store in each process: each test runs in its own process.
pytestmark = pytest.mark.forked


def test_ungranted_and_unknown_give_equal_responses_without_secrets(tmp_path: Path,
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    home = make_vault(tmp_path / "vaults" / VAULT)
    other = make_vault(tmp_path / "vaults" / "vault-other", {"Example Other 01": {"key": "example-key-1"}})
    write_grants(tmp_path / "app", "secrets.get: []\n", "secrets.get:\n  - {vault: vault-example}\n")
    vaults = {VAULT: home, "vault-other": other}
    with running_daemon(tmp_path, vaults, caller_of(tmp_path / "app")) as daemon, daemon.client() as client:
        responses = [client.get(vault, entry) for vault, entry in [
            ("vault-other", "Example Other 01"),       # exists, the vault is not granted
            ("vault-other", "Example Gone 01"),        # does not exist, the vault is not granted
            (VAULT, "Example Gone 01"),                # does not exist, the vault is granted
            ("vault-unknown", "Example API 01")]]      # the vault is not configured
        granted = client.get(VAULT, "Example API 01")
    errors = [response["error"] for response in responses]
    assert all(error == {"code": -32001, "message": "not granted"} for error in errors)
    text = json.dumps(responses)
    values = [value for secrets in SYSTEMS.values() for value in secrets.values()] + ["example-key-1"]
    assert not any(value in text for value in values)
    assert granted["result"] == {"url": None, "authority_info": [], "secrets": SYSTEMS["Example API 01"]}       # the same daemon gives the granted vault
    refused = [record for record in audit_records(daemon) if record["result"] == "refused"]
    assert len(refused) == 4
    assert "Example" not in "\n".join(daemon.audit.lines)          # no system name in the audit
