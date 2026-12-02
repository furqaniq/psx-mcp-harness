"""``psx-eval`` command-line entry point."""

import argparse
import asyncio
import os
import sys
from collections.abc import Sequence

from psx_mcp.evals.budget import RequestBudget, RequestBudgetError, RequestPacer
from psx_mcp.evals.caller import EvalConfigError, GeminiCaller, MissingApiKeyError
from psx_mcp.evals.prompts import EvalPromptsError, load_prompts
from psx_mcp.evals.results import (
    RESULTS_ENV,
    EvalHistoryError,
    record_eval_run,
    resolve_eval_results_path,
)
from psx_mcp.evals.runner import run_eval


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI parser; ``--help`` must not require an API key."""
    parser = argparse.ArgumentParser(
        prog="psx-eval",
        description=(
            "Run the ten-prompt Gemini tool-use eval against the PSX MCP server's "
            "real schemas and write results/eval/history.json."
        ),
    )
    parser.add_argument(
        "--results",
        metavar="PATH",
        default=None,
        help=f"Write the eval run to PATH (default: {RESULTS_ENV} or results/eval/history.json).",
    )
    parser.add_argument(
        "--prompts",
        metavar="PATH",
        default=None,
        help="Read the prompt catalogue from PATH (default: evals/prompts.yaml).",
    )
    parser.add_argument(
        "--model",
        metavar="NAME",
        default=None,
        help="Override the Gemini model (default: PSX_GEMINI_MODEL or gemini-3.5-flash-lite).",
    )
    parser.add_argument(
        "--min-pass-rate",
        metavar="RATE",
        type=_pass_rate,
        default=1.0,
        help=(
            "Minimum aggregate pass rate from 0.0 to 1.0 (default: 1.0, so any "
            "failed prompt fails the command). CI uses a documented baseline."
        ),
    )
    return parser


def _pass_rate(value: str) -> float:
    try:
        rate = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"must be a number, got {value!r}") from exc
    if not 0.0 <= rate <= 1.0:
        raise argparse.ArgumentTypeError(f"must be between 0.0 and 1.0, got {rate}")
    return rate


def meets_minimum(pass_rate: float | None, minimum: float) -> bool:
    """Return whether an aggregate rate clears the configured minimum."""
    if pass_rate is None:
        return minimum <= 0.0
    return pass_rate + 1e-9 >= minimum


def main(argv: Sequence[str] | None = None) -> int:
    """Run the eval; return 0 only when every prompt passed."""
    args = build_parser().parse_args(argv)

    try:
        prompts = load_prompts(args.prompts)
        caller = GeminiCaller(model=args.model)
        budget = RequestBudget.from_env()
        pacer = RequestPacer.from_env()
        record = asyncio.run(run_eval(prompts, caller=caller, budget=budget, pacer=pacer))
        results_path = resolve_eval_results_path(args.results, os.environ.get(RESULTS_ENV))
        record_eval_run(results_path, record)
    except MissingApiKeyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except (EvalPromptsError, RequestBudgetError, EvalHistoryError, EvalConfigError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    summary = record.summary
    rate = "n/a" if summary.pass_rate is None else f"{summary.pass_rate:.1%}"
    print(
        f"Tool-use eval: {summary.passed}/{summary.total} passed ({rate}), "
        f"{summary.failed} failed. Results: {results_path}"
    )

    if summary.failed:
        for prompt in record.prompts:
            if prompt.status == "failed":
                kinds = ", ".join(prompt.failure_kinds) or "unknown"
                print(f"  - {prompt.id}: {kinds}", file=sys.stderr)
    if not meets_minimum(summary.pass_rate, args.min_pass_rate):
        print(
            f"error: pass rate does not meet the minimum of {args.min_pass_rate:.0%}",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
