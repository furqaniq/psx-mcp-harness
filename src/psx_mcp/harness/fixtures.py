"""Repo-only fixture path resolution and loaders.

The reliability harness replays recorded source payloads; it never reaches the
network. Fixtures are resolved from this checkout, not from the installed
package, so an installed wheel can still import the harness but will raise a
clear error when no repository fixtures are available.

Resolution order:

1. ``PSX_MCP_FIXTURES_DIR`` when set (must be an existing directory).
2. The first ``fixtures/`` directory found by walking up from this file.

The loaders expose only the three committed artifacts the reliability suite
uses, so there is one place to change when a fixture is renamed.
"""

import os
from pathlib import Path

FIXTURES_ENV = "PSX_MCP_FIXTURES_DIR"
_COMPANY_PAGE = ("psx_portal", "company_OGDC.html")
_KSE100_PAGE = ("psx_portal", "kse100.html")
_FILING_PDF = ("psx_filings", "OGDC-2026Q1-quarterly-report.pdf")


def repo_root() -> Path | None:
    """Return the checkout root containing ``pyproject.toml``, if any."""
    for parent in Path(__file__).resolve().parents:
        if (parent / "pyproject.toml").is_file():
            return parent
    return None


def fixtures_dir() -> Path:
    """Return the configured or repository ``fixtures/`` directory."""
    override = os.environ.get(FIXTURES_ENV)
    if override:
        path = Path(override).expanduser().resolve()
        if not path.is_dir():
            raise FileNotFoundError(
                f"{FIXTURES_ENV} points at {path}, which is not an existing directory."
            )
        return path

    root = repo_root()
    if root is not None:
        candidate = root / "fixtures"
        if candidate.is_dir():
            return candidate

    raise FileNotFoundError(
        "Reliability fixtures were not found in the repository. Set "
        f"{FIXTURES_ENV} to a directory containing psx_portal/ and psx_filings/."
    )


def company_html() -> str:
    """Return the committed OGDC company-page HTML."""
    return _read_text(_COMPANY_PAGE)


def kse100_html() -> str:
    """Return the committed KSE-100 constituents HTML."""
    return _read_text(_KSE100_PAGE)


def filing_pdf_bytes() -> bytes:
    """Return the committed OGDC quarterly filing PDF bytes."""
    return _read_bytes(_FILING_PDF)


def _read_text(parts: tuple[str, ...]) -> str:
    return _path(parts).read_text(encoding="utf-8")


def _read_bytes(parts: tuple[str, ...]) -> bytes:
    return _path(parts).read_bytes()


def _path(parts: tuple[str, ...]) -> Path:
    path = fixtures_dir().joinpath(*parts)
    if not path.is_file():
        raise FileNotFoundError(f"Reliability fixture not found: {path}")
    return path
