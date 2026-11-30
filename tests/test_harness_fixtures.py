"""Tests for repo fixture path resolution and loaders."""

from pathlib import Path

import pytest

from psx_mcp.harness import fixtures


def test_repo_fixture_loaders_read_committed_artifacts() -> None:
    html = fixtures.company_html()
    assert "OGDC" in html
    assert "quote__details" in html

    kse100 = fixtures.kse100_html()
    assert "<table" in kse100
    assert "SYMBOL" in kse100

    pdf = fixtures.filing_pdf_bytes()
    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 1_000


def test_fixture_dir_can_be_overridden(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    portal = tmp_path / "psx_portal"
    filings = tmp_path / "psx_filings"
    portal.mkdir()
    filings.mkdir()
    (portal / "company_OGDC.html").write_text("company override", encoding="utf-8")
    (portal / "kse100.html").write_text("index override", encoding="utf-8")
    (filings / "OGDC-2026Q1-quarterly-report.pdf").write_bytes(b"%PDF override")

    monkeypatch.setenv(fixtures.FIXTURES_ENV, str(tmp_path))

    assert fixtures.company_html() == "company override"
    assert fixtures.kse100_html() == "index override"
    assert fixtures.filing_pdf_bytes() == b"%PDF override"


def test_override_must_point_at_an_existing_fixture(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv(fixtures.FIXTURES_ENV, str(tmp_path / "missing"))

    with pytest.raises(FileNotFoundError, match=fixtures.FIXTURES_ENV):
        fixtures.company_html()


def test_missing_fixture_file_raises_a_clear_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv(fixtures.FIXTURES_ENV, str(tmp_path))

    with pytest.raises(FileNotFoundError, match="company_OGDC.html"):
        fixtures.company_html()
