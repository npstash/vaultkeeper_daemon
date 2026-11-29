"""The Python steps of install.sh (DESIGN 7.5): the unit drop-in of the vaults, and the enrolment of vaultkeeper.

    main.py install-helper check-config --config FILE
    main.py install-helper dropin --config FILE --deploy-root DIR
    main.py install-helper enrol --config FILE
"""
from __future__ import annotations

import argparse
import importlib
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol, cast

from gustaw_vaultkeeper.config import SAFE_PATH, ConfigError, VaultConfig, load_config
from gustaw_vaultkeeper.dependencies import find
from gustaw_vaultkeeper.naming import recipient_name, vault_mount
from gustaw_vaultkeeper.vaultkeeper.vault_reader import PROJECT, VAULT_TOOL_REPO, VAULT_TOOL_SRC

ENCRYPTED = Path("/etc/credstore.encrypted")   # the folder of the .cred files of the vault tool (systemd-creds)
CREDENTIAL_PREFIX = "credstore."               # the vault tool names the credential of a recipient credstore.<recipient>


class _EnrolModule(Protocol):
    """The part of credstore that the enrolment uses: the CLI and the fingerprint of a public key."""

    def main(self, argv: list[str] | None = None) -> int: ...

    def fingerprint(self, public_pem: bytes) -> str: ...


def dropin(vaults: Sequence[VaultConfig], deploy_root: str, recipient: str, encrypted: Path = ENCRYPTED) -> str:
    """The drop-in of gustaw-vaultkeeper.service: the vault mounts, the key passphrase and the deploy root.

    One systemd credential holds the key passphrase of the recipient for each vault.
    The deploy root is <deployer home>/containers: the only folder of /home that the unit sees (DESIGN 9.2).
    """
    credential = CREDENTIAL_PREFIX + recipient
    lines = ["# Written by install.sh of gustaw_vaultkeeper. install.sh writes it again: do not edit it.",
             "[Service]"]
    for vault in vaults:
        lines.append(f"BindReadOnlyPaths={vault.home}:{vault_mount(vault.name)}")
    lines.append(f"LoadCredentialEncrypted={credential}:{encrypted / (credential + '.cred')}")
    if not SAFE_PATH.fullmatch(deploy_root) or "/../" in deploy_root + "/" or "//" in deploy_root:
        raise ConfigError(f"the deploy root {deploy_root!r} must be an absolute path without special characters")
    # The same path in the unit: the grants files are at the paths of the compose labels. "-": it can be missing.
    lines.append(f"BindReadOnlyPaths=-{deploy_root}")
    return "\n".join(lines) + "\n"


def _credstore(start: Path = PROJECT) -> _EnrolModule:
    src = find(VAULT_TOOL_REPO, start=start) / VAULT_TOOL_SRC
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))
    return cast(_EnrolModule, importlib.import_module("credstore"))


def _give_to_owner(home: Path, paths: Sequence[Path]) -> None:
    """Give the new files of root to the owner of the vault clone. The key file gets mode 0644 (DESIGN 7.5)."""
    owner = os.stat(home)
    for path in paths:
        if path.exists() and path.stat().st_uid != owner.st_uid:
            os.chown(path, owner.st_uid, owner.st_gid)


def enrol(vaults: Sequence[VaultConfig], module: _EnrolModule, recipient: str) -> list[str]:
    """Enrol vaultkeeper in each vault that has no key of it, with the enrol command of the vault tool.

    The command stores the key passphrase in the systemd credential of the recipient, or reuses it.
    Give the next steps for the deployer. The command and this function print no secret.
    """
    steps: list[str] = []
    for vault in vaults:
        key = vault.home / f"clone.{recipient}.key"
        if key.exists():
            print(f"{vault.name}: vaultkeeper has a key already ({key.name})")
            continue
        code = module.main(["--vault-home", str(vault.home), "enrol", recipient, "--provider", "systemd-creds"])
        if code != 0 or not key.is_file():
            raise RuntimeError(f"{vault.name}: the enrol command of the vault tool failed (exit code {code})")
        key.chmod(0o644)       # a root process without capabilities cannot read a file of mode 0600 of the deployer
        recipients = vault.home / "recipients"
        _give_to_owner(vault.home, [key, recipients, *(recipients / f"{recipient}{ext}"
                                                       for ext in (".pub", ".inf", ".master.enc")),
                                    vault.home / ".gitignore", vault.home / "access.log"])
        fingerprint = module.fingerprint((recipients / f"{recipient}.pub").read_bytes())
        approved = (recipients / f"{recipient}.master.enc").is_file()
        print(f"{vault.name}: recipient {recipient}, fingerprint {fingerprint}, {'approved' if approved else 'request'}")
        if approved:
            steps.append(f"{vault.name}: commit and push {recipients} in {vault.home}")
        else:
            steps.append(f"{vault.name}: commit and push {recipients / (recipient + '.pub')} and {recipient}.inf in "
                         f"{vault.home}, then approve the request {recipient} in another clone with the credentials "
                         f"skill (approve-enrol {recipient}); compare the fingerprint {fingerprint}")
    return steps


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="install-helper")
    parser.add_argument("command", choices=("check-config", "dropin", "enrol"))
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--deploy-root", help="<deployer home>/containers; required for dropin")
    args = parser.parse_args(argv)
    try:
        vaults = load_config(args.config)
        for vault in vaults:
            if not (vault.home / "vault.json").is_file():
                raise ConfigError(f"{vault.home} is not a vault clone: it has no vault.json")
        if args.command == "dropin":
            if not args.deploy_root:
                raise ConfigError("dropin needs --deploy-root")
            sys.stdout.write(dropin(vaults, args.deploy_root, recipient_name()))
        elif args.command == "enrol":
            for step in enrol(vaults, _credstore(), recipient_name()):
                print(f"next step: {step}")
    except (ConfigError, OSError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0
