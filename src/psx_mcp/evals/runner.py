"""Run the prompt catalogue against the model and build one eval result record."""

import time
from collections.abc import Sequence
from datetime import UTC, datetime

from fastmcp import FastMCP

from psx_mcp.evals.bridge import list_tool_schemas
from psx_mcp.evals.budget import RequestBudget, RequestPacer
from psx_mcp.evals.caller import GeminiCaller, ModelCallError, ToolCaller
from psx_mcp.evals.prompts import EvalPrompt, validate_prompts_against_tools
from psx_mcp.evals.results import (
    EVAL_HARNESS,
    EVAL_SCHEMA_VERSION,
    EvalPromptResult,
    EvalRunRecord,
    summarize_prompt_results,
)
from psx_mcp.evals.scoring import model_error_score, score_calls
from psx_mcp.harness.results import capture_environment, make_run_id


async def run_eval(
    prompts: Sequence[EvalPrompt],
    *,
    caller: ToolCaller | None = None,
    budget: RequestBudget | None = None,
    pacer: RequestPacer | None = None,
    server: FastMCP | None = None,
) -> EvalRunRecord:
    """List the real tool schemas, score every prompt, and return a run record.

    ``caller``, ``budget``, and ``pacer`` are injectable so the offline tests can
    run the whole pipeline with a deterministic fake, prove the guard fires
    before any request, and avoid real sleeps. The CLI passes an env-configured
    pacer; direct test calls default to no delay.
    """
    if not prompts:
        raise ValueError("the eval needs at least one prompt")

    active_caller = caller if caller is not None else GeminiCaller()
    active_budget = budget if budget is not None else RequestBudget.from_env()
    active_pacer = pacer if pacer is not None else RequestPacer(min_interval_seconds=0)
    active_budget.start(len(prompts))

    started_at = datetime.now(UTC)
    started = time.perf_counter()
    tools = await list_tool_schemas(server)
    validate_prompts_against_tools(prompts, tools)

    results: list[EvalPromptResult] = []
    for prompt in prompts:
        prompt_started = time.perf_counter()
        active_pacer.wait()
        active_budget.consume()
        try:
            calls = active_caller(prompt, tools)
        except ModelCallError as exc:
            score = model_error_score(str(exc))
        else:
            score = score_calls(prompt, calls)

        duration_ms = int(round((time.perf_counter() - prompt_started) * 1000))
        results.append(
            EvalPromptResult(
                id=prompt.id,
                tool=prompt.expected_tool,
                prompt=prompt.prompt,
                expected_tool=prompt.expected_tool,
                actual_tool=score.call.name if score.call is not None else None,
                expected_args=dict(prompt.expected_args),
                actual_args=dict(score.call.args) if score.call is not None else None,
                status=score.status,
                failure_kinds=list(score.failure_kinds),
                messages=list(score.messages),
                duration_ms=duration_ms,
            )
        )

    finished_at = datetime.now(UTC)
    return EvalRunRecord(
        schema_version=EVAL_SCHEMA_VERSION,
        harness=EVAL_HARNESS,
        run_id=make_run_id(finished_at),
        started_at=started_at,
        finished_at=finished_at,
        duration_ms=int(round((time.perf_counter() - started) * 1000)),
        model=active_caller.model,
        request_budget=active_budget.limit,
        environment=capture_environment(),
        summary=summarize_prompt_results(results),
        prompts=results,
    )
