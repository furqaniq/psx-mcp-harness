"""Validate the committed eval prompt catalogue against the real server schemas."""

from importlib.resources import files
from pathlib import Path

import pytest

import psx_mcp.evals.prompts as prompts_module
from psx_mcp.evals.bridge import list_tool_schemas
from psx_mcp.evals.prompts import (
    EXPECTED_TOOLS,
    EvalPromptsError,
    default_prompts_path,
    load_prompts,
)


def test_catalogue_has_exactly_ten_prompts_with_unique_ids() -> None:
    prompts = load_prompts()

    assert len(prompts) == 10
    assert len({prompt.id for prompt in prompts}) == 10


def test_catalogue_covers_every_tool() -> None:
    prompts = load_prompts()

    assert {prompt.expected_tool for prompt in prompts} == set(EXPECTED_TOOLS)


async def test_expected_tools_and_args_exist_in_the_real_server_schema() -> None:
    prompts = load_prompts()
    tools = {tool.name: tool for tool in await list_tool_schemas()}

    for prompt in prompts:
        assert prompt.expected_tool in tools, prompt.id
        properties = tools[prompt.expected_tool].input_schema.get("properties", {})
        for argument in prompt.expected_args:
            assert argument in properties, f"{prompt.id}: {argument} not in tool schema"
        required = tools[prompt.expected_tool].input_schema.get("required", [])
        for argument in required:
            assert argument in prompt.expected_args, f"{prompt.id}: missing required {argument}"


def test_catalogue_includes_name_and_partial_ticker_searches() -> None:
    prompts = load_prompts()
    searches = [prompt for prompt in prompts if prompt.expected_tool == "search_symbol"]

    assert any(" " in str(prompt.expected_args.get("query", "")) for prompt in searches)
    assert any(len(str(prompt.expected_args.get("query", ""))) <= 3 for prompt in searches)


def test_catalogue_includes_canonical_and_variant_sectors() -> None:
    prompts = load_prompts()
    sectors = [
        str(prompt.expected_args["sector"])
        for prompt in prompts
        if prompt.expected_tool == "get_sector_performance"
    ]

    assert any(value == value.upper() for value in sectors)
    assert any("&" in value for value in sectors)


def _write_catalogue(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_default_prompts_path_honours_the_environment_override(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    override = _write_catalogue(tmp_path / "custom.yaml", "[]")
    monkeypatch.setenv(prompts_module.PROMPTS_ENV, str(override))

    assert default_prompts_path() == override


def test_default_prompts_path_falls_back_to_the_packaged_copy(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv(prompts_module.PROMPTS_ENV, raising=False)
    monkeypatch.setattr(prompts_module, "DEFAULT_PROMPTS_PATH", tmp_path / "missing.yaml")

    path = default_prompts_path()

    packaged = files("psx_mcp").joinpath("data", "prompts.yaml")
    assert path.is_file()
    assert path.read_bytes() == packaged.read_bytes()


def test_loader_rejects_duplicate_ids(tmp_path: Path) -> None:
    path = _write_catalogue(
        tmp_path / "prompts.yaml",
        """
- id: duplicate
  prompt: "First prompt"
  expected_tool: list_sectors
  expected_args: {}
  description: "First"
- id: duplicate
  prompt: "Second prompt"
  expected_tool: list_sectors
  expected_args: {}
  description: "Second"
""",
    )

    with pytest.raises(EvalPromptsError, match="duplicate"):
        load_prompts(path)


def test_loader_rejects_an_unknown_tool(tmp_path: Path) -> None:
    path = _write_catalogue(
        tmp_path / "prompts.yaml",
        """
- id: bad.tool
  prompt: "Do something unsupported"
  expected_tool: get_weather
  expected_args: {}
  description: "Unsupported tool"
""",
    )

    with pytest.raises(EvalPromptsError, match="get_weather"):
        load_prompts(path)


def test_loader_rejects_malformed_yaml(tmp_path: Path) -> None:
    path = _write_catalogue(tmp_path / "prompts.yaml", "- id: [unterminated")

    with pytest.raises(EvalPromptsError, match="prompts.yaml"):
        load_prompts(path)


def test_loader_rejects_an_empty_catalogue(tmp_path: Path) -> None:
    path = _write_catalogue(tmp_path / "prompts.yaml", "[]")

    with pytest.raises(EvalPromptsError, match="empty"):
        load_prompts(path)
