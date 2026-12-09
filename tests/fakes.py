"""Test doubles: an audit sink in memory, a path guard and a call context of peercred-rpc."""
from __future__ import annotations

import os

from peercred_rpc import AuditSink, CallContext, Caller, Grants, NotGranted, PathFacts, PathGuard, PathKind

CALLER = Caller("c" * 64, "sha256:" + "1" * 64, "/srv/example/containers/app", "app", "app", 1000, 1000)


class MemoryAudit(AuditSink):
    """Keeps the audit lines."""

    def __init__(self) -> None:
        self.lines: list[str] = []

    def write(self, line: str) -> None:
        self.lines.append(line)


class FakeGuard(PathGuard):
    """Keeps each checked path. Refuses each path of `refused`, and a missing path without `missing_ok`."""

    def __init__(self, refused: frozenset[str] = frozenset()) -> None:
        self.refused = refused
        self.checks: list[tuple[str, PathKind, bool, bool]] = []

    def check(self, path: str, *, kind: PathKind = PathKind.FILE_OR_FOLDER, owner: int | None = None,
              missing_ok: bool = False, parents: bool = False, fresh: bool = False) -> PathFacts:
        self.checks.append((path, kind, missing_ok, parents))
        if path in self.refused:
            raise NotGranted(f"{path} is refused")
        if not missing_ok and not os.path.lexists(path):
            raise NotGranted(f"{path} does not exist")
        return PathFacts(path, path, True, owner if owner is not None else 1000)


class FakeContext(CallContext):
    """One request of a fixed caller with fixed grants. Keeps the audit details."""

    def __init__(self, grants: Grants, guard: PathGuard | None = None, method: str = "secrets.get") -> None:
        self._grants = grants
        self._guard = guard or FakeGuard()
        self._method = method
        self.details: dict[str, object] = {}

    @property
    def method(self) -> str:
        return self._method

    @property
    def caller(self) -> Caller:
        return CALLER

    @property
    def grants(self) -> Grants:
        return self._grants

    def audit(self, **details: object) -> None:
        self.details.update(details)

    def audit_now(self) -> None:
        return None

    @property
    def paths(self) -> PathGuard:
        return self._guard
