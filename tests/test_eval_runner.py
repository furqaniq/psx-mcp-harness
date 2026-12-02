"""End-to-end eval runner tests using a fake caller and the in-memory client."""

from collections.abc import Sequence
from pathlib import Path

import pytest

from psx_mcp.evals import cli
from psx_mcp.evals.bridge import ToolSchema
from psx_mcp.evals.budget import (
    RequestBudget,
    RequestBudgetConfigError,
    RequestBudgetExceededError,
    RequestPacer,
)
from psx_mcp.evals.caller import MissingApiKeyError, ModelCallError
from psx_mcp.evals.prompts import EXPECTED_TOOLS, EvalPrompt, load_prompts
from psx_mcp.evals.results import load_eval_history, record_eval_run
from psx_mcp.evals.runner import run_eval
from psx_mcp.evals.scoring import ToolCall


class FakeCaller:
    """Deterministic stand-in for the Gemini caller."""

    model = "fake-model"

    def __init__(
        self,
        calls_by_id: dict[str, list[ToolCall]] | None = None,
        error_ids: Sequence[str] = (),
    ) -> None:
        self.calls_by_id = calls_by_id or {}
        self.error_ids = set(error_ids)
        self.seen_ids: list[str] = []
        self.tools: list[ToolSchema] = []

    def __call__(self, prompt: EvalPrompt, tools: Sequence[ToolSchema]) -> list[ToolCall]:
        self.seen_ids.append(prompt.id)
        self.tools = list(tools)
        if prompt.id in self.error_ids:
            raise ModelCallError(f"simulated API failure for {prompt.id}")
        if prompt.id in self.calls_by_id:
            return self.calls_by_id[prompt.id]
        return [ToolCall(name=prompt.expected_tool, args=dict(prompt.expected_args))]


async def test_fake_caller_and_in_memory_client_pass_all_ten_prompts() -> None:
    prompts = load_prompts()
    caller = FakeCaller()

    record = await run_eval(prompts, caller=caller, budget=RequestBudget(limit=10))

    assert record.summary.total == 10
    assert record.summary.passed == 10
    assert record.summary.failed == 0
    assert record.summary.pass_rate == 1.0
    assert len(record.prompts) == 10
    assert [prompt.id for prompt in record.prompts] == [prompt.id for prompt in prompts]
    assert caller.seen_ids == [prompt.id for prompt in prompts]
    assert {tool.name for tool in caller.tools} == set(EXPECTED_TOOLS)
    assert record.model == "fake-model"


async def test_failure_categories_are_reported_separately() -> None:
    prompts = load_prompts()
    caller = FakeCaller(
        calls_by_id={
            "quote.ogdc": [ToolCall("get_company_financials", {"symbol": "OGDC"})],
            "search.company_name": [ToolCall("search_symbol", {})],
            "sector.fertilizer_canonical": [
                ToolCall("get_sector_performance", {"sector": "CEMENT"})
            ],
        }
    )

    record = await run_eval(prompts, caller=caller, budget=RequestBudget(limit=10))

    assert record.summary.failed == 3
    assert record.summary.failure_kinds["wrong_tool"] == 1
    assert record.summary.failure_kinds["missing_arg"] == 1
    assert record.summary.failure_kinds["mismatched_value"] == 1
    assert record.summary.failure_kinds["unexpected_arg"] == 0
    assert record.summary.failure_kinds["model_error"] == 0

    by_id = {prompt.id: prompt for prompt in record.prompts}
    assert by_id["quote.ogdc"].failure_kinds == ["wrong_tool"]
    assert by_id["search.company_name"].failure_kinds == ["missing_arg"]
    assert by_id["sector.fertilizer_canonical"].failure_kinds == ["mismatched_value"]
    assert by_id["search.partial_ticker"].status == "passed"


async def test_model_error_is_recorded_and_counted() -> None:
    prompts = load_prompts()
    caller = FakeCaller(error_ids={"quote.hbl"})

    record = await run_eval(prompts, caller=caller, budget=RequestBudget(limit=10))

    failed = next(prompt for prompt in record.prompts if prompt.id == "quote.hbl")
    assert failed.status == "failed"
    assert failed.failure_kinds == ["model_error"]
    assert failed.actual_tool is None
    assert "simulated API failure" in failed.messages[0]
    assert record.summary.failure_kinds["model_error"] == 1


