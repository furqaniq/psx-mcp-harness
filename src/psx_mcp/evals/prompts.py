"""Load and validate the committed natural-language eval prompts.

The catalogue is ground truth: each prompt names exactly one expected tool and
the arguments that tool should receive. Loading is strict so a typo in the YAML
fails the eval instead of silently changing the measurement.
"""

import os
from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, get_args

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

if TYPE_CHECKING:
    from collections.abc import Sequence

    from psx_mcp.evals.bridge import ToolSchema

ExpectedTool = Literal[
    "get_quote",
    "search_symbol",
    "list_sectors",
    "get_sector_performance",
    "get_company_financials",
]
EXPECTED_TOOLS: tuple[ExpectedTool, ...] = get_args(ExpectedTool)
PROMPTS_ENV = "PSX_EVAL_PROMPTS"
DEFAULT_PROMPTS_PATH = Path(__file__).resolve().parents[3] / "evals" / "prompts.yaml"
PACKAGED_PROMPTS = ("data", "prompts.yaml")


class EvalPromptsError(ValueError):
    """The committed prompt catalogue is missing, malformed, or inconsistent."""


class EvalPrompt(BaseModel):
    """One ground-truth prompt and the tool call it should produce."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    prompt: str = Field(min_length=1)
    expected_tool: ExpectedTool
    expected_args: dict[str, Any] = Field(default_factory=dict)
    description: str = Field(min_length=1)
    allow_extra_args: list[str] = Field(default_factory=list)


def default_prompts_path() -> Path:
    """Resolve the catalogue, preferring the env override, repo copy, then package.

    The repo checkout keeps issue 011's ``evals/prompts.yaml`` working. An
    installed wheel ships the same catalogue under ``psx_mcp/data/prompts.yaml``
    so the ``psx-eval`` console script works outside a checkout.
    """
    override = os.environ.get(PROMPTS_ENV)
    if override and override.strip():
        return Path(override.strip())
    if DEFAULT_PROMPTS_PATH.is_file():
        return DEFAULT_PROMPTS_PATH
    packaged = files("psx_mcp").joinpath(*PACKAGED_PROMPTS)
    if packaged.is_file():
        return Path(str(packaged))
    return Path.cwd() / "evals" / "prompts.yaml"


def load_prompts(path: str | Path | None = None) -> list[EvalPrompt]:
    """Load and validate the prompt catalogue, rejecting duplicate ids and bad tools."""
    file_path = Path(path) if path is not None else default_prompts_path()
    if not file_path.is_file():
        raise EvalPromptsError(f"Eval prompt file not found: {file_path}")

    try:
        raw = yaml.safe_load(file_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise EvalPromptsError(f"Invalid eval prompt YAML at {file_path}: {exc}") from exc

    if not isinstance(raw, list) or not raw:
        raise EvalPromptsError(f"Eval prompt YAML at {file_path} must be a non-empty list")

    prompts: list[EvalPrompt] = []
    for index, entry in enumerate(raw):
        if not isinstance(entry, dict):
            raise EvalPromptsError(
                f"Eval prompt YAML at {file_path} entry {index} must be a mapping"
            )
        try:
            prompts.append(EvalPrompt.model_validate(entry))
        except ValidationError as exc:
            raise EvalPromptsError(
                f"Invalid eval prompt entry {index} in {file_path}: {exc}"
            ) from exc

    seen: set[str] = set()
    duplicates: set[str] = set()
    for prompt in prompts:
        if prompt.id in seen:
            duplicates.add(prompt.id)
        seen.add(prompt.id)
    if duplicates:
        raise EvalPromptsError(
            f"Eval prompt ids must be unique; duplicate ids: {', '.join(sorted(duplicates))}"
        )

    return prompts


def validate_prompts_against_tools(
    prompts: "Sequence[EvalPrompt]",
    tools: "Sequence[ToolSchema]",
) -> None:
    """Fail when ground truth names a tool or argument the live server does not expose."""
    tools_by_name = {tool.name: tool for tool in tools}
    for prompt in prompts:
        tool = tools_by_name.get(prompt.expected_tool)
        if tool is None:
            raise EvalPromptsError(
                f"Prompt {prompt.id!r} expects unknown tool {prompt.expected_tool!r}; "
                f"the server exposes {', '.join(sorted(tools_by_name))}"
            )

        properties = tool.input_schema.get("properties") or {}
        for argument in prompt.expected_args:
            if argument not in properties:
                raise EvalPromptsError(
                    f"Prompt {prompt.id!r} expects argument {argument!r}, which tool "
                    f"{tool.name!r} does not accept"
                )
        for argument in prompt.allow_extra_args:
            if argument not in properties:
                raise EvalPromptsError(
                    f"Prompt {prompt.id!r} allows extra argument {argument!r}, which tool "
                    f"{tool.name!r} does not accept"
                )

        required = tool.input_schema.get("required") or []
        missing = [argument for argument in required if argument not in prompt.expected_args]
        if missing:
            raise EvalPromptsError(
                f"Prompt {prompt.id!r} omits required argument(s) for {tool.name!r}: "
                f"{', '.join(missing)}"
            )
