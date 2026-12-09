"""The configuration file of the daemon: YAML with the host values. The format is in README.md."""
from __future__ import annotations

import dataclasses
import re
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

import yaml
from peercred_rpc import GrantsLocation, Limits

from vaultkeeper_daemon.constants import NAME_PATTERN

SAFE_PATH = re.compile(r"/[A-Za-z0-9._/@+-]*")     # no space, no quote and no ':' in a path of a unit setting
GROUP = re.compile(r"[a-z_][a-z0-9_-]{0,31}")
LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,127}")
TOP_KEYS = frozenset({"recipient", "socket", "grants", "vaults", "limits", "refused_labels"})
LIMIT_KEYS = frozenset(limit.name for limit in dataclasses.fields(Limits))


class ConfigError(ValueError):
    """The configuration is not valid."""


class Activation(Enum):
    """How the daemon gets its socket."""

    SYSTEMD = "systemd"     # the socket unit makes the socket and gives it to the daemon
    BIND = "bind"           # the daemon makes the socket itself


@dataclass(frozen=True)
class VaultConfig:
    """A vault that the daemon opens.

    `path` is the vault home that the daemon reads. `clone` is the vault clone on the host: the source of a
    read-only bind mount to `path`, and the place of the enrolment. Without `clone`, the daemon reads the
    vault clone at `path`.
    """

    name: str
    path: Path
    clone: Path | None = None

    @property
    def enrol_home(self) -> Path:
        """The vault clone that gets the clone key of the daemon."""
        return self.clone if self.clone is not None else self.path


@dataclass(frozen=True)
class SocketConfig:
    """The socket of the daemon: its path, the group of its clients and the activation."""

    path: str
    group: str
    activation: Activation = Activation.SYSTEMD

    @property
    def folder(self) -> str:
        """The folder of the socket."""
        return str(Path(self.path).parent)


@dataclass(frozen=True)
class DaemonConfig:
    """The complete configuration of the daemon."""

    recipient: str
    socket: SocketConfig
    grants: GrantsLocation
    vaults: tuple[VaultConfig, ...]
    limits: Limits = field(default_factory=Limits)
    refused_labels: frozenset[str] = frozenset()

    def vault_paths(self) -> dict[str, Path]:
        """The vault home that the daemon reads, for each vault name."""
        return {vault.name: vault.path for vault in self.vaults}


def _mapping(value: object, where: str, required: frozenset[str], optional: frozenset[str] = frozenset()
             ) -> dict[str, object]:
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise ConfigError(f"{where} must be a mapping")
    keys = set(value)
    missing, unknown = sorted(required - keys), sorted(keys - required - optional)
    if missing:
        raise ConfigError(f"{where} has no {', '.join(missing)}")
    if unknown:
        raise ConfigError(f"{where} has unknown keys: {', '.join(unknown)}")
    return {str(key): item for key, item in value.items()}


def _text(value: object, where: str, pattern: re.Pattern[str]) -> str:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ConfigError(f"{where} is not valid")
    return value


def _path(value: object, where: str) -> str:
    text = _text(value, where, SAFE_PATH)
    if "/../" in text + "/" or "/./" in text + "/" or "//" in text or (len(text) > 1 and text.endswith("/")):
        raise ConfigError(f"{where} must be an absolute normalized path")
    return text


def _socket(value: object) -> SocketConfig:
    item = _mapping(value, "socket", frozenset({"path", "group"}), frozenset({"activation"}))
    path = _path(item["path"], "socket.path")
    if path.count("/") < 2:
        raise ConfigError("socket.path must be in a folder below /")
    activation = item.get("activation", Activation.SYSTEMD.value)
    if activation not in {a.value for a in Activation}:
        raise ConfigError("socket.activation must be systemd or bind")
    return SocketConfig(path, _text(item["group"], "socket.group", GROUP), Activation(activation))


def _grants(value: object) -> GrantsLocation:
    item = _mapping(value, "grants", frozenset({"deploy_root"}), frozenset({"folder"}))
    deploy_root = _path(item["deploy_root"], "grants.deploy_root")
    folder = item.get("folder", "{deploy_folder}")
    if not isinstance(folder, str) or not folder:
        raise ConfigError("grants.folder must be a text")
    try:
        return GrantsLocation(deploy_root, folder)
    except ValueError as exc:
        raise ConfigError(f"grants: {exc}") from None


def _vaults(value: object) -> tuple[VaultConfig, ...]:
    if not isinstance(value, list) or not value:
        raise ConfigError("vaults must be a list with at least one vault")
    vaults: list[VaultConfig] = []
    for number, raw in enumerate(value, start=1):
        where = f"vaults item {number}"
        item = _mapping(raw, where, frozenset({"name", "path"}), frozenset({"clone"}))
        clone = item.get("clone")
        vaults.append(VaultConfig(_text(item["name"], f"{where}: name", re.compile(NAME_PATTERN)),
                                  Path(_path(item["path"], f"{where}: path")),
                                  Path(_path(clone, f"{where}: clone")) if clone is not None else None))
    if len({v.name for v in vaults}) != len(vaults):
        raise ConfigError("each vault name must be unique")
    if len({v.path for v in vaults}) != len(vaults):
        raise ConfigError("each vault path must be unique")
    return tuple(vaults)


def _whole(item: dict[str, object], key: str, default: int) -> int:
    number = item.get(key, default)
    if isinstance(number, bool) or not isinstance(number, int):
        raise ConfigError(f"limits.{key} must be a number without a fraction")
    return number


def _limits(value: object) -> Limits:
    default = Limits()
    if value is None:
        return default
    item = _mapping(value, "limits", frozenset(), LIMIT_KEYS)
    idle = item.get("idle_timeout_s", default.idle_timeout_s)
    if isinstance(idle, bool) or not isinstance(idle, (int, float)):
        raise ConfigError("limits.idle_timeout_s must be a number")
    try:
        return Limits(request_size_max=_whole(item, "request_size_max", default.request_size_max),
                      connections_max=_whole(item, "connections_max", default.connections_max),
                      caller_connections_max=_whole(item, "caller_connections_max", default.caller_connections_max),
                      idle_timeout_s=float(idle),
                      grants_file_size_max=_whole(item, "grants_file_size_max", default.grants_file_size_max))
    except ValueError as exc:
        raise ConfigError(f"limits: {exc}") from None


def _labels(value: object) -> frozenset[str]:
    if value is None:
        return frozenset()
    if not isinstance(value, list):
        raise ConfigError("refused_labels must be a list")
    return frozenset(_text(label, "an item of refused_labels", LABEL) for label in value)


def parse_config(text: str) -> DaemonConfig:
    """The configuration of a YAML text. Raise ConfigError for each error."""
    try:
        document = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigError(f"the configuration is not valid YAML: {exc}") from None
    top = _mapping(document, "the configuration", frozenset({"recipient", "socket", "grants", "vaults"}),
                   TOP_KEYS - {"recipient", "socket", "grants", "vaults"})
    return DaemonConfig(recipient=_text(top["recipient"], "recipient", re.compile(NAME_PATTERN)),
                        socket=_socket(top["socket"]), grants=_grants(top["grants"]), vaults=_vaults(top["vaults"]),
                        limits=_limits(top.get("limits")), refused_labels=_labels(top.get("refused_labels")))


def load_config(path: Path) -> DaemonConfig:
    """The configuration of a file."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"the configuration {path} cannot be read: {exc.strerror}") from None
    return parse_config(text)
