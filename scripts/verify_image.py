#!/usr/bin/env python3
"""Verify that a built production image is clean and importable.

Usage:
    uv run python scripts/verify_image.py psx-mcp:local

The script runs a short Python program inside the image with Docker. It checks
that ``psx_mcp`` imports, that its version matches ``pyproject.toml``, and that
test-only and eval-only modules are absent. It exits non-zero with the offending
module names.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tomllib
from collections.abc import Sequence
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN_MODULES = ("pytest", "respx", "google", "playwright", "mypy", "ruff")
CHECK_CODE = """
import importlib
import sys

import psx_mcp

expected = sys.argv[1]
problems = []
if psx_mcp.__version__ != expected:
    problems.append(f"version {psx_mcp.__version__!r} != expected {expected!r}")
for name in ("pytest", "respx", "google", "playwright", "mypy", "ruff"):
    try:
        importlib.import_module(name)
    except ModuleNotFoundError:
        continue
    problems.append(f"unexpected module installed: {name}")
if problems:
    print("FAILED: " + "; ".join(problems))
    raise SystemExit(1)
print(f"OK: psx_mcp {psx_mcp.__version__}")
"""


def expected_version() -> str:
    pyproject = REPO_ROOT / "pyproject.toml"
    if not pyproject.is_file():
        raise SystemExit(f"pyproject.toml not found at {pyproject}")
    project = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]
    return str(project["version"])


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="Docker image reference, e.g. psx-mcp:local")
    args = parser.parse_args(argv)

    version = expected_version()
    command = ["docker", "run", "--rm", args.image, "python", "-c", CHECK_CODE, version]
    try:
        completed = subprocess.run(command, capture_output=True, text=True, check=False)
    except FileNotFoundError:
        print("FAILED: docker is not installed or not on PATH", file=sys.stderr)
        return 1

    if completed.returncode != 0:
        print(f"FAILED: image verification exited {completed.returncode}", file=sys.stderr)
        if completed.stdout:
            print(completed.stdout, file=sys.stderr, end="")
        if completed.stderr:
            print(completed.stderr, file=sys.stderr, end="")
        return 1

    print("OK: production image verification passed")
    print(f"  image: {args.image}")
    print(f"  expected version: {version}")
    print(f"  absent modules: {', '.join(FORBIDDEN_MODULES)}")
    print(f"  {completed.stdout.strip()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
