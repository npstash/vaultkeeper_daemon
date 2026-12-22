"""QAS-003: a change of the own grants. A grants folder or file that another user or a container can change, or a
vault clone that a container can write, refuses each request."""
from __future__ import annotations

from pathlib import Path

import pytest
from peercred_rpc import ContainerMount

from daemons import GRANTS_FILE, OVERRIDE_FILE, caller_of, running_daemon, write_grants
from vaults import VAULT, make_vault

# maya-creds allows one credential store in each process: each test runs in its own process.
pytestmark = pytest.mark.forked

GRANTED = "secrets.get:\n  - {vault: vault-example}\n"
NOT_GRANTED = {"code": -32001, "message": "not granted"}


@pytest.mark.parametrize("target, mode", [("folder", 0o757), (GRANTS_FILE, 0o646), (OVERRIDE_FILE, 0o646),
                                          ("link", 0)])
def test_grants_that_another_user_can_change_refuse_each_request(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                 target: str, mode: int) -> None:
    monkeypatch.chdir(tmp_path)
    home = make_vault(tmp_path / "vaults" / VAULT)
    folder = tmp_path / "app"
    write_grants(folder, GRANTED, "secrets.get: []\n")
    with running_daemon(tmp_path, {VAULT: home}, caller_of(folder)) as daemon, daemon.client() as client:
        before = client.get(VAULT, "Example API 01")
        if target == "folder":
            folder.chmod(mode)
        elif target == "link":
            (folder / GRANTS_FILE).rename(tmp_path / "elsewhere.yaml")
            (folder / GRANTS_FILE).symlink_to(tmp_path / "elsewhere.yaml")
        else:
            (folder / target).chmod(mode)
        after = [client.get(VAULT, "Example API 01") for _ in range(3)]
    assert "result" in before
    assert all(response.get("error") == NOT_GRANTED for response in after)


def test_writable_container_mounts_refuse_each_request(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    home = make_vault(tmp_path / "vaults" / VAULT)
    folder = tmp_path / "app"
    write_grants(folder, GRANTED, "secrets.get: []\n")
    sources = [folder, tmp_path, folder / GRANTS_FILE, folder / OVERRIDE_FILE, home, tmp_path / "vaults"]
    allowed = 0
    for source in sources:
        mounts = [ContainerMount("d" * 64, str(source), writable=True)]
        with running_daemon(tmp_path, {VAULT: home}, caller_of(folder), mounts=mounts) as daemon, \
                daemon.client() as client:
            responses = [client.get(VAULT, "Example API 01") for _ in range(3)]
        assert all(response.get("error") == NOT_GRANTED for response in responses), source
        allowed += sum("result" in response for response in responses)
    assert allowed == 0
