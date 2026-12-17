"""Unit tests for ipl_intelligence.analytics.comparisons against synthetic_analytics_db."""

import pytest

from ipl_intelligence.analytics.comparisons import (
    batting_by_season,
    batting_career_vs_season,
    compare_batting,
    compare_bowling,
)
from ipl_intelligence.analytics.filters import AnalyticsFilters


def test_compare_batting_uses_same_metric_definitions_for_both_players(synthetic_analytics_db):
    results = compare_batting(["P1", "P2"], connection=synthetic_analytics_db)
    assert [r.player_id for r in results] == ["P1", "P2"]
    # Same filters (career, unfiltered) applied identically to both -- P1's total is
    # the same figure Phase 3 already validated by hand.
    assert results[0].runs == 168
    assert results[1].runs == 1


def test_compare_batting_applies_the_same_filters_to_all_players(synthetic_analytics_db):
    results = compare_batting(["P1", "P2"], filters=AnalyticsFilters(match_id="m1"), connection=synthetic_analytics_db)
    assert results[0].matches == 1  # P1 batted in m1
    assert results[1].matches == 0  # P2 did not appear in m1 at all


def test_compare_batting_rejects_player_id_in_filters(synthetic_analytics_db):
    with pytest.raises(ValueError):
        compare_batting(["P1", "P2"], filters=AnalyticsFilters(player_id="P1"), connection=synthetic_analytics_db)


def test_compare_bowling_composes_get_bowling_stats(synthetic_analytics_db):
    results = compare_bowling(["B1"], connection=synthetic_analytics_db)
    assert results[0].wickets == 1
    assert results[0].runs_conceded == 171  # matches Phase 3's hand-computed bowling total


def test_career_vs_season_returns_matching_scoped_subsets(synthetic_analytics_db):
    career, season = batting_career_vs_season("P1", "2023", connection=synthetic_analytics_db)
    # every fixture match is season "2023", so career and season-2023 must agree.
    assert career.runs == season.runs == 168
    assert career.matches == season.matches == 4  # m1..m4 (m5 is Super Over, excluded by default)


def test_career_vs_season_for_a_season_never_played_is_a_clean_zero(synthetic_analytics_db):
    career, season = batting_career_vs_season("P1", "1999", connection=synthetic_analytics_db)
    assert career.runs == 168
    assert season.runs == 0
    assert season.matches == 0


def test_batting_by_season_auto_discovers_seasons(synthetic_analytics_db):
    by_season = batting_by_season("P1", connection=synthetic_analytics_db)
    assert set(by_season.keys()) == {"2023"}  # every fixture match is season 2023
    assert by_season["2023"].runs == 168


def test_batting_by_season_rejects_season_in_filters(synthetic_analytics_db):
    with pytest.raises(ValueError):
        batting_by_season("P1", filters=AnalyticsFilters(season="2023"), connection=synthetic_analytics_db)


def test_metric_differences_is_a_minus_b_with_undefined_as_none():
    from ipl_intelligence.analytics.comparisons import metric_differences
    from ipl_intelligence.analytics.models import BattingStats

    base = dict(matches=10, innings=10, not_outs=0, balls_faced=100, highest_score=50, highest_score_is_not_out=False,
                average_undefined_reason=None, strike_rate_undefined_reason=None, fours=5, sixes=2, dot_balls=30,
                dot_ball_percentage=30.0, thirties_plus=1, fifties=1, hundreds=0, meets_qualification=True)
    a = BattingStats(player_id="a", display_name="A", runs=300, average=30.0, strike_rate=150.0, **base)
    b = BattingStats(player_id="b", display_name="B", runs=250, average=None, strike_rate=125.5, **base)
    d = metric_differences(a, b)
    assert d["runs"] == 50 and d["strike_rate"] == 24.5 and d["average"] is None and d["matches"] == 0
    assert "player_id" not in d and "meets_qualification" not in d and "display_name" not in d
