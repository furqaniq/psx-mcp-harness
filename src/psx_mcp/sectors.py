"""Canonical PSX sector taxonomy and name normalization.

The committed taxonomy is the single source of truth for which sector names
are valid. It is loaded offline from the installed package and shared by
``list_sectors``, ``get_sector_performance``, and their tests so the sector
list cannot drift between tools.

Sector names are compared with the same folding as symbol search: case is
ignored, ``&`` and ``AND`` are equivalent, punctuation becomes a space, and
runs of whitespace collapse. :func:`canonical_sector` maps any accepted
variant back to the taxonomy's exact uppercase spelling.
"""

import json
from functools import lru_cache
from importlib.resources import files

from psx_mcp.models import SectorTaxonomy
from psx_mcp.text import normalize_text

__all__ = [
    "canonical_sector",
    "is_known_sector",
    "load_taxonomy",
    "normalize_sector",
]

_DATASET = ("data", "sectors.json")


@lru_cache(maxsize=1)
def load_taxonomy() -> SectorTaxonomy:
    """Load the committed sector taxonomy once, from the installed package."""
    resource = files("psx_mcp").joinpath(*_DATASET)
    return SectorTaxonomy.model_validate(json.loads(resource.read_text(encoding="utf-8")))


def normalize_sector(name: str) -> str:
    """Normalize a sector name into its comparison key."""
    return normalize_text(name)


def canonical_sector(name: str) -> str | None:
    """Return the taxonomy's canonical spelling for ``name``, or ``None``."""
    key = normalize_sector(name)
    if not key:
        return None
    return _canonical_by_key().get(key)


def is_known_sector(name: str) -> bool:
    """Return whether ``name`` resolves to a sector in the taxonomy."""
    return canonical_sector(name) is not None


@lru_cache(maxsize=1)
def _canonical_by_key() -> dict[str, str]:
    return {normalize_sector(name): name for name in load_taxonomy().sectors}
