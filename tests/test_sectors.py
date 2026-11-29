from psx_mcp.sectors import (
    canonical_sector,
    is_known_sector,
    load_taxonomy,
    normalize_sector,
)
from psx_mcp.symbols import load_index


def test_committed_taxonomy_is_versioned_sorted_and_has_provenance() -> None:
    taxonomy = load_taxonomy()

    assert taxonomy.version
    assert taxonomy.version == taxonomy.captured_at.date().isoformat()
    assert taxonomy.captured_at.tzinfo is not None
    assert taxonomy.sector_count == 36
    assert taxonomy.sector_count == len(taxonomy.sectors)
    assert taxonomy.sectors == sorted(taxonomy.sectors)
    assert len(set(taxonomy.sectors)) == len(taxonomy.sectors)
    assert all(name and name == name.strip() and name == name.upper() for name in taxonomy.sectors)

    assert taxonomy.sources.sectors == "https://dps.psx.com.pk/company/<SYMBOL>"
    assert taxonomy.sources.note.strip()


def test_taxonomy_includes_the_real_psx_labels() -> None:
    sectors = set(load_taxonomy().sectors)

    assert {
        "COMMERCIAL BANKS",
        "FERTILIZER",
        "OIL & GAS EXPLORATION COMPANIES",
        "TEXTILE COMPOSITE",
    } <= sectors


def test_normalize_sector_matches_the_symbol_normalizer_rules() -> None:
    assert normalize_sector(" oil  &  gas exploration companies ") == (
        "OIL AND GAS EXPLORATION COMPANIES"
    )
    assert normalize_sector("Oil and Gas") == normalize_sector("oil & gas")
    assert normalize_sector("TEXTILE-COMPOSITE") == "TEXTILE COMPOSITE"
    assert normalize_sector("   ") == ""


def test_canonical_sector_accepts_case_whitespace_and_ampersand_variants() -> None:
    for name in load_taxonomy().sectors:
        variants = {
            name,
            name.lower(),
            name.title(),
            f"  {name}  ",
            name.replace("&", "and"),
            name.replace("&", "AND"),
            name.replace("&", " & "),
        }
        for variant in variants:
            assert canonical_sector(variant) == name, variant


def test_is_known_sector_rejects_unknown_names() -> None:
    assert is_known_sector("commercial banks") is True
    assert is_known_sector("OIL AND GAS EXPLORATION COMPANIES") is True
    assert is_known_sector("CRYPTO") is False
    assert is_known_sector("") is False
    assert canonical_sector("CRYPTO") is None


def test_kse100_sectors_are_exactly_the_taxonomy() -> None:
    index = load_index()
    dataset_sectors = {entry.sector for entry in index.symbols if entry.sector is not None}

    assert dataset_sectors == set(load_taxonomy().sectors)
    assert all(is_known_sector(entry.sector) for entry in index.symbols if entry.sector)
