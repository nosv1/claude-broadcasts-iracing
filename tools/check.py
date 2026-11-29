"""Check: every gate the coding standard asks for, in one command. CI runs this same file.

    uv run python tools/check.py

Ruff and mypy (strict) over the Python, pytest, then ESLint (--max-warnings 0) and tsc (strict) over the overlay
page and the Stream Deck plugin. There are no baselines: this repo started under the standard, so any finding fails.
"""

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TIMEOUT_S = 600

STEPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("ruff", ("ruff", "check", "src", "tests", "tools")),
    ("mypy", ("mypy",)),
    ("mypy as linux (CI)", ("mypy", "--platform", "linux")),
    ("pytest", ("pytest", "-q")),
    ("eslint", ("npx", "--no-install", "eslint", "--max-warnings", "0", ".")),
    ("tsc", ("npx", "--no-install", "tsc", "-p", "tsconfig.json")),
    ("tsc plugin", ("npx", "--no-install", "tsc", "-p", "streamdeck/tsconfig.json")),
)


def run_step(name: str, command: tuple[str, ...]) -> bool:
    """Run one gate from the repo root; True when it passes."""
    program = shutil.which(command[0])
    if program is None:
        print(f"FAIL {name}: {command[0]} is not installed (uv sync; npm ci)")
        return False
    result = subprocess.run((program, *command[1:]), cwd=ROOT, timeout=TIMEOUT_S, check=False)  # noqa: S603 (our own fixed commands)
    print(f"{'ok  ' if result.returncode == 0 else 'FAIL'} {name}")
    return result.returncode == 0


def main() -> int:
    """Run every gate (all of them, so one run shows every failure); 0 when all pass."""
    if not (ROOT / "pyproject.toml").is_file():
        raise SystemExit(f"not the repo root: {ROOT}")
    results = [run_step(name, command) for name, command in STEPS]
    print("Check passed." if all(results) else "Check FAILED.")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
