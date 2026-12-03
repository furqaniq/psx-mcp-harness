#!/usr/bin/env python3
"""Run the offline, CI-safe v1.0 release checks.

Usage:
    uv run python scripts/release_check.py
    uv run python scripts/release_check.py --skip-e2e

Every step runs with ``check=True``: a failure stops the script with that
command's exit status. The script never runs the live suite, the Gemini eval, a
Docker build, a hosted deploy, PyPI, or a tag. Those release-run items are
printed at the end as manual steps.

This is a convenience wrapper around the commands documented in
``docs/release.md``; it is not a substitute for a real live/eval/deploy run.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"


def run(command: Sequence[str], *, cwd: Path = ROOT) -> None:
    print(f"\n$ {' '.join(command)}", flush=True)
    subprocess.run(command, cwd=cwd, check=True)


def clean_venv_stdio_smoke() -> None:
    """Install the built wheel into a fresh venv and smoke it over stdio."""
    wheels = sorted(DIST.glob("*.whl"))
    if len(wheels) != 1:
        raise SystemExit(f"expected exactly one wheel in {DIST}, found {len(wheels)}")

    temp_dir = Path(tempfile.mkdtemp(prefix="psx-release-venv-"))
    try:
        venv = temp_dir / "venv"
        run(["uv", "venv", str(venv)])
        run(["uv", "pip", "install", "--python", str(venv / "bin" / "python"), str(wheels[0])])
        run(["uv", "run", "python", "scripts/smoke_stdio.py", str(venv / "bin" / "psx-mcp")])
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def print_manual_steps() -> None:
    print(
        """
Manual release-run items (NOT executed by this script):
  Live suite (network; full KSE-100):
    uv run pytest -m live
  Tool-use eval (needs GEMINI_API_KEY and the AI Studio quota check):
    uv run psx-eval --results results/eval/history.json
  Docker image + Streamable HTTP smoke:
    docker build -t psx-mcp:local .
    uv run python scripts/verify_image.py psx-mcp:local
    docker run -d --name psx-mcp -p 127.0.0.1:8765:8765 -e PORT=8765 psx-mcp:local
    uv run python scripts/smoke_http.py http://127.0.0.1:8765
    docker rm -f psx-mcp
  Hosted deployment (needs maintainer credentials):
    apply render.yaml in the Render dashboard; deploy dashboard/ to Vercel
    uv run python scripts/smoke_http.py https://<service>.onrender.com
  PyPI (blocked: project returns 404 and no trusted publisher exists):
    create the PyPI project + trusted publisher/environment first
    then push an approved v1.0.0 tag (do not tag before the blocker clears)

External gates are recorded in docs/release.md. This script cannot clear them.
""",
        flush=True,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--skip-e2e",
        action="store_true",
        help="Skip the Playwright E2E step (it is offline but slow; the skip is explicit)",
    )
    args = parser.parse_args(argv)

    run(["uv", "lock", "--check"])
    run(["uv", "sync", "--frozen"])
    run(["uv", "run", "pytest"])
    run(["uv", "run", "pytest", "-m", "reliability"])

    if DIST.exists():
        shutil.rmtree(DIST)
    run(["uv", "build"])
    run(["uv", "run", "python", "scripts/verify_dist.py", "dist"])
    clean_venv_stdio_smoke()

    run(["npm", "--prefix", "dashboard", "test"])
    run(["npm", "--prefix", "dashboard", "run", "typecheck"])
    run(["npm", "--prefix", "dashboard", "run", "build"])
    run(["npm", "--prefix", "dashboard", "run", "check:no-secrets"])
    run(["node", "scripts/smoke-dashboard.mjs"], cwd=ROOT / "dashboard")
    if not args.skip_e2e:
        run(["npm", "--prefix", "dashboard", "run", "test:e2e"])

    run(["git", "diff", "--check"])
    print_manual_steps()
    print("OK: offline release checks passed", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
