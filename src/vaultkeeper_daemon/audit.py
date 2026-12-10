"""Audit line of the daemon: the fields date-time, vault, function, entry ID, caller ID, result and reason.

The server of peercred-rpc writes its own audit format. AuditLine is a decorator of an AuditSink: it reads
each line of the server and writes the line of the daemon to the next sink.
"""
from __future__ import annotations

import json
import sys

from peercred_rpc import AuditSink

PREFIX = "AUDIT "
AUDIT_REASON_LENGTH_MAX = 300
# Reasons of the server with a tail of client or file content: the tail can hold any text, also a system name.
CLIENT_LISTS = ("unknown params", "unknown members")
FILE_CONTENT = " is not valid"


def safe_reason(reason: str) -> str:
    """The reason without a part that the client or a grants file gives.

    The reasons of the daemon hold no system name. The server adds the names of unknown parameters and members,
    and the error text of a grants file that is not valid. These parts can hold any text: remove them.
    """
    for prefix in CLIENT_LISTS:
        if reason.startswith(prefix):
            return prefix
    if FILE_CONTENT in reason:
        reason = reason[:reason.index(FILE_CONTENT) + len(FILE_CONTENT)]
    return reason[:AUDIT_REASON_LENGTH_MAX]


class StdoutSink(AuditSink):
    """Writes each line to stdout. systemd gives stdout of the unit to journald."""

    def write(self, line: str) -> None:
        sys.stdout.write(line + "\n")
        sys.stdout.flush()


def _text(record: dict[str, object], key: str) -> str:
    value = record.get(key)
    return value if isinstance(value, str) else ""


class AuditLine(AuditSink):
    """Writes "AUDIT <JSON object>" with exactly the keys time, vault, function, entry_id, caller, result, reason.

    `function` is a method of `functions`, or "?" for another method name of the client. `caller` is the
    container ID of the caller, or "" for a caller that is not identified. `reason` is empty for
    an allowed request. The line has no system name and no secret name: the server line gives only the vault
    name, the entry ID and the reason in its details, and safe_reason() removes the free text of a reason.
    """

    def __init__(self, sink: AuditSink, functions: frozenset[str]) -> None:
        self._sink = sink
        self._functions = functions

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
            # The client gives the method name: write only a method of the daemon, else "?".
            "function": _text(record, "op") if _text(record, "op") in self._functions else "?",
            "entry_id": _text(details, "entry_id") if isinstance(details, dict) else "",
            "caller": _text(caller, "container_id") if isinstance(caller, dict) else "",
            "result": _text(record, "result"),
            "reason": "",
        }
        if fields["result"] != "allowed" and isinstance(details, dict):
            fields["reason"] = safe_reason(_text(details, "reason"))
        self._sink.write(PREFIX + json.dumps(fields, separators=(",", ":"), ensure_ascii=True))
