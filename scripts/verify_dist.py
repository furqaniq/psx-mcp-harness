#!/usr/bin/env python3
"""Verify that a built wheel and sdist are complete and publishable.

Usage:
    uv run python scripts/verify_dist.py dist

The distribution name, version, and console scripts are read from
``pyproject.toml`` so a rename is one line, not a copy of the distribution name
spread through this script. The check is offline and does not install either
artifact.
"""

from __future__ import annotations

import argparse
import configparser
import re
import sys
import tarfile
import tomllib
import zipfile
from collections.abc import Sequence
from email.message import Message
from email.parser import Parser
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DEPENDENCIES = {"beautifulsoup4", "fastmcp", "httpx", "pdfplumber", "pydantic"}
EXCLUDED_BASE_DEPENDENCIES = {
    "google-genai",
    "mypy",
    "pytest",
    "pytest-asyncio",
    "pyyaml",
    "respx",
    "ruff",
}
DATA_FILES = ("filings.json", "kse100.json", "prompts.yaml", "sectors.json")
REQUIRED_SERVER_SCRIPTS = ("psx-mcp", "psx-mcp-harness")


def normalize_name(name: str) -> str:
    """Normalize a distribution name the way the packaging ecosystem does."""
    return re.sub(r"[-_.]+", "-", name).strip().lower()


def requirement_name(requirement: str) -> str:
    """Return the distribution name from a PEP 508 requirement string."""
    head = requirement.split(";", 1)[0].strip()
    for separator in ("[", "<", ">", "=", "!", "~", " ", "("):
        head = head.split(separator, 1)[0]
    return normalize_name(head)


def requirement_marker(requirement: str) -> str:
    return requirement.partition(";")[2]


def is_extra_requirement(requirement: str) -> bool:
    return bool(re.search(r"\bextra\s*==", requirement_marker(requirement)))


def has_extra(requirement: str, extra: str) -> bool:
    marker = requirement_marker(requirement)
    return bool(re.search(rf"\bextra\s*==\s*['\"]{re.escape(extra)}['\"]", marker))


def load_project() -> dict[str, Any]:
    """Read the authoritative project metadata from the repository."""
    pyproject = REPO_ROOT / "pyproject.toml"
    if not pyproject.is_file():
        raise SystemExit(f"pyproject.toml not found at {pyproject}")
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    project = data.get("project")
    if not isinstance(project, dict):
        raise SystemExit("pyproject.toml has no [project] table")
    return project


def package_name(project: dict[str, Any]) -> str:
    """Derive the import package from the server console-script target."""
    for target in project.get("scripts", {}).values():
        if ".server:" in target:
            return target.split(".", 1)[0]
    raise SystemExit("No console script targets a '<package>.server:main' entry point")


def find_artifacts(dist_dir: Path) -> tuple[Path, Path]:
    if not dist_dir.is_dir():
        raise SystemExit(f"Distribution directory not found: {dist_dir}")
    wheels = sorted(dist_dir.glob("*.whl"))
    sdists = sorted(dist_dir.glob("*.tar.gz"))
    if len(wheels) != 1:
        raise SystemExit(f"Expected exactly one wheel in {dist_dir}, found {len(wheels)}")
    if len(sdists) != 1:
        raise SystemExit(f"Expected exactly one sdist in {dist_dir}, found {len(sdists)}")
    return wheels[0], sdists[0]


def wheel_names(path: Path) -> set[str]:
    with zipfile.ZipFile(path) as archive:
        return set(archive.namelist())


def wheel_metadata(path: Path) -> Message:
    with zipfile.ZipFile(path) as archive:
        matches = [name for name in archive.namelist() if name.endswith(".dist-info/METADATA")]
        if len(matches) != 1:
            raise SystemExit(f"{path.name}: expected one METADATA file, found {len(matches)}")
        return Parser().parsestr(archive.read(matches[0]).decode("utf-8"))


def wheel_entry_points(path: Path) -> dict[str, dict[str, str]]:
    with zipfile.ZipFile(path) as archive:
        matches = [
            name for name in archive.namelist() if name.endswith(".dist-info/entry_points.txt")
        ]
        if len(matches) != 1:
            raise SystemExit(f"{path.name}: expected one entry_points.txt, found {len(matches)}")
        parser = configparser.ConfigParser(delimiters=("=",))
        parser.optionxform = str
        parser.read_string(archive.read(matches[0]).decode("utf-8"))
        return {section: dict(parser.items(section)) for section in parser.sections()}


