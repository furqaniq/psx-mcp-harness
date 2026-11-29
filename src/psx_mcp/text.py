"""Shared text folding for symbol and sector matching."""

import re


def normalize_text(text: str) -> str:
    """Fold case, expand ``&`` and punctuation, and collapse whitespace."""
    expanded = text.upper().replace("&", " AND ")
    return " ".join(re.sub(r"[^A-Z0-9]+", " ", expanded).split())
