"""A running daemon for the tests: the real server of peercred-rpc with a test caller, and a client of the protocol."""
from __future__ import annotations

import dataclasses
import json
import os
import socket
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from collections.abc import Sequence

from peercred_rpc import Caller, ContainerMount, GrantsLocation, RpcServer, ServerBuilder

from fakes import MemoryAudit
from vaultkeeper_daemon.config import Activation, DaemonConfig, SocketConfig, VaultConfig
from vaultkeeper_daemon.daemon import config_reader, daemon_methods, server_config
from vaultkeeper_daemon.vault_reader import SecretsReader
from vaults import RECIPIENT, SYSTEMS

SOCKET = "vaultkeeper.sock"     # relative to the working folder: a socket path has at most 107 bytes
GRANTS_FILE = "maya-creds-vaultkeeper-daemon-grants.yaml"
OVERRIDE_FILE = "maya-creds-vaultkeeper-daemon-grants.override.yaml"


def write_grants(folder: Path, base: str | None, override: str | None = None) -> None:
    """Write the grants files of a deploy folder: owner only can write them."""
    folder.mkdir(parents=True, exist_ok=True)
    folder.chmod(0o755)
    for name, text in ((GRANTS_FILE, base), (OVERRIDE_FILE, override)):
        if text is not None:
            (folder / name).write_text(text, encoding="utf-8")
            (folder / name).chmod(0o644)


def caller_of(folder: Path) -> Caller:
    """A caller container with the deploy folder `folder`."""
    return Caller("c" * 64, "sha256:" + "1" * 64, str(folder), "app", folder.name, os.getuid(), os.getgid())


class Client:
    """One connection to the daemon. Each request waits for its response."""

    def __init__(self, path: str) -> None:
        self._socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._socket.settimeout(10)
        self._socket.connect(path)
        self._reader = self._socket.makefile("rb")
        self._id = 0

    def send_line(self, line: str) -> dict[str, object]:
        self._socket.sendall(line.encode() + b"\n")
        response: dict[str, object] = json.loads(self._reader.readline())
        return response

    def call(self, method: str, params: dict[str, object]) -> dict[str, object]:
        self._id += 1
        return self.send_line(json.dumps({"jsonrpc": "2.0", "id": self._id, "method": method, "params": params}))

    def get(self, vault: str, entry: str) -> dict[str, object]:
        return self.call("secrets.get", {"vault": vault, "entry": entry})

    def close(self) -> None:
        self._reader.close()
        self._socket.close()


@dataclasses.dataclass
class RunningDaemon:
    server: RpcServer
    audit: MemoryAudit
    config: DaemonConfig

    @contextmanager
    def client(self) -> Iterator[Client]:
        client = Client(SOCKET)
        try:
            yield client
        finally:
            client.close()


def daemon_config(root: Path, vaults: dict[str, Path], recipient: str = RECIPIENT) -> DaemonConfig:
    """A configuration with the deploy root `root` and a socket that the daemon binds."""
    return DaemonConfig(recipient=recipient, socket=SocketConfig(SOCKET, "example-services", Activation.BIND),
                        grants=GrantsLocation(str(root)),
                        vaults=tuple(VaultConfig(name, home) for name, home in vaults.items()))


def audit_records(daemon: RunningDaemon) -> list[dict[str, object]]:
    """The JSON objects of the audit lines of the daemon."""
    records: list[dict[str, object]] = []
    for line in daemon.audit.lines:
        assert line.startswith("AUDIT ")
        record = json.loads(line.removeprefix("AUDIT "))
        assert isinstance(record, dict)
        records.append(record)
    return records


_readers: dict[str, tuple[DaemonConfig, SecretsReader]] = {}


def process_reader(config: DaemonConfig) -> SecretsReader:
    """The vault reader of the process. maya-creds allows one credential store in each process.

    A test runs in its own process (mark forked). All daemons of one test must have the same vaults and recipient.
    """
    if "reader" not in _readers:
        _readers["reader"] = (config, config_reader(config))
    first, reader = _readers["reader"]
    if (first.vault_paths(), first.recipient) != (config.vault_paths(), config.recipient):
        raise AssertionError("each daemon of a test must have the same vaults and recipient: split the test")
    return reader


@contextmanager
def running_daemon(root: Path, vaults: dict[str, Path], caller: Caller | None, recipient: str = RECIPIENT,
                   mounts: Sequence[ContainerMount] = ()) -> Iterator[RunningDaemon]:
    """The daemon of `daemon_config` with the test caller `caller`. The working folder must be `root`.

    The daemon uses the vault reader of the process: see process_reader.
    """
    config = daemon_config(root, vaults, recipient)
    audit = MemoryAudit()
    Path(SOCKET).unlink(missing_ok=True)
    server = (ServerBuilder(server_config(config, audit))
              .methods(daemon_methods(config, process_reader(config)))
              .with_test_caller(caller, mounts=mounts)
              .build())
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield RunningDaemon(server, audit, config)
    finally:
        server.shutdown()
        thread.join(timeout=10)
    assert_no_names(audit.lines)


def assert_no_names(lines: list[str]) -> None:
    """No audit line holds a system name, a secret name or a secret value of the test vaults.

    Each system name of the tests starts with "Example ". The secret names and values are those of SYSTEMS.
    """
    words = {"Example "} | {key for secrets in SYSTEMS.values() for key in secrets} | \
        {value for secrets in SYSTEMS.values() for value in secrets.values()}
    for line in lines:
        record = json.loads(line.removeprefix("AUDIT "))
        assert isinstance(record, dict)
        assert list(record) == ["time", "vault", "function", "entry_id", "caller", "result", "reason"], line
        found = [word for word in words if word in line]
        assert not found, line
