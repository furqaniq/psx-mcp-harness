"""Coverage arithmetic shared by fixture and live reliability suites."""

from psx_mcp.harness.validators.schema import fail


def assert_coverage(passed: int, total: int, minimum: float = 1.0) -> float:
    """Return ``passed / total`` or fail when it is below ``minimum``."""
    if total <= 0:
        fail(f"coverage total must be > 0, got {total}")
    if passed < 0 or passed > total:
        fail(f"coverage passed must be between 0 and total ({total}), got {passed}")
    if not 0.0 <= minimum <= 1.0:
        fail(f"coverage minimum must be between 0 and 1, got {minimum}")

    rate = passed / total
    if rate < minimum:
        fail(f"coverage {rate:.2%} is below the minimum {minimum:.2%} ({passed}/{total} passed)")
    return rate
