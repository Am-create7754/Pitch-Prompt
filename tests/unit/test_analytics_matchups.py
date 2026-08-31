"""Unit tests for ipl_intelligence.analytics.matchups against synthetic_analytics_db.

B1 bowls every delivery in the fixture, including all of P1's batting involvement
(see tests/conftest.py) -- so get_matchup(P1, B1) exercises the exact same scenario
Phase 3's test_analytics_batting.py already validated by hand (11 runs out in m1,
102* in m2, 55* in m3, excluding the m4 run-out where P1 was never the specific
batter, and m5's Super Over delivery excluded by default), giving strong
cross-validation for free.
"""

from ipl_intelligence.analytics.db import PlayerNotFoundError
from ipl_intelligence.analytics.filters import AnalyticsFilters
from ipl_intelligence.analytics.matchups import (
    batter_vs_bowlers,
    bowler_vs_batters,
    get_matchup,
    most_frequent_matchups,
)
from ipl_intelligence.analytics.qualification import Qualification


def test_matchup_full_scenario_matches_hand_computed_batting_totals(synthetic_analytics_db):
    m = get_matchup("P1", "B1", connection=synthetic_analytics_db)
    assert m.matches == 3  # m4 excluded: P1 was never the specific batter there
    assert m.innings == 3
    assert m.runs == 168
    assert m.balls == 36
    assert m.sample_size == 36
    assert m.strike_rate == 168 / 36 * 100
    assert m.dot_balls == 3
    assert m.fours == 1
    assert m.sixes == 18
    assert m.boundary_runs == 1 * 4 + 18 * 6
    assert m.dismissals == 1  # the m1 caught dismissal, bowler-credited


def test_wide_does_not_become_a_batter_ball_in_matchup(synthetic_analytics_db):
    # m1's wide delivery (index 3) must not inflate `balls` -- confirmed via the
    # full-scenario total above (36, not 37), but assert it explicitly too.
    m = get_matchup("P1", "B1", connection=synthetic_analytics_db)
    assert m.balls == 36


def test_run_out_does_not_credit_the_bowler_in_matchup(synthetic_analytics_db):
    # m4: P1 was run out (non-bowler-credited) while B1 was bowling. Even though
    # dismissals_resolved records B1 as the delivery's bowler, this must not count
    # toward `dismissals` (which only counts is_bowler_wicket=True events).
    m = get_matchup("P1", "B1", connection=synthetic_analytics_db)
    assert m.dismissals == 1  # only the m1 caught dismissal -- not the m4 run out


def test_super_over_excluded_from_matchup_by_default(synthetic_analytics_db):
    without_so = get_matchup("P1", "B1", connection=synthetic_analytics_db)
    with_so = get_matchup(
        "P1", "B1", filters=AnalyticsFilters(include_super_overs=True), connection=synthetic_analytics_db
    )
    assert with_so.balls == without_so.balls + 1
    assert with_so.runs == without_so.runs + 6
    assert with_so.sixes == without_so.sixes + 1


def test_zero_result_matchup_is_clean_not_an_error(synthetic_analytics_db):
    # B1 never appears as a `batter` anywhere in the fixture (only as a bowler), so
    # this pairing genuinely never occurred -- a valid, empty, non-error result.
    m = get_matchup("B1", "B1", connection=synthetic_analytics_db)
    assert m.matches == 0
    assert m.balls == 0
    assert m.runs == 0
    assert m.strike_rate is None
    assert m.strike_rate_undefined_reason == "no_balls"
    assert m.dot_ball_percentage is None


def test_zero_result_matchup_via_impossible_filter(synthetic_analytics_db):
    # A real pairing (P1 vs B1) scoped to a season neither ever played is likewise a
    # clean empty result, not an error.
    m = get_matchup("P1", "B1", filters=AnalyticsFilters(season="1999"), connection=synthetic_analytics_db)
    assert m.matches == 0
    assert m.balls == 0


def test_unknown_player_id_raises_not_a_silent_empty_result(synthetic_analytics_db):
    try:
        get_matchup("does_not_exist", "B1", connection=synthetic_analytics_db)
        raise AssertionError("expected PlayerNotFoundError")
    except PlayerNotFoundError:
        pass


def test_batter_vs_bowlers_discovery(synthetic_analytics_db):
    results = batter_vs_bowlers("P1", metric="balls", connection=synthetic_analytics_db)
    assert len(results) == 1
    assert results[0].bowler_id == "B1"
    assert results[0].balls == 36


def test_bowler_vs_batters_discovery(synthetic_analytics_db):
    # B1 bowled to both P1 (168 runs across m1-m3) and P2 (1 run in m4).
    results = bowler_vs_batters("B1", metric="runs", connection=synthetic_analytics_db)
    assert len(results) == 2
    assert results[0].batter_id == "P1"  # ranked first: most runs
    assert results[0].runs == 168
    assert results[1].batter_id == "P2"
    assert results[1].runs == 1


def test_matchup_qualification_excludes_low_sample(synthetic_analytics_db):
    results = batter_vs_bowlers(
        "P1", qualification=Qualification(min_balls_faced=1000), connection=synthetic_analytics_db
    )
    assert results == []


def test_matchup_ranking_ascending_vs_descending(synthetic_analytics_db):
    desc = batter_vs_bowlers("P1", metric="balls", ascending=False, connection=synthetic_analytics_db)
    asc = batter_vs_bowlers("P1", metric="balls", ascending=True, connection=synthetic_analytics_db)
    assert [r.balls for r in desc] == sorted([r.balls for r in desc], reverse=True)
    assert [r.balls for r in asc] == sorted([r.balls for r in asc])


def test_most_frequent_matchups(synthetic_analytics_db):
    results = most_frequent_matchups(connection=synthetic_analytics_db)
    assert len(results) == 2  # (P1, B1) and (P2, B1)
    assert results[0].batter_id == "P1"  # ranked first: most balls (36 > 2)
    assert results[0].bowler_id == "B1"
    assert results[0].balls == 36
    assert results[1].batter_id == "P2"
    assert results[1].balls == 2


def test_phase_filter_composes_with_matchup(synthetic_analytics_db):
    # m1's deliveries span over_number 0 and 1 (delivery_index 0-8 -> overs 0,1).
    # Powerplay (over_number 0-5) should capture all of m1 plus all of m2/m3 (which
    # never leave over 0-2), so this is mostly a "does the filter apply without
    # crashing and produce a subset" sanity check rather than a precise recount.
    full = get_matchup("P1", "B1", connection=synthetic_analytics_db)
    powerplay = get_matchup(
        "P1", "B1", filters=AnalyticsFilters(phase="powerplay"), connection=synthetic_analytics_db
    )
    death = get_matchup("P1", "B1", filters=AnalyticsFilters(phase="death"), connection=synthetic_analytics_db)
    assert powerplay.balls + death.balls <= full.balls
    assert death.balls == 0  # nothing in the fixture reaches over_number 15+
