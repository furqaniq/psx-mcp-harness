"""Gemini tool-calling wrapper with forced function selection.

``google-genai`` is imported lazily so importing this module (and the offline
test suite) never needs an API key. Each call sends the server's real tool
schemas, forces function calling, and disables automatic retries: one prompt is
one request, and the budget guard counts it.
"""

import os
from collections.abc import Sequence
from typing import Any, Protocol

from psx_mcp.evals.bridge import ToolSchema
from psx_mcp.evals.prompts import EvalPrompt
from psx_mcp.evals.scoring import ToolCall

DEFAULT_MODEL = "gemini-3.5-flash-lite"
MODEL_ENV = "PSX_GEMINI_MODEL"
API_KEY_ENV = "GEMINI_API_KEY"
TIMEOUT_ENV = "PSX_GEMINI_TIMEOUT_MS"
DEFAULT_TIMEOUT_MS = 45_000
# Gemini 3.x models are served on v1beta; the SDK's v1 default returned 504 for
# this model. Gemini 3.1 accepts a disabled thinking budget, while 3.5 rejects
# that value, so the workaround is applied only to 3.1.
API_VERSION = "v1beta"
THINKING_BUDGET_MODEL_PREFIX = "gemini-3.1-"
MAX_ERROR_LENGTH = 2_000


class EvalConfigError(RuntimeError):
    """The eval's model configuration is invalid."""


class MissingApiKeyError(RuntimeError):
    """``GEMINI_API_KEY`` is absent, so the eval cannot make a model call."""


class ModelCallError(RuntimeError):
    """The Gemini SDK raised while making one model call."""


class ToolCaller(Protocol):
    """Callable seam so tests can replace the live model with a fake."""

    model: str

    def __call__(self, prompt: EvalPrompt, tools: Sequence[ToolSchema]) -> list[ToolCall]: ...


class GeminiCaller:
    """Make one forced-tool-call Gemini request per prompt."""

    def __init__(self, *, api_key: str | None = None, model: str | None = None) -> None:
        resolved_key = api_key if api_key is not None else os.environ.get(API_KEY_ENV)
        if resolved_key is None or not resolved_key.strip():
            raise MissingApiKeyError(
                f"{API_KEY_ENV} is not set. Configure it in the environment (or as a CI "
                "secret) before running the tool-use eval."
            )
        self._api_key = resolved_key.strip()
        self.model = (model or os.environ.get(MODEL_ENV) or DEFAULT_MODEL).strip() or DEFAULT_MODEL
        raw_timeout = os.environ.get(TIMEOUT_ENV)
        try:
            timeout_ms = (
                int(raw_timeout) if raw_timeout and raw_timeout.strip() else DEFAULT_TIMEOUT_MS
            )
        except ValueError as exc:
            raise EvalConfigError(
                f"{TIMEOUT_ENV} must be an integer number of milliseconds, got {raw_timeout!r}"
            ) from exc
        if timeout_ms < 1:
            raise EvalConfigError(f"{TIMEOUT_ENV} must be >= 1, got {timeout_ms}")
        self.timeout_ms = timeout_ms
        self._client: Any = None

    def __call__(self, prompt: EvalPrompt, tools: Sequence[ToolSchema]) -> list[ToolCall]:
        from google import genai
        from google.genai import types

        if self._client is None:
            self._client = genai.Client(
                api_key=self._api_key,
                http_options=types.HttpOptions(
                    api_version=API_VERSION,
                    timeout=self.timeout_ms,
                    retry_options=types.HttpRetryOptions(attempts=1),
                ),
            )

        declarations = [
            types.FunctionDeclaration(
                name=tool.name,
                description=tool.description,
                parameters_json_schema=tool.input_schema,
            )
            for tool in tools
        ]
        config = types.GenerateContentConfig(
            temperature=0,
            thinking_config=(
                types.ThinkingConfig(thinking_budget=0)
                if self.model.startswith(THINKING_BUDGET_MODEL_PREFIX)
                else None
            ),
            tools=[types.Tool(function_declarations=declarations)],
            tool_config=types.ToolConfig(
                function_calling_config=types.FunctionCallingConfig(
                    mode=types.FunctionCallingConfigMode.ANY
                )
            ),
        )

        try:
            response = self._client.models.generate_content(
                model=self.model,
                contents=prompt.prompt,
                config=config,
            )
        except Exception as exc:  # noqa: BLE001 - surfaced as a typed model_error
            detail = f"{exc.__class__.__name__}: {exc}"[:MAX_ERROR_LENGTH]
            detail = detail.replace(self._api_key, "[redacted]")
            raise ModelCallError(f"Gemini call failed for prompt {prompt.id!r}: {detail}") from exc

        return _extract_calls(response)


def _extract_calls(response: Any) -> list[ToolCall]:
    calls: list[ToolCall] = []
    for candidate in getattr(response, "candidates", None) or []:
        content = getattr(candidate, "content", None)
        if content is None:
            continue
        for part in getattr(content, "parts", None) or []:
            function_call = getattr(part, "function_call", None)
            if function_call is None or not function_call.name:
                continue
            calls.append(
                ToolCall(
                    name=str(function_call.name),
                    args=dict(function_call.args or {}),
                )
            )
    return calls
