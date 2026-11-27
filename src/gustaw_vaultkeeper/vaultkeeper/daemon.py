"""The daemon vaultkeeper: start of the unit gustaw-vaultkeeper.service."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from gustaw_vaultkeeper.audit import AuditLog
from gustaw_vaultkeeper.config import load_config
from gustaw_vaultkeeper.constants import CONFIG_FILE, VAULT_MOUNT_ROOT
from gustaw_vaultkeeper.docker_engine import SdkDockerEngine
from gustaw_vaultkeeper.docker_state import DockerState
from gustaw_vaultkeeper.grants import VAULTKEEPER_SCHEMA, GrantsLoader
from gustaw_vaultkeeper.hardening import harden_process
from gustaw_vaultkeeper.naming import recipient_name, vault_mount
from gustaw_vaultkeeper.peer import LinuxPeerSource, PeerIdentification
from gustaw_vaultkeeper.server import SocketServer, bound_listener, systemd_listener
from gustaw_vaultkeeper.vaultkeeper.credential_handler import CredentialHandler
from gustaw_vaultkeeper.vaultkeeper.vault_reader import VaultReader, credstore_factory


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="vaultkeeper", description="Give the gustaw services their credentials.")
    parser.add_argument("--config", type=Path, default=CONFIG_FILE)
    parser.add_argument("--vault-root", type=Path, default=VAULT_MOUNT_ROOT,
                        help="the folder of the read-only vault mounts of the unit")
    parser.add_argument("--socket", help="bind this socket path; default: the socket of the socket unit")
    args = parser.parse_args(argv)

    harden_process()            # before a secret is in memory
    vaults = load_config(args.config)
    engine = SdkDockerEngine()
    state = DockerState(engine)
    state.start()
    reader = VaultReader({v.name: vault_mount(v.name, args.vault_root) for v in vaults}, recipient_name(),
                         credstore_factory())
    for name, problem in reader.open_all().items():
        print(f"warning: vault {name} does not open: {problem}", file=sys.stderr)
    audit = AuditLog("vaultkeeper")
    handler = CredentialHandler(GrantsLoader("vaultkeeper", VAULTKEEPER_SCHEMA, state), reader, audit)
    identify = PeerIdentification(LinuxPeerSource(), engine, state).identify
    listener = bound_listener(args.socket) if args.socket else systemd_listener()
    print(f"vaultkeeper: serving {len(vaults)} vaults", file=sys.stderr)
    SocketServer(listener, identify, handler, audit).serve_forever()
    return 0
