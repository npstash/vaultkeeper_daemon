"""Start of the credential daemon: main.py serve | admin [args]."""
from __future__ import annotations

import sys


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("serve", "admin"):
        print("usage: main.py serve | admin [args]", file=sys.stderr)
        return 2
    if argv[0] == "serve":
        from vaultkeeper_daemon.daemon import main as run
    else:
        from vaultkeeper_daemon.admin import main as run
    return run(argv[1:])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
