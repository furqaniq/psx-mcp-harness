from datetime import UTC, datetime

import pytest

from psx_mcp.models import (
    MatchType,
    SymbolEntry,
    SymbolIndex,
    SymbolIndexSources,
)
from psx_mcp.symbols import MAX_RESULTS, load_index, search


def _index(entries: list[tuple[str, str]]) -> SymbolIndex:
    return SymbolIndex(
        version="test",
        captured_at=datetime(2026, 1, 1, tzinfo=UTC),
        row_count=len(entries),
        sources=SymbolIndexSources(
            constituents="https://example.test/indices/KSE100",
            sectors="https://example.test/company/<SYMBOL>",
        ),
        symbols=[SymbolEntry(symbol=symbol, name=name) for symbol, name in entries],
    )


def test_committed_index_covers_kse100_with_provenance() -> None:
    index = load_index()

    assert index.row_count == 100
    assert index.version
    assert index.version == index.captured_at.date().isoformat()
    assert index.captured_at.tzinfo is not None
    assert index.sources.constituents == "https://dps.psx.com.pk/indices/KSE100"
    assert len({entry.symbol for entry in index.symbols}) == 100
    assert all(entry.name.strip() for entry in index.symbols)
    assert all(entry.sector is None or entry.sector.strip() for entry in index.symbols)

    by_symbol = {entry.symbol: entry for entry in index.symbols}
    assert by_symbol["OGDC"].sector == "OIL & GAS EXPLORATION COMPANIES"
    assert by_symbol["MEBL"].sector == "COMMERCIAL BANKS"


def test_exact_ticker_is_case_insensitive_and_ignores_padding() -> None:
    for query in ("ogdc", " OGDC ", "\tOgDc\n"):
        best = search(query)[0]
        assert best.symbol == "OGDC"
        assert best.match_type is MatchType.EXACT_TICKER


def test_ticker_prefix_outranks_name_prefix() -> None:
    results = search("pak")

    assert results[0].symbol == "PAKT"
    assert results[0].match_type is MatchType.TICKER_PREFIX
    name_prefix_symbols = {
        match.symbol for match in results if match.match_type is MatchType.NAME_PREFIX
    }
    assert {"PAEL", "PGLC"} <= name_prefix_symbols


def test_company_name_prefix_resolves_to_ticker() -> None:
    best = search("meezan bank")[0]

    assert best.symbol == "MEBL"
    assert best.match_type is MatchType.NAME_PREFIX
    assert best.name == "Meezan Bank Limited"


def test_partial_company_name_resolves_to_ticker() -> None:
    assert search("meezan")[0].symbol == "MEBL"


def test_ampersand_and_word_forms_are_equivalent_in_names() -> None:
    for query in ("Oil and Gas Development", "oil & gas development"):
        best = search(query)[0]
        assert best.symbol == "OGDC"
        assert best.match_type is MatchType.NAME_PREFIX


def test_typo_in_company_name_returns_fuzzy_match() -> None:
    best = search("mezan bank")[0]

    assert best.symbol == "MEBL"
    assert best.match_type is MatchType.FUZZY
    assert best.score >= 0.9


def test_typo_in_later_word_returns_fuzzy_match() -> None:
    best = search("lucky cemnt")[0]

    assert best.symbol == "LUCK"
    assert best.match_type is MatchType.FUZZY


def test_exact_ticker_outranks_every_other_tier() -> None:
    index = _index([("ABCD", "Alpha Beta Corp"), ("XYZ", "ABCD Holdings Limited")])

    results = search("abcd", index=index)

    assert [match.match_type for match in results] == [
        MatchType.EXACT_TICKER,
        MatchType.NAME_PREFIX,
    ]


def test_prefix_outranks_a_higher_scoring_fuzzy_match() -> None:
    index = _index([("AAA", "MEZAN BANKING LIMITED"), ("BBB", "MEEZAN BANK LIMITED")])

    results = search("mezan bank", index=index)

    assert [match.symbol for match in results] == ["AAA", "BBB"]
    assert results[0].match_type is MatchType.NAME_PREFIX
    assert results[1].match_type is MatchType.FUZZY
    assert results[1].score > results[0].score


def test_ties_break_by_ticker_ascending() -> None:
    index = _index([("ZZZB", "Beta Bank Limited"), ("ZZZA", "Beta Bank Limited")])

    results = search("beta bank", index=index)

    assert [match.symbol for match in results] == ["ZZZA", "ZZZB"]
    assert results[0].score == results[1].score


def test_results_are_capped_and_ordered_deterministically() -> None:
    results = search("a")

    assert len(results) == MAX_RESULTS
    assert results == search("a")


@pytest.mark.parametrize("query", ["zzzzqqq", "asdfghjkl", "quantum banana", "nosuch"])
def test_unknown_input_returns_no_results(query: str) -> None:
    assert search(query) == []


@pytest.mark.parametrize("query", ["", "   ", "\t\n"])
def test_blank_query_returns_no_results(query: str) -> None:
    assert search(query) == []
