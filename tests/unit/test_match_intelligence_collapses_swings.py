"""Unit tests for `match_intelligence.collapses`/`swings` against
`match_intelligence_db` (see tests/conftest.py's docstring for the hand-verified
2-wickets-for-2-runs stretch this fixture was specifically designed to contain)."""

from ipl_intelligence.match_intelligence.collapses import detect_collapses
from ipl_intelligence.match_intelligence.models import CollapseCriteria
from ipl_intelligence.match_intelligence.state import build_over_states, reconstruct_innings_deliveries
from ipl_intelligence.match_intelligence.swings import SwingCriteria, detect_swings


def test_collapse_detected_under_a_configured_criterion(match_intelligence_db):
    deliveries = reconstruct_innings_deliveries("mi1", 1, match_intelligence_db)
    collapses = detect_collapses(deliveries, CollapseCriteria(min_wickets=2, max_runs=5))
    assert len(collapses) == 1
    collapse = collapses[0]
    assert collapse.wickets_lost == 2
    assert collapse.runs_added == 2
    assert collapse.players_dismissed == ["Player Two", "Player One"]
    assert collapse.criteria.min_wickets == 2


def test_collapse_not_detected_under_a_stricter_criterion(match_intelligence_db):
    """No universal threshold -- a stricter `max_runs` that the same stretch doesn't
    satisfy must report no collapse, not a forced/approximate match."""
    deliveries = reconstruct_innings_deliveries("mi1", 1, match_intelligence_db)
    assert detect_collapses(deliveries, CollapseCriteria(min_wickets=2, max_runs=0)) == []


def test_collapse_max_legal_balls_constraint(match_intelligence_db):
    deliveries = reconstruct_innings_deliveries("mi1", 1, match_intelligence_db)
    # The real 2-wicket stretch spans 7 legal balls -- a tighter cap must exclude it.
    assert detect_collapses(deliveries, CollapseCriteria(min_wickets=2, max_runs=10, max_legal_balls=3)) == []
    assert len(detect_collapses(deliveries, CollapseCriteria(min_wickets=2, max_runs=10, max_legal_balls=7))) == 1


def test_no_collapse_in_a_zero_wicket_innings(match_intelligence_db):
    deliveries = reconstruct_innings_deliveries("mi1", 2, match_intelligence_db)[:17]  # before P5's dismissal (ball index 17)
    assert detect_collapses(deliveries, CollapseCriteria(min_wickets=1, max_runs=100)) == []


def test_detect_collapses_empty_input():
    assert detect_collapses([]) == []


# --- swings ---------------------------------------------------------------------------


def test_acceleration_detected_between_slow_and_fast_windows(match_intelligence_db):
    """Innings 1: over0 (12 runs/over) vs over1 (6 runs/over) is a slowdown; over2 (2
    runs/over, the collapse) vs over3 (16 runs/over) is a clear acceleration."""
    deliveries = reconstruct_innings_deliveries("mi1", 1, match_intelligence_db)
    overs = build_over_states(deliveries)
    swings = detect_swings(overs, SwingCriteria(window_overs=1, min_run_rate_delta=5.0, min_cluster_wickets=99))
    kinds = [s.kind for s in swings]
    assert "acceleration" in kinds
    assert "slowdown" in kinds


def test_wicket_cluster_detected():
    """Hand-built `OverState`s (not the fixture, whose two wickets fall in different
    overs) so the "2 wickets in one window" case is tested directly and explicitly."""
    from ipl_intelligence.match_intelligence.models import OverState

    quiet = OverState(
        match_id="x", innings_number=1, over_number=0, legal_balls=6, runs=6, wickets=0, boundaries=0,
        dot_balls=2, cumulative_runs=6, cumulative_wickets=0, cumulative_legal_balls=6, run_rate=6.0,
        over_run_rate=6.0, required_run_rate=None, runs_required=None, balls_remaining=None, phase="powerplay",
    )
    cluster = OverState(
        match_id="x", innings_number=1, over_number=1, legal_balls=6, runs=4, wickets=2, boundaries=0,
        dot_balls=3, cumulative_runs=10, cumulative_wickets=2, cumulative_legal_balls=12, run_rate=5.0,
        over_run_rate=4.0, required_run_rate=None, runs_required=None, balls_remaining=None, phase="powerplay",
    )
    swings = detect_swings([quiet, cluster], SwingCriteria(window_overs=1, min_run_rate_delta=1000, min_cluster_wickets=2))
    assert any(s.kind == "wicket_cluster" and s.after.wickets == 2 for s in swings)


def test_detect_swings_needs_at_least_two_windows():
    assert detect_swings([]) == []
