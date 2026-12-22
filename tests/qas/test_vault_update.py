"""QAS-007: a vault update. The daemon uses the new vault files without a restart."""
from __future__ import annotations

from pathlib import Path

import pytest

from daemons import caller_of, running_daemon, write_grants
from vaults import SYSTEMS, VAULT, make_vault, update_vault

# maya-creds allows one credential store in each process: each test runs in its own process.
pytestmark = pytest.mark.forked


def test_new_system_after_a_pull_without_restart(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    home = make_vault(tmp_path / "vaults" / VAULT)
    write_grants(tmp_path / "app", "secrets.get:\n  - {vault: vault-example}\n")
    with running_daemon(tmp_path, {VAULT: home}, caller_of(tmp_path / "app")) as daemon, daemon.client() as client:
        before = client.get(VAULT, "Example New 01")
        update_vault(home, {**SYSTEMS, "Example New 01": {"api-token-name": "example-new"},   # the deployer pulls the clone
                            "Example API 01": {"api-token-name": "example-token-2", "api-user-name": "example-user"}})
        new = client.get(VAULT, "Example New 01")
        changed = client.get(VAULT, "Example API 01")
    assert before["error"] == {"code": -32001, "message": "not granted"}
    assert new["result"] == {"url": None, "authority_info": [], "secrets": {"api-token-name": "example-new"}}
    assert changed["result"] == {"url": None, "authority_info": [], "secrets": {"api-token-name": "example-token-2", "api-user-name": "example-user"}}