async def test_budget_guard_rejects_an_oversized_prompt_set_before_any_call() -> None:
    prompts = load_prompts()
    extra = prompts[0].model_copy(update={"id": "quote.extra"})
    caller = FakeCaller()

    with pytest.raises(RequestBudgetExceededError, match="10"):
        await run_eval([*prompts, extra], caller=caller, budget=RequestBudget(limit=10))

    assert caller.seen_ids == []


def test_budget_reads_the_environment_and_rejects_invalid_values() -> None:
    budget = RequestBudget.from_env({"PSX_GEMINI_MAX_REQUESTS_PER_RUN": "3"})
    assert budget.limit == 3

    with pytest.raises(RequestBudgetConfigError, match="PSX_GEMINI_MAX_REQUESTS_PER_RUN"):
        RequestBudget.from_env({"PSX_GEMINI_MAX_REQUESTS_PER_RUN": "many"})
    with pytest.raises(RequestBudgetConfigError, match="PSX_GEMINI_MAX_REQUESTS_PER_RUN"):
        RequestBudget.from_env({"PSX_GEMINI_MAX_REQUESTS_PER_RUN": "0"})


def test_pacer_reads_the_environment_and_rejects_invalid_values() -> None:
    assert RequestPacer.from_env({}).min_interval_seconds == 12.0
    assert (
        RequestPacer.from_env({"PSX_GEMINI_MIN_INTERVAL_SECONDS": "0.5"}).min_interval_seconds
        == 0.5
    )

    with pytest.raises(RequestBudgetConfigError, match="PSX_GEMINI_MIN_INTERVAL_SECONDS"):
        RequestPacer.from_env({"PSX_GEMINI_MIN_INTERVAL_SECONDS": "soon"})
    with pytest.raises(RequestBudgetConfigError, match="PSX_GEMINI_MIN_INTERVAL_SECONDS"):
        RequestPacer(min_interval_seconds=-1)


async def test_runner_paces_every_prompt() -> None:
    class RecordingPacer:
        def __init__(self) -> None:
            self.waits = 0

        def wait(self) -> None:
            self.waits += 1

    pacer = RecordingPacer()
    prompts = load_prompts()

    await run_eval(
        prompts,
        caller=FakeCaller(),
        budget=RequestBudget(limit=10),
        pacer=pacer,
    )

    assert pacer.waits == len(prompts)


async def test_missing_api_key_raises_before_any_model_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    with pytest.raises(MissingApiKeyError, match="GEMINI_API_KEY"):
        await run_eval(load_prompts())


async def test_results_json_contains_per_prompt_detail_and_aggregate(
    tmp_path: Path,
) -> None:
    prompts = load_prompts()
    record = await run_eval(prompts, caller=FakeCaller(), budget=RequestBudget(limit=10))
    path = tmp_path / "results" / "eval" / "history.json"

    record_eval_run(path, record)
    history = load_eval_history(path)

    latest = history.runs[-1]
    assert latest.harness == "eval"
    assert latest.summary.total == 10
    assert latest.summary.pass_rate == 1.0
    detail = latest.prompts[0]
    assert detail.id == "quote.ogdc"
    assert detail.tool == "get_quote"
    assert detail.expected_tool == "get_quote"
    assert detail.actual_tool == "get_quote"
    assert detail.expected_args == {"symbol": "OGDC"}
    assert detail.actual_args == {"symbol": "OGDC"}
    assert detail.status == "passed"
    assert detail.duration_ms >= 0


def test_cli_help_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main(["--help"])

    assert exc.value.code == 0
    assert "psx-eval" in capsys.readouterr().out


def test_minimum_pass_rate_gate() -> None:
    assert cli.meets_minimum(1.0, 1.0)
    assert not cli.meets_minimum(0.9, 1.0)
    assert cli.meets_minimum(0.9, 0.9)
    assert not cli.meets_minimum(0.8, 0.9)
    assert not cli.meets_minimum(None, 0.9)
    assert cli.meets_minimum(None, 0.0)


def test_cli_rejects_an_out_of_range_minimum_pass_rate() -> None:
    parser = cli.build_parser()

    assert parser.parse_args(["--min-pass-rate", "0.9"]).min_pass_rate == 0.9
    with pytest.raises(SystemExit):
        parser.parse_args(["--min-pass-rate", "1.5"])


def test_cli_missing_key_exits_nonzero_without_writing_results(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    results = tmp_path / "history.json"

    code = cli.main(["--results", str(results)])

    assert code == 2
    captured = capsys.readouterr()
    assert "GEMINI_API_KEY" in captured.err
    assert not results.exists()
