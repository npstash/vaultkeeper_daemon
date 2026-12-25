"""Unit tests of the assembly of the daemon: the configuration of the server and the group of a bound socket."""
from __future__ import annotations

import grp
import os
import socket
import stat
from pathlib import Path

import pytest

from fakes import MemoryAudit
from vaultkeeper_daemon.audit import AuditLine, safe_reason
from vaultkeeper_daemon.config import Activation, ConfigError, SocketConfig, parse_config
from vaultkeeper_daemon.daemon import daemon_methods, give_socket_to_group, server_config
from vaultkeeper_daemon.secrets_get import SecretsGet
from vaultkeeper_daemon.vault_reader import vault_secrets_reader

CONFIG = """\
recipient: vaultkeeper-example
socket: {path: /run/example-services/vaultkeeper.sock, group: example-services}
grants: {deploy_root: /srv/example/containers, folder: "{deploy_root}/{project}"}
vaults:
  - {name: vault-example, path: /run/vk/vault-example}
limits: {connections_max: 8}
refused_labels: [example.created]
"""


def test_server_config_takes_the_values_of_the_configuration() -> None:
    config = parse_config(CONFIG)
    server = server_config(config)
    assert (server.name, server.socket_path, server.grants, server.limits, server.refused_labels) == (
        "maya-creds-vaultkeeper-daemon", None, config.grants, config.limits, frozenset({"example.created"}))
    assert server.audit is not None
    bind = parse_config(CONFIG.replace("example-services}", "example-services, activation: bind}"))
    assert server_config(bind).socket_path == "/run/example-services/vaultkeeper.sock"


@pytest.mark.forked                  # maya-creds allows one credential store in each process
def test_the_daemon_has_only_secrets_get() -> None:
    config = parse_config(CONFIG)
    methods = daemon_methods(config, vault_secrets_reader(config.vault_paths(), config.recipient))
    assert list(methods) == ["secrets.get"] and isinstance(methods["secrets.get"], SecretsGet)


def test_bound_socket_gets_the_group_and_mode_0660(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    group = grp.getgrgid(os.getgid()).gr_name
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind("vk.sock")
    with listener:
        give_socket_to_group(SocketConfig("vk.sock", group, Activation.BIND))
        info = os.stat("vk.sock")
    assert stat.S_IMODE(info.st_mode) == 0o660 and info.st_gid == os.getgid()
    with pytest.raises(ConfigError):
        give_socket_to_group(SocketConfig("vk.sock", "no-such-group-example", Activation.BIND))


def test_audit_line_has_exactly_the_fields_of_the_daemon() -> None:
    memory = MemoryAudit()
    audit = AuditLine(memory, frozenset({"secrets.get"}))
    audit.write('AUDIT {"time":"2026-12-09T10:00:00.000000Z","daemon":"maya-creds-vaultkeeper-daemon",'
                '"op":"secrets.get","caller":{"deploy_folder":"/srv/example/containers/app","service":"app",'
                '"project":"app","container_id":"' + "c" * 64 + '","image_id":"sha256:1"},'
                '"details":{"vault":"vault-example","entry_id":"' + "0" * 32 + '","reason":"x"},"result":"refused"}')
    audit.write('AUDIT {"time":"2026-12-09T10:00:01.000000Z","daemon":"maya-creds-vaultkeeper-daemon",'
                '"op":"secrets.get","caller":null,"details":{"reason":"the caller is not identified"},'
                '"result":"refused"}')
    assert memory.lines == [
        'AUDIT {"time":"2026-12-09T10:00:00.000000Z","vault":"vault-example","function":"secrets.get",'
        '"entry_id":"' + "0" * 32 + '","caller":"' + "c" * 64 + '","result":"refused","reason":"x"}',
        'AUDIT {"time":"2026-12-09T10:00:01.000000Z","vault":"","function":"secrets.get","entry_id":"",'
        '"caller":"","result":"refused","reason":"the caller is not identified"}']
    audit.write('AUDIT {"time":"t","op":"secrets.get","caller":null,"details":{"reason":"client closed"},'
                '"result":"allowed"}')
    assert memory.lines[-1].endswith('"result":"allowed","reason":""}')     # no reason for an allowed request
    audit.write('AUDIT {"time":"t","op":"Example API 01","caller":null,"details":{"reason":"unknown method"},'
                '"result":"refused"}')
    assert '"function":"?"' in memory.lines[-1] and "Example" not in memory.lines[-1]


def test_server_line_that_is_not_json_gives_a_line_with_empty_fields() -> None:
    memory = MemoryAudit()
    audit = AuditLine(sink=memory, functions=frozenset({"secrets.get"}))
    audit.write(line="AUDIT Example API 01 is not JSON")
    audit.write(line='AUDIT ["Example API 01"]')
    empty = 'AUDIT {"time":"","vault":"","function":"?","entry_id":"","caller":"","result":"","reason":""}'
    assert memory.lines == [empty, empty]


def test_reason_loses_the_free_text_of_the_client_and_of_a_grants_file() -> None:
    assert safe_reason("unknown params: Example API 01, token") == "unknown params"
    assert safe_reason("unknown members: Example API 01") == "unknown members"
    assert safe_reason("app-grants.override.yaml is not valid: line 2: {vault: v, system: Example API 01}") == \
        "app-grants.override.yaml is not valid"
    assert safe_reason("no grant entry gives the vault") == "no grant entry gives the vault"
    assert len(safe_reason("x" * 1000)) == 300
