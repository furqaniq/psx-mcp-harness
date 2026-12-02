"""Offline tests for the Gemini wiring: forced calls, no retries, no key leakage."""

from types import SimpleNamespace
from typing import Any

import pytest
from google import genai
from google.genai import types

from psx_mcp.evals.caller import (
    API_VERSION,
    DEFAULT_MODEL,
    DEFAULT_TIMEOUT_MS,
    EvalConfigError,
    GeminiCaller,
    ModelCallError,
)
from psx_mcp.evals.prompts import EvalPrompt
from psx_mcp.evals.scoring import ToolCall

TOOL_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {"symbol": {"type": "string", "description": "PSX ticker"}},
    "required": ["symbol"],
}


def prompt() -> EvalPrompt:
    return EvalPrompt(
        id="quote.ogdc",
        prompt="What is OGDC trading at?",
        expected_tool="get_quote",
        expected_args={"symbol": "OGDC"},
        description="A test prompt",
    )


def tool() -> Any:
    from psx_mcp.evals.bridge import ToolSchema

    return ToolSchema(name="get_quote", description="Return a quote.", input_schema=TOOL_SCHEMA)


def fake_response() -> Any:
    return SimpleNamespace(
        candidates=[
            SimpleNamespace(
                content=SimpleNamespace(
                    parts=[
                        SimpleNamespace(
                            function_call=SimpleNamespace(name="get_quote", args={"symbol": "OGDC"})
                        ),
                        SimpleNamespace(function_call=None),
                    ]
                )
            )
        ]
    )


def test_gemini_caller_forces_tool_calling_and_disables_retries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    class FakeModels:
        def generate_content(self, **kwargs: Any) -> Any:
            captured.update(kwargs)
            return fake_response()

    class FakeClient:
        def __init__(self, **kwargs: Any) -> None:
            captured["client_kwargs"] = kwargs
            self.models = FakeModels()

    monkeypatch.setattr(genai, "Client", FakeClient)

    calls = GeminiCaller(api_key="test-key")(prompt(), [tool()])

    assert calls == [ToolCall(name="get_quote", args={"symbol": "OGDC"})]
    assert captured["contents"] == "What is OGDC trading at?"
    assert captured["model"] == DEFAULT_MODEL

    config = captured["config"]
    assert config.temperature == 0
    assert config.thinking_config is None
    calling = config.tool_config.function_calling_config
    assert calling.mode == types.FunctionCallingConfigMode.ANY
    declarations = config.tools[0].function_declarations
    assert [declaration.name for declaration in declarations] == ["get_quote"]
    assert declarations[0].parameters_json_schema == TOOL_SCHEMA

    http_options = captured["client_kwargs"]["http_options"]
    assert http_options.api_version == API_VERSION
    assert http_options.timeout == DEFAULT_TIMEOUT_MS
    assert http_options.retry_options.attempts == 1


def test_gemini_caller_reads_the_timeout_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PSX_GEMINI_TIMEOUT_MS", "12000")

    caller = GeminiCaller(api_key="test-key")

    assert caller.timeout_ms == 12000


def test_gemini_caller_rejects_an_invalid_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PSX_GEMINI_TIMEOUT_MS", "soon")

    with pytest.raises(EvalConfigError, match="PSX_GEMINI_TIMEOUT_MS"):
        GeminiCaller(api_key="test-key")


def test_gemini_caller_reads_the_model_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PSX_GEMINI_MODEL", "custom-model")

    caller = GeminiCaller(api_key="test-key")

    assert caller.model == "custom-model"


def test_gemini_31_keeps_the_disabled_thinking_workaround(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    class FakeModels:
        def generate_content(self, **kwargs: Any) -> Any:
            captured.update(kwargs)
            return fake_response()

    class FakeClient:
        def __init__(self, **kwargs: Any) -> None:
            self.models = FakeModels()

    monkeypatch.setattr(genai, "Client", FakeClient)

    GeminiCaller(api_key="test-key", model="gemini-3.1-flash-lite")(prompt(), [tool()])

    assert captured["config"].thinking_config.thinking_budget == 0


def test_model_errors_redact_the_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeModels:
        def generate_content(self, **kwargs: Any) -> Any:
            raise RuntimeError("request failed with key test-secret-key")

    class FakeClient:
        def __init__(self, **kwargs: Any) -> None:
            self.models = FakeModels()

    monkeypatch.setattr(genai, "Client", FakeClient)
    caller = GeminiCaller(api_key="test-secret-key")

    with pytest.raises(ModelCallError) as exc:
        caller(prompt(), [tool()])

    assert "test-secret-key" not in str(exc.value)
    assert "[redacted]" in str(exc.value)
