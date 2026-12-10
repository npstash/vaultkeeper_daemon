"""The daemon: the server of the secrets protocol on the socket of the configuration.

    main.py serve --config FILE
"""
from __future__ import annotations

import argparse
import grp
import os
import sys
from collections.abc import Mapping
from pathlib import Path

from peercred_rpc import AuditSink, Method, ProtectionError, RpcServer, ServerConfig, protect_process, rpc_server

from vaultkeeper_daemon.audit import AuditLine, StdoutSink
from vaultkeeper_daemon.config import Activation, ConfigError, DaemonConfig, SocketConfig, load_config
from vaultkeeper_daemon.constants import METHOD, SERVER_NAME
from vaultkeeper_daemon.secrets_get import SecretsGet
from vaultkeeper_daemon.vault_reader import SecretsReader, vault_secrets_reader

SOCKET_MODE = 0o660


def server_config(config: DaemonConfig, audit: AuditSink | None = None) -> ServerConfig:
    """The configuration of the server of peercred-rpc. The audit lines go to `audit`, by default to stdout."""
    socket_path = config.socket.path if config.socket.activation is Activation.BIND else None
    return ServerConfig(SERVER_NAME, config.grants, socket_path=socket_path, limits=config.limits,
                        refused_labels=config.refused_labels, audit=AuditLine(audit or StdoutSink(), frozenset({METHOD})))


def daemon_methods(config: DaemonConfig, reader: SecretsReader) -> Mapping[str, Method]:
    """The methods of the daemon."""
    return {METHOD: SecretsGet(reader, config.vaults)}


def config_reader(config: DaemonConfig) -> SecretsReader:
    """The vault reader of the configured vaults and the recipient."""
    return vault_secrets_reader(config.vault_paths(), config.recipient)


def give_socket_to_group(socket: SocketConfig) -> None:
    """Give a socket that the daemon made the group of the clients and the mode 0660."""
    try:
        gid = grp.getgrnam(socket.group).gr_gid
    except KeyError:
        raise ConfigError(f"the group {socket.group} does not exist") from None
    os.chown(socket.path, -1, gid)
    os.chmod(socket.path, SOCKET_MODE)


def start(config: DaemonConfig) -> RpcServer:
    """The server of the daemon in production. The socket exists after the call."""
    server = rpc_server(server_config(config), daemon_methods(config, config_reader(config)))
    if config.socket.activation is Activation.BIND:
        try:
            give_socket_to_group(config.socket)
        except (ConfigError, OSError):
            server.shutdown()
            raise
    return server


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="serve", description="Give service containers the secrets of their vaults.")
    parser.add_argument("--config", type=Path, required=True, help="the configuration file of the daemon")
    args = parser.parse_args(argv)
    try:
        protect_process()           # before a secret is in memory
        config = load_config(args.config)
        server = start(config)
    except (ConfigError, ProtectionError, OSError, RuntimeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:     # e.g. the Docker Engine is not available: the server library gives no own error
        print(f"error: the server does not start: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    for vault in config.vaults:
        if not (vault.path / "vault.json").is_file():
            print(f"warning: vault {vault.name} is not mounted at {vault.path}", file=sys.stderr)
    print(f"{SERVER_NAME}: serving {len(config.vaults)} vaults", file=sys.stderr)
    server.serve_forever()
    return 0
