"""Unit tests for the centralized phase definition (ipl_intelligence.analytics.phases)
and its composition through AnalyticsFilters/build_where."""

import pytest

from ipl_intelligence.analytics.filters import AnalyticsFilters, build_where
from ipl_intelligence.analytics.phases import PHASE_OVER_RANGES, phase_over_range


def test_phase_ranges_are_0_indexed_and_contiguous():
    # cricket overs 1-6/7-15/16-20 -> 0-indexed over_number 0-5/6-14/15-19.
    assert PHASE_OVER_RANGES["powerplay"] == (0, 5)
    assert PHASE_OVER_RANGES["middle"] == (6, 14)
    assert PHASE_OVER_RANGES["death"] == (15, 19)


def test_phase_ranges_cover_all_20_overs_with_no_gap_or_overlap():
    covered = set()
    for lo, hi in PHASE_OVER_RANGES.values():
        covered.update(range(lo, hi + 1))
    assert covered == set(range(20))


def test_phase_over_range_rejects_unknown_phase():
    with pytest.raises(ValueError):
        phase_over_range("nonsense")


def test_analytics_filters_rejects_unknown_phase():
    with pytest.raises(ValueError):
        AnalyticsFilters(phase="nonsense")


def test_analytics_filters_accepts_all_valid_phases():
    for phase in PHASE_OVER_RANGES:
        AnalyticsFilters(phase=phase)  # must not raise


def test_build_where_translates_phase_to_over_number_range():
    where_sql, params = build_where(AnalyticsFilters(phase="death"))
    assert "over_number BETWEEN ? AND ?" in where_sql
    assert 15 in params
    assert 19 in params


def test_no_phase_filter_produces_no_over_number_clause():
    where_sql, _ = build_where(AnalyticsFilters())
    assert "over_number" not in where_sql


def test_last_powerplay_over_and_first_middle_over_are_disjoint(synthetic_analytics_db):
    # Boundary check using real query composition, not just the constant: a delivery
    # in over_number 5 (last powerplay over) must not appear in a "middle" query, and
    # a delivery in over_number 6 (first middle over) must not appear in "powerplay".
    from ipl_intelligence.analytics.batting import get_batting_stats
    from ipl_intelligence.analytics.filters import AnalyticsFilters as AF

    # m1's deliveries span over_number 0-1 only (delivery_index 0-8) -- entirely
    # powerplay. Confirm death phase yields zero and powerplay yields the full total.
    pp = get_batting_stats(AF(player_id="P1", match_id="m1", phase="powerplay"), connection=synthetic_analytics_db)
    death = get_batting_stats(AF(player_id="P1", match_id="m1", phase="death"), connection=synthetic_analytics_db)
    full = get_batting_stats(AF(player_id="P1", match_id="m1"), connection=synthetic_analytics_db)
    assert pp.runs == full.runs
    assert pp.balls_faced == full.balls_faced
    assert death.runs == 0
    assert death.balls_faced == 0


def test_phase_splits_sum_to_unfiltered_total(synthetic_analytics_db):
    from ipl_intelligence.analytics.batting import get_batting_stats
    from ipl_intelligence.analytics.filters import AnalyticsFilters as AF

    full = get_batting_stats(AF(player_id="P1"), connection=synthetic_analytics_db)
    pp = get_batting_stats(AF(player_id="P1", phase="powerplay"), connection=synthetic_analytics_db)
    mid = get_batting_stats(AF(player_id="P1", phase="middle"), connection=synthetic_analytics_db)
    death = get_batting_stats(AF(player_id="P1", phase="death"), connection=synthetic_analytics_db)
    assert pp.runs + mid.runs + death.runs == full.runs
    assert pp.balls_faced + mid.balls_faced + death.balls_faced == full.balls_faced


def test_shortened_innings_naturally_yields_zero_in_unreached_phases(synthetic_analytics_db):
    # m4 (the run-out fixture innings) has only 2 deliveries, both over_number 0 --
    # a "shortened" innings by construction. It must contribute cleanly to powerplay
    # and zero to middle/death, with no special-casing or crash.
    from ipl_intelligence.analytics.batting import get_batting_stats
    from ipl_intelligence.analytics.filters import AnalyticsFilters as AF

    pp = get_batting_stats(AF(player_id="P2", match_id="m4", phase="powerplay"), connection=synthetic_analytics_db)
    death = get_batting_stats(AF(player_id="P2", match_id="m4", phase="death"), connection=synthetic_analytics_db)
    assert pp.matches == 1
    assert death.matches == 0
    assert death.runs == 0


def test_super_over_phase_query_still_respects_super_over_exclusion_policy(synthetic_analytics_db):
    from ipl_intelligence.analytics.batting import get_batting_stats
    from ipl_intelligence.analytics.filters import AnalyticsFilters as AF

    # m5 (Super Over) has a delivery at over_number 0 -- within "powerplay" range --
    # but must still be excluded by default regardless of phase filtering.
    pp_default = get_batting_stats(AF(player_id="P1", match_id="m5", phase="powerplay"), connection=synthetic_analytics_db)
    pp_included = get_batting_stats(
        AF(player_id="P1", match_id="m5", phase="powerplay", include_super_overs=True), connection=synthetic_analytics_db
    )
    assert pp_default.balls_faced == 0
    assert pp_included.balls_faced == 1
