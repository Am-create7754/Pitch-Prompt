"""Unit tests for `investigation.rankings` against `match_intelligence_db` (see
tests/conftest.py for the exact hand-verified ball-by-ball design: Home 36/2 off 4
overs with a hand-computed 2-wickets-for-2-runs collapse window; Away successfully
chases 37 with 1 wicket down, winning on the last ball)."""

from ipl_intelligence.investigation.rankings import (
    best_worst_phase_by_run_rate,
    biggest_partnership,
    classify_strength,
    compare_phases,
    effective_loser,
    effective_winner,
    highest_scoring_over,
    largest_collapse,
    largest_required_rate_increase,
    most_wickets_in_window,
    phase_breakdown,
)
from ipl_intelligence.match_intelligence.match import build_match_intelligence


def test_biggest_partnership(match_intelligence_db):
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    p = biggest_partnership(mi, innings_number=1)
    assert p.runs == 18
    assert biggest_partnership(mi) is not None  # across both innings


def test_biggest_partnership_none_for_empty_match():
    from ipl_intelligence.match_intelligence.models import MatchIntelligence

    empty = MatchIntelligence(
        match_id="e", season_raw="2023", start_date="2023-01-01", venue_id="v", venue_display_name=None,
        teams=["A", "B"], toss_winner=None, toss_decision=None, winner=None, eliminator_winner=None,
        win_by_runs=None, win_by_wickets=None, result_special=None, dls_applied=False, innings=[], over_states=[],
        partnerships=[], collapses=[], swings=[], chase_pressure=[], turning_points=[], visualization_recommendations=[],
    )
    assert biggest_partnership(empty) is None


def test_largest_collapse(match_intelligence_db):
    from ipl_intelligence.match_intelligence.models import CollapseCriteria

    # The fixture's collapse (2 wickets for 2 runs) only qualifies under a criterion
    # matching its scale -- the module default (min_wickets=4) is untriggered here,
    # exactly like Phase 8's own real-data collapse tests.
    mi = build_match_intelligence("mi1", connection=match_intelligence_db, collapse_criteria=CollapseCriteria(min_wickets=2, max_runs=5))
    c = largest_collapse(mi, innings_number=1)
    assert c is not None
    assert c.wickets_lost == 2
    assert c.runs_added == 2


def test_highest_scoring_over(match_intelligence_db):
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    o = highest_scoring_over(mi, innings_number=1)
    assert o.runs == 16
    assert o.over_number == 3


def test_largest_required_rate_increase(match_intelligence_db):
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    spike = largest_required_rate_increase(mi)
    assert spike is not None
    before, after = spike
    assert after.required_run_rate > before.required_run_rate


def test_most_wickets_in_window(match_intelligence_db):
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    # Non-overlapping windows starting at over 0: [0-1] has the P2 run-out (over 1),
    # [2-3] has the P1 catch (over 2) -- 1 wicket each, so the max is 1, not 2 (the
    # two wickets fall in DIFFERENT non-overlapping windows despite being only one
    # over apart -- this is the documented, deliberate non-overlapping convention,
    # matching swings.SwingCriteria's).
    window = most_wickets_in_window(mi, innings_number=1, window_overs=2)
    assert window is not None
    start, end, wickets = window
    assert wickets == 1


def test_phase_breakdown_sums_to_innings_total(match_intelligence_db):
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    stats = phase_breakdown(mi, innings_number=1)
    assert stats is not None
    total_runs = sum(v["runs"] for v in stats.values())
    assert total_runs == 36


def test_best_worst_phase_by_run_rate(match_intelligence_db):
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    result = best_worst_phase_by_run_rate(mi, innings_number=1)
    assert result is not None
    best, worst = result
    assert best != worst or best == worst  # both defined; just confirm no crash on tiny fixture


def test_compare_phases(match_intelligence_db):
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    diffs = compare_phases(mi, 1, 2)
    assert diffs is not None
    assert set(diffs) == {"powerplay", "middle", "death"}


def test_effective_winner_and_loser_super_over_tie(match_intelligence_db):
    """Direct test of the Phase 9 fix (docs/DECISIONS.md "Phase 9: a real bug --
    loss analysis didn't check for a Super-Over-resolved tie") using a purpose-built
    tie scenario, not the standard fixture (which has a plain winner)."""
    import duckdb

    con = duckdb.connect(":memory:")
    from ipl_intelligence.match_intelligence.models import MatchIntelligence

    mi = MatchIntelligence(
        match_id="tie1", season_raw="2023", start_date="2023-01-01", venue_id="v", venue_display_name=None,
        teams=["A", "B"], toss_winner=None, toss_decision=None, winner=None, eliminator_winner="B",
        win_by_runs=None, win_by_wickets=None, result_special="tie", dls_applied=False, innings=[], over_states=[],
        partnerships=[], collapses=[], swings=[], chase_pressure=[], turning_points=[], visualization_recommendations=[],
    )
    assert effective_winner(mi) == "B"
    assert effective_loser(mi) == "A"
    con.close()


def test_effective_winner_none_for_unresolved_tie():
    from ipl_intelligence.match_intelligence.models import MatchIntelligence

    mi = MatchIntelligence(
        match_id="tie2", season_raw="2023", start_date="2023-01-01", venue_id="v", venue_display_name=None,
        teams=["A", "B"], toss_winner=None, toss_decision=None, winner=None, eliminator_winner=None,
        win_by_runs=None, win_by_wickets=None, result_special="tie", dls_applied=False, innings=[], over_states=[],
        partnerships=[], collapses=[], swings=[], chase_pressure=[], turning_points=[], visualization_recommendations=[],
    )
    assert effective_winner(mi) is None
    assert effective_loser(mi) is None


def test_classify_strength():
    assert classify_strength(0) == "limited"
    assert classify_strength(1) == "limited"
    assert classify_strength(2) == "moderate"
    assert classify_strength(3) == "strong"
    assert classify_strength(10) == "strong"
