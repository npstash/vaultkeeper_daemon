"""Audit line of the daemon: the fields date-time, vault, function, entry ID, caller ID and result.

The server of peercred-rpc writes its own audit format. AuditLine is a decorator of an AuditSink: it reads
each line of the server and writes the line of the daemon to the next sink.
"""
from __future__ import annotations

import json
import sys

from peercred_rpc import AuditSink

PREFIX = "AUDIT "


class StdoutSink(AuditSink):
    """Writes each line to stdout. systemd gives stdout of the unit to journald."""

    def write(self, line: str) -> None:
        sys.stdout.write(line + "\n")
        sys.stdout.flush()


def _text(record: dict[str, object], key: str) -> str:
    value = record.get(key)
    return value if isinstance(value, str) else ""


class AuditLine(AuditSink):
    """Writes "AUDIT <JSON object>" with exactly the keys time, vault, function, entry_id, caller and result.

    `caller` is the container ID of the caller, or "" for a caller that is not identified. The line has no
    system name and no secret name: the server line gives only the vault name and the entry ID in its details.
    """

    def __init__(self, sink: AuditSink) -> None:
        self._sink = sink

    def write(self, line: str) -> None:
        try:
            parsed: object = json.loads(line.removeprefix(PREFIX))
        except json.JSONDecodeError:
            parsed = {}
        record: dict[str, object] = parsed if isinstance(parsed, dict) else {}
        details = record.get("details")
        caller = record.get("caller")
        fields = {
            "time": _text(record, "time"),
            "vault": _text(details, "vault") if isinstance(details, dict) else "",
            "function": _text(record, "op"),
            "entry_id": _text(details, "entry_id") if isinstance(details, dict) else "",
            "caller": _text(caller, "container_id") if isinstance(caller, dict) else "",
            "result": _text(record, "result"),
        }
        self._sink.write(PREFIX + json.dumps(fields, separators=(",", ":"), ensure_ascii=True))
