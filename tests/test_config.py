"""Unit tests of the configuration file of the daemon."""
from __future__ import annotations

from pathlib import Path

import pytest
from peercred_rpc import GrantsLocation, Limits

from vaultkeeper_daemon.config import (Activation, ConfigError, SocketConfig, VaultConfig, load_config,
                                       parse_config)

MINIMAL = """\
recipient: vaultkeeper-example
socket: {path: /run/example/vaultkeeper.sock, group: example-services}
grants: {deploy_root: /srv/example/containers}
vaults:
  - {name: vault-example, path: /run/example-vaults/vault-example}
"""


FULL = """\
recipient: vaultkeeper-example
socket: {path: /run/example-services/vaultkeeper.sock, group: example-services, activation: systemd}
grants: {deploy_root: /srv/example/containers, folder: "{deploy_folder}"}
vaults:
  - name: vault-example
    path: /run/maya-creds-vaultkeeper-daemon/vaults/vault-example
    clone: /srv/example/vaults/vault-example
refused_labels: [example.refused]
limits: {request_size_max: 1024, connections_max: 8, caller_connections_max: 2, idle_timeout_s: 5,
         grants_file_size_max: 2048}
"""


def test_configuration_with_each_key_is_valid() -> None:
    config = parse_config(FULL)
    assert config.recipient == "vaultkeeper-example"
    assert config.socket == SocketConfig("/run/example-services/vaultkeeper.sock", "example-services",
                                         Activation.SYSTEMD)
    assert config.grants == GrantsLocation("/srv/example/containers", "{deploy_folder}")
    assert config.vaults == (VaultConfig("vault-example", Path("/run/maya-creds-vaultkeeper-daemon/vaults/vault-example"),
                                         Path("/srv/example/vaults/vault-example")),)
    assert config.limits == Limits(request_size_max=1024, connections_max=8, caller_connections_max=2,
                                   idle_timeout_s=5.0, grants_file_size_max=2048)
    assert config.refused_labels == frozenset({"example.refused"})


def test_minimal_configuration_takes_the_defaults() -> None:
    config = parse_config(MINIMAL)
    assert config.socket.activation is Activation.SYSTEMD and config.socket.folder == "/run/example"
    assert config.grants.folder == "{deploy_folder}" and config.limits == Limits()
    assert config.vaults[0].clone is None and config.vaults[0].enrol_home == Path("/run/example-vaults/vault-example")
    assert config.vault_paths() == {"vault-example": Path("/run/example-vaults/vault-example")}


def test_optional_keys() -> None:
    config = parse_config(MINIMAL.replace("example-services}", "example-services, activation: bind}")
                          + "limits: {connections_max: 8, idle_timeout_s: 1.5}\nrefused_labels: [example.created]\n")
    assert config.socket.activation is Activation.BIND
    assert config.limits == Limits(connections_max=8, idle_timeout_s=1.5)
    assert config.refused_labels == frozenset({"example.created"})


@pytest.mark.parametrize("old, new", [
    ("recipient: vaultkeeper-example", "recipient: ../x"),
    ("recipient: vaultkeeper-example\n", ""),                                    # no recipient
    ("/run/example/vaultkeeper.sock", "run/vaultkeeper.sock"),                   # relative socket
    ("/run/example/vaultkeeper.sock", "/vaultkeeper.sock"),                      # no socket folder
    ("group: example-services", "group: Example Group"),
    ("group: example-services}", "group: example-services, activation: inetd}"),
    ("/srv/example/containers", "/srv/example/../containers"),
    ("deploy_root: /srv/example/containers}", "deploy_root: /srv/x, folder: '{user}'}"),
    ("/run/example-vaults/vault-example}", "'/run/a b'}"),                       # a space in a unit setting
    ("/run/example-vaults/vault-example}", "/run/a:/b}"),                        # a colon in a unit setting
    ("name: vault-example", "name: vault example"),
    ("path: /run/example-vaults/vault-example}", "path: /run/v, home: /x}"),      # unknown key
    ("vaults:\n  - {name: vault-example, path: /run/example-vaults/vault-example}\n", "vaults: []\n"),
    ("recipient: vaultkeeper-example", "recipient: vaultkeeper-example\nother: 1"),
])
def test_wrong_configuration_is_refused(old: str, new: str) -> None:
    assert old in MINIMAL
    with pytest.raises(ConfigError):
        parse_config(MINIMAL.replace(old, new))


@pytest.mark.parametrize("extra", [
    "  - {name: vault-example, path: /run/other}\n",                            # a name twice
    "  - {name: vault-other, path: /run/example-vaults/vault-example}\n",       # a path twice
    "limits: {connections_max: 0}\n",
    "limits: {connections_max: 1.5}\n",
    "limits: {connections_max: true}\n",
    "limits: {other_max: 1}\n",
    "refused_labels: example.created\n",
])
def test_wrong_lists_and_limits_are_refused(extra: str) -> None:
    with pytest.raises(ConfigError):
        parse_config(MINIMAL + extra)


def test_not_yaml_and_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        parse_config("recipient: [")
    with pytest.raises(ConfigError):
        load_config(tmp_path / "missing.yaml")
