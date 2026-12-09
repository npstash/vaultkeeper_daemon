"""Static analysis of the project: mypy in strict mode, and a lint for an explicit Any."""

import subprocess
import sys
import tokenize
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_mypy_strict() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "mypy", "--config-file", str(ROOT / "mypy.ini")],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_no_explicit_any() -> None:
    """No name token Any in the code of the project."""
    found: list[str] = []
    for path in [ROOT / "conftest.py", *(ROOT / "src").rglob("*.py"), *(ROOT / "tests").rglob("*.py")]:
        with path.open("rb") as file:
            for token in tokenize.tokenize(file.readline):
                if token.type == tokenize.NAME and token.string == "Any":
                    found.append(f"{path.relative_to(ROOT)}:{token.start[0]}")
    assert found == []
