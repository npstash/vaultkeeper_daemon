#!/usr/bin/env bash
# Launcher. Makes or updates the runtime in .venv/.
#   run.sh test [pytest args]   install the test dependencies and run the tests
#   run.sh [args]               run the item: src/main.py serve | admin ...
# The libraries maya-auth and peercred-rpc come from the folders ../maya-auth and ../peercred-rpc. run.sh copies
# each one into .local_assets/libraries/ and installs the copy: the build writes nothing into the other folder.
set -euo pipefail
export PIP_DISABLE_PIP_VERSION_CHECK=1
dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if ! cmp -s "$dir/requirements.txt" "$dir/.venv/requirements.txt" 2>/dev/null; then
    [[ -x "$dir/.venv/bin/python" ]] || python3 -m venv "$dir/.venv"
    "$dir/.venv/bin/python" -m pip install --quiet -r "$dir/requirements.txt"
    cp "$dir/requirements.txt" "$dir/.venv/requirements.txt"
fi
# The bytecode caches of each Python of the runtime go into .local_assets/.
"$dir/.venv/bin/python" -c 'import pathlib, sys, sysconfig; pathlib.Path(sysconfig.get_paths()["purelib"], "local-assets-pycache.pth").write_text(f"import sys; sys.pycache_prefix = {sys.argv[1]!r}\n")' "$dir/.local_assets/pycache"

for library in peercred-rpc maya-auth; do
    source="$dir/../$library"
    [[ -f "$source/pyproject.toml" ]] || continue
    files=(pyproject.toml src)
    for extra in README.md LICENSE; do [[ -e "$source/$extra" ]] && files+=("$extra"); done
    stamp="$(cd "$source" && find "${files[@]}" -type f -not -path '*/__pycache__/*' -not -name '*.pyc' -print0 \
        | sort -z | xargs -0 sha256sum | sha256sum | cut -d' ' -f1)"
    if [[ "$stamp" != "$(cat "$dir/.venv/$library.stamp" 2>/dev/null)" ]]; then
        copy="$dir/.local_assets/libraries/$library"
        rm -rf "$copy"
        mkdir -p "$copy"
        (cd "$source" && tar -c --exclude='__pycache__' --exclude='*.egg-info' "${files[@]}") | tar -C "$copy" -x
        "$dir/.venv/bin/python" -m pip install --quiet "$copy"
        echo "$stamp" > "$dir/.venv/$library.stamp"
    fi
done
if ! "$dir/.venv/bin/python" -c 'import maya_auth, peercred_rpc' 2>/dev/null; then
    echo "error: maya-auth or peercred-rpc is missing. Put the repositories at ../maya-auth and ../peercred-rpc," \
         "e.g. with setup.sh of the workspace, then run run.sh again." >&2
    exit 1
fi

if [[ "${1:-}" == "test" ]]; then
    shift
    "$dir/.venv/bin/python" -m pip install --quiet -r "$dir/requirements-dev.txt"
    exec "$dir/.venv/bin/python" -m pytest "$dir/tests" "$@"
fi
exec "$dir/.venv/bin/python" "$dir/src/main.py" "$@"
