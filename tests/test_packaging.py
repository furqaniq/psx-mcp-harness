"""Packaging contract: metadata version, entrypoints, dependencies, and data files."""

import json
import re
import tomllib
from importlib.metadata import PackageNotFoundError, metadata, requires, version
from importlib.resources import files
from pathlib import Path

import pytest
from fastmcp import Client

from psx_mcp import DISTRIBUTION_NAME, __version__
from psx_mcp.server import create_server

REPO_ROOT = Path(__file__).resolve().parents[1]
PROJECT = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
DIST_NAME = PROJECT["project"]["name"]

RUNTIME_DEPENDENCIES = {"beautifulsoup4", "fastmcp", "httpx", "pdfplumber", "pydantic"}
DEV_ONLY_DEPENDENCIES = {
    "google-genai",
    "mypy",
    "pytest",
    "pytest-asyncio",
    "pyyaml",
    "respx",
    "ruff",
}
PACKAGED_DATA = ("filings.json", "kse100.json", "prompts.yaml", "sectors.json")


def _requirement_name(requirement: str) -> str:
    head = requirement.split(";", 1)[0].strip()
    for separator in ("[", "<", ">", "=", "!", "~", " ", "("):
        head = head.split(separator, 1)[0]
    return head.strip().lower().replace("_", "-")


def _is_extra_requirement(requirement: str) -> bool:
    marker = requirement.partition(";")[2]
    return bool(re.search(r"\bextra\s*==", marker))


def test_installed_metadata_is_available() -> None:
    try:
        installed = metadata(DIST_NAME)
    except PackageNotFoundError as exc:  # pragma: no cover - environment failure
        pytest.fail(f"The project distribution {DIST_NAME!r} is not installed: {exc}")

    assert DISTRIBUTION_NAME == DIST_NAME
    assert installed["Name"] == DIST_NAME


async def test_server_reports_package_metadata_version() -> None:
    async with Client(create_server()) as client:
        await client.list_tools()
        server_info = client.server_info

    assert server_info is not None
    assert server_info.name == "psx-mcp"
    assert server_info.version == __version__
    assert __version__ == version(DIST_NAME)


def test_pyproject_declares_all_console_scripts() -> None:
    scripts = PROJECT["project"]["scripts"]

    assert scripts["psx-mcp"] == "psx_mcp.server:main"
    assert scripts["psx-mcp-harness"] == "psx_mcp.server:main"
    assert scripts["psx-eval"] == "psx_mcp.evals.cli:main"


def test_pyproject_production_dependencies_exclude_dev_and_eval_tools() -> None:
    dependencies = {_requirement_name(item) for item in PROJECT["project"]["dependencies"]}

    assert dependencies >= RUNTIME_DEPENDENCIES
    assert not (dependencies & DEV_ONLY_DEPENDENCIES)
    assert not any(name.startswith("types-") for name in dependencies)

    dev_group = {_requirement_name(item) for item in PROJECT["dependency-groups"]["dev"]}
    assert dev_group >= DEV_ONLY_DEPENDENCIES
    assert any(name.startswith("types-") for name in dev_group)


def test_pyproject_declares_eval_extra_with_its_own_dependencies() -> None:
    eval_extra = {
        _requirement_name(item) for item in PROJECT["project"]["optional-dependencies"]["eval"]
    }

    assert eval_extra == {"google-genai", "pyyaml"}


def test_installed_base_requirements_exclude_test_only_packages() -> None:
    requirements = requires(DIST_NAME)
    assert requirements is not None

    base = [_requirement_name(item) for item in requirements if not _is_extra_requirement(item)]

    assert set(base) >= RUNTIME_DEPENDENCIES
    assert not (set(base) & DEV_ONLY_DEPENDENCIES)
    assert not any(name.startswith("types-") for name in base)


def test_installed_eval_extra_requires_its_tools() -> None:
    requirements = requires(DIST_NAME)
    assert requirements is not None

    extra = {
        _requirement_name(item)
        for item in requirements
        if _is_extra_requirement(item) and re.search(r"extra\s*==\s*['\"]eval['\"]", item)
    }

    assert extra == {"google-genai", "pyyaml"}


def test_packaged_prompt_catalogue_is_byte_identical_to_the_repo_copy() -> None:
    packaged = files("psx_mcp").joinpath("data", "prompts.yaml")
    repo_copy = REPO_ROOT / "evals" / "prompts.yaml"

    assert packaged.is_file()
    assert packaged.read_bytes() == repo_copy.read_bytes()


@pytest.mark.parametrize("name", PACKAGED_DATA)
def test_packaged_data_resources_exist_and_parse(name: str) -> None:
    resource = files("psx_mcp").joinpath("data", name)

    assert resource.is_file()
    if name.endswith(".json"):
        payload = json.loads(resource.read_text(encoding="utf-8"))
        assert payload
