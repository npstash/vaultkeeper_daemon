"""Temporary vaults of the tests, made with maya_creds.testing. No keyring, no real vault."""
from __future__ import annotations

import shutil
from pathlib import Path

from maya_creds.testing import make_vault as make_test_vault

RECIPIENT = "vaultkeeper-test"
VAULT = "vault-example"
SYSTEMS: dict[str, dict[str, str]] = {"Example API 01": {"api-token-name": "example-token-1", "api-user-name": "example-user"},
                                      "Example DB 01": {"db-password-name": "example-password-1"}}


def make_vault(home: Path, systems: dict[str, dict[str, str]] | None = None,
               recipient: str | None = RECIPIENT, approve: bool = True) -> Path:
    """A temporary vault with `systems` and a plain clone key of `recipient`.

    Without `approve`, the wrapped master key of the recipient is removed: the enrolment is a request.
    """
    make_test_vault(home, SYSTEMS if systems is None else systems, recipient=recipient)
    if recipient is not None and not approve:
        (home / "recipients" / f"{recipient}.master.enc").unlink()
    return home


def update_vault(home: Path, systems: dict[str, dict[str, str]]) -> None:
    """Replace the files of the vault with a new vault, e.g. as a git pull after a rotation of the master key does."""
    new = make_vault(home.with_name(home.name + ".new"), systems)
    for path in new.iterdir():
        target = home / path.name
        if target.is_dir():
            shutil.rmtree(target)
        path.replace(target)
    new.rmdir()
