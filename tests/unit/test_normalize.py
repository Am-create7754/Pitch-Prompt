"""Unit tests for the pure normalization helpers in ipl_intelligence.ingestion.parse.

These target the specific real-world cases discovered during Phase 1 schema
inspection (docs/DATA_MODEL.md, DECISIONS.md) so a future change can't silently
regress them.
"""

import pytest

from ipl_intelligence.ingestion.parse import (
    MatchParseError,
    normalize_team_id,
    normalize_venue,
    parse_season,
)


def test_normalize_team_id_is_a_simple_slug():
    assert normalize_team_id("Mumbai Indians") == "mumbai_indians"


def test_normalize_team_id_does_not_merge_renamed_franchises():
    # Kings XI Punjab and Punjab Kings are a real historical rename (see
    # data/external/team_name_history.csv) that Phase 1 deliberately does NOT merge.
    assert normalize_team_id("Kings XI Punjab") != normalize_team_id("Punjab Kings")


def test_normalize_venue_merges_city_suffix_variant():
    # Confirmed real case: "Eden Gardens" and "Eden Gardens, Kolkata" are the same
    # ground recorded with/without a trailing city suffix across different seasons.
    venue_id_a, display_a = normalize_venue("Eden Gardens")
    venue_id_b, display_b = normalize_venue("Eden Gardens, Kolkata")
    assert venue_id_a == venue_id_b
    assert display_a == display_b == "Eden Gardens"


def test_normalize_venue_merges_double_suffix_variant():
    # Confirmed real case: "Rajiv Gandhi International Stadium, Uppal, Hyderabad" vs
    # the bare name vs the single-suffix form all refer to one ground.
    id_bare, _ = normalize_venue("Rajiv Gandhi International Stadium")
    id_one_suffix, _ = normalize_venue("Rajiv Gandhi International Stadium, Uppal")
    id_two_suffix, _ = normalize_venue("Rajiv Gandhi International Stadium, Uppal, Hyderabad")
    assert id_bare == id_one_suffix == id_two_suffix


def test_normalize_venue_does_not_merge_genuinely_different_grounds():
    # Feroz Shah Kotla -> Arun Jaitley Stadium is a real rename but NOT a mechanical
    # suffix variant (different base name) -- Phase 1 must not merge it automatically.
    id_a, _ = normalize_venue("Feroz Shah Kotla")
    id_b, _ = normalize_venue("Arun Jaitley Stadium")
    assert id_a != id_b


@pytest.mark.parametrize(
    "season_raw,expected_str,expected_year",
    [
        (2017, "2017", 2017),
        ("2017", "2017", 2017),
        ("2007/08", "2007/08", 2007),
        ("2020/21", "2020/21", 2020),
    ],
)
def test_parse_season_handles_both_observed_formats(season_raw, expected_str, expected_year):
    season_str, start_year = parse_season(season_raw)
    assert season_str == expected_str
    assert start_year == expected_year


def test_parse_season_rejects_unparseable_value():
    with pytest.raises(MatchParseError):
        parse_season("not-a-season")
