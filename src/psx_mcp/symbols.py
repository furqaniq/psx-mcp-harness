"""Canonical KSE-100 symbol index and query resolution.

The committed dataset is the single source of truth for which tickers are
valid. Loading and matching are offline; searching never touches the network.

Ranking tiers, strongest first:

1. ``exact_ticker`` — the query is the ticker (``OGDC``).
2. ``ticker_prefix`` — the ticker starts with the query (``HB`` → HBL, HUBC).
3. ``name_prefix`` — the normalized company name starts with the query
   (``meezan bank`` → MEBL).
4. ``fuzzy`` — :mod:`difflib` similarity above :data:`FUZZY_CUTOFF`
   (``mezan bank`` → MEBL).

Within a tier, ``score`` is the prefix coverage the query achieved against the
matched string, or the similarity ratio for fuzzy matches. Ties are broken by
ticker ascending, so results are deterministic.
"""

import difflib
import json
import re
from functools import lru_cache
from importlib.resources import files

from psx_mcp.models import MatchType, SymbolEntry, SymbolIndex, SymbolMatch

_DATASET = ("data", "kse100.json")
MAX_RESULTS = 10
FUZZY_CUTOFF = 0.75
_CORPORATE_SUFFIXES = ("COMPANY", "CORPORATION", "CORP", "LIMITED", "LTD", "PLC", "INC", "CO")
_TIER_ORDER = {
    MatchType.EXACT_TICKER: 0,
    MatchType.TICKER_PREFIX: 1,
    MatchType.NAME_PREFIX: 2,
    MatchType.FUZZY: 3,
}


@lru_cache(maxsize=1)
def load_index() -> SymbolIndex:
    """Load the committed symbol dataset once, from the installed package."""
    resource = files("psx_mcp").joinpath(*_DATASET)
    return SymbolIndex.model_validate(json.loads(resource.read_text(encoding="utf-8")))


def search(query: str, index: SymbolIndex | None = None) -> list[SymbolMatch]:
    """Rank indexed symbols against ``query``; unknown queries return ``[]``."""
    normalized = _normalize(query)
    if not normalized:
        return []

    index = index or load_index()
    matches = [
        match for entry in index.symbols if (match := _match_entry(entry, normalized)) is not None
    ]
    matches.sort(key=lambda match: (_TIER_ORDER[match.match_type], -match.score, match.symbol))
    return matches[:MAX_RESULTS]


def _match_entry(entry: SymbolEntry, query: str) -> SymbolMatch | None:
    if query == entry.symbol:
        return _match(entry, MatchType.EXACT_TICKER, 1.0)
    if entry.symbol.startswith(query):
        return _match(entry, MatchType.TICKER_PREFIX, len(query) / len(entry.symbol))

    name = _normalize(entry.name)
    if name.startswith(query):
        return _match(entry, MatchType.NAME_PREFIX, len(query) / len(name))

    similarity = _similarity(query, name)
    if similarity >= FUZZY_CUTOFF:
        return _match(entry, MatchType.FUZZY, similarity)
    return None


def _similarity(query: str, normalized_name: str) -> float:
    """Best similarity against the full normalized name and its suffix-free core."""
    return max(
        _ratio(query, normalized_name),
        _ratio(query, _strip_corporate_suffixes(normalized_name)),
    )


def _ratio(left: str, right: str) -> float:
    return difflib.SequenceMatcher(None, left, right, autojunk=False).ratio()


def _strip_corporate_suffixes(name: str) -> str:
    tokens = name.split()
    while len(tokens) > 1 and tokens[-1] in _CORPORATE_SUFFIXES:
        tokens.pop()
    return " ".join(tokens)


def _match(entry: SymbolEntry, match_type: MatchType, score: float) -> SymbolMatch:
    return SymbolMatch(
        symbol=entry.symbol,
        name=entry.name,
        sector=entry.sector,
        match_type=match_type,
        score=round(score, 4),
    )


def _normalize(text: str) -> str:
    """Fold case, expand ``&`` and punctuation, and collapse whitespace."""
    expanded = text.upper().replace("&", " AND ")
    return " ".join(re.sub(r"[^A-Z0-9]+", " ", expanded).split())