def check_wheel(
    wheel: Path, project: dict[str, Any], package: str, problems: list[str]
) -> tuple[str, str, set[str]]:
    names = wheel_names(wheel)
    metadata = wheel_metadata(wheel)
    name = metadata.get("Name", "")
    version = metadata.get("Version", "")

    for required in (
        f"{package}/server.py",
        *(f"{package}/data/{data_file}" for data_file in DATA_FILES),
    ):
        if required not in names:
            problems.append(f"{wheel.name}: missing {required}")

    if normalize_name(name) != normalize_name(str(project["name"])):
        problems.append(
            f"{wheel.name}: METADATA Name {name!r} does not match "
            f"pyproject project.name {project['name']!r}"
        )
    if version != str(project["version"]):
        problems.append(
            f"{wheel.name}: METADATA Version {version!r} does not match "
            f"pyproject project.version {project['version']!r}"
        )

    expected_scripts = {key: value for key, value in project.get("scripts", {}).items()}
    console_scripts = wheel_entry_points(wheel).get("console_scripts", {})
    for script, target in expected_scripts.items():
        if console_scripts.get(script) != target:
            problems.append(
                f"{wheel.name}: console script {script!r} is "
                f"{console_scripts.get(script)!r}, expected {target!r}"
            )

    server_targets = {
        target for target in expected_scripts.values() if target.endswith(".server:main")
    }
    for script in REQUIRED_SERVER_SCRIPTS:
        if console_scripts.get(script) not in server_targets:
            problems.append(
                f"{wheel.name}: console script {script!r} does not launch the server "
                f"(found {console_scripts.get(script)!r})"
            )

    requirements = metadata.get_all("Requires-Dist") or []
    base = [item for item in requirements if not is_extra_requirement(item)]
    base_names = {requirement_name(item) for item in base}

    missing = RUNTIME_DEPENDENCIES - base_names
    if missing:
        problems.append(f"{wheel.name}: missing runtime dependencies: {sorted(missing)}")

    leaked = base_names & EXCLUDED_BASE_DEPENDENCIES
    if leaked:
        problems.append(
            f"{wheel.name}: dev/eval dependencies leaked into runtime: {sorted(leaked)}"
        )
    leaked_types = {item for item in base_names if item.startswith("types-")}
    if leaked_types:
        problems.append(f"{wheel.name}: typing stubs leaked into runtime: {sorted(leaked_types)}")

    extras = {normalize_name(item) for item in (metadata.get_all("Provides-Extra") or [])}
    if "eval" not in extras:
        problems.append(f"{wheel.name}: METADATA does not declare Provides-Extra: eval")
    eval_requirements = {requirement_name(item) for item in requirements if has_extra(item, "eval")}
    missing_eval = {"google-genai", "pyyaml"} - eval_requirements
    if missing_eval:
        problems.append(f"{wheel.name}: eval extra is missing: {sorted(missing_eval)}")

    return name, version, extras


def check_sdist(sdist: Path, package: str, problems: list[str]) -> int:
    with tarfile.open(sdist, "r:gz") as archive:
        names = archive.getnames()

    required = [
        "pyproject.toml",
        f"{package}/server.py",
        *(f"{package}/data/{data_file}" for data_file in DATA_FILES),
    ]
    for required_path in required:
        if not any(name == required_path or name.endswith(f"/{required_path}") for name in names):
            problems.append(f"{sdist.name}: missing {required_path}")

    return len(names)


def _print_problems(problems: Sequence[str]) -> None:
    print(f"FAILED: {len(problems)} packaging problem(s)", file=sys.stderr)
    for problem in problems:
        print(f"  - {problem}", file=sys.stderr)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist_dir", type=Path, help="Directory containing one wheel and one sdist")
    args = parser.parse_args(argv)

    project = load_project()
    package = package_name(project)
    wheel, sdist = find_artifacts(args.dist_dir)

    problems: list[str] = []
    name, version, extras = check_wheel(wheel, project, package, problems)
    entries = check_sdist(sdist, package, problems)

    if problems:
        _print_problems(problems)
        return 1

    print(f"OK: {wheel.name}")
    print(f"  metadata: {name} {version}")
    print(f"  extras: {', '.join(sorted(extras))}")
    print("  wheel files: server, data, entry points, runtime metadata")
    print(f"OK: {sdist.name}")
    print(f"  source entries: {entries} (pyproject.toml and {package}/ present)")
    print("OK: distribution verification passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
