"""Unit tests for `match_intelligence.pressure`/`turning_points` against
`match_intelligence_db`."""

from ipl_intelligence.match_intelligence.collapses import detect_collapses
from ipl_intelligence.match_intelligence.models import CollapseCriteria
from ipl_intelligence.match_intelligence.partnerships import reconstruct_partnerships
from ipl_intelligence.match_intelligence.pressure import build_chase_pressure
from ipl_intelligence.match_intelligence.state import build_over_states, reconstruct_innings_deliveries
from ipl_intelligence.match_intelligence.swings import detect_swings
from ipl_intelligence.match_intelligence.turning_points import build_turning_point_candidates


def test_chase_pressure_never_manufactures_a_percentage(match_intelligence_db):
    """Structural check on the model contract itself: `ChasePressurePoint` has no
    win-probability-shaped field -- every field is a directly measurable quantity."""
    from ipl_intelligence.match_intelligence.models import ChasePressurePoint

    assert "probability" not in ChasePressurePoint.model_fields
    assert "win_pct" not in ChasePressurePoint.model_fields


def test_chase_pressure_required_run_rate_progression(match_intelligence_db):
    deliveries = reconstruct_innings_deliveries("mi1", 2, match_intelligence_db)
    overs = build_over_states(deliveries, target_runs=37, target_legal_balls=24)
    points = build_chase_pressure(overs, target=37)
    assert len(points) == 4
    assert points[0].target == 37
    assert points[0].wickets_remaining == 10
    assert points[-1].wickets_remaining == 9  # P5 out in over 2
    assert points[2].recent_wickets == 1  # 1 wicket within the trailing 3-over window


def test_chase_pressure_empty_for_no_overs():
    assert build_chase_pressure([], target=100) == []


def test_turning_point_candidates_compose_existing_evidence_only(match_intelligence_db):
    """No new detection logic -- every candidate must trace back to an evidenced
    field already present on a collapse/swing/partnership/pressure object."""
    deliveries1 = reconstruct_innings_deliveries("mi1", 1, match_intelligence_db)
    overs1 = build_over_states(deliveries1)
    partnerships1 = reconstruct_partnerships(deliveries1)
    collapses = detect_collapses(deliveries1, CollapseCriteria(min_wickets=2, max_runs=5))
    swings = detect_swings(overs1)

    candidates = build_turning_point_candidates(
        collapses=collapses, swings=swings, partnerships=partnerships1, chase_pressure=[],
        min_partnership_runs=15,
    )
    kinds = {c.kind for c in candidates}
    assert "collapse" in kinds
    assert "high_impact_partnership" in kinds
    for c in candidates:
        assert c.description  # every candidate has a deterministic, evidenced description
        assert c.match_id == "mi1"


def test_turning_point_candidates_empty_when_nothing_detected():
    assert build_turning_point_candidates(collapses=[], swings=[], partnerships=[], chase_pressure=[]) == []


def test_required_rate_spike_candidate(match_intelligence_db):
    deliveries = reconstruct_innings_deliveries("mi1", 2, match_intelligence_db)
    overs = build_over_states(deliveries, target_runs=37, target_legal_balls=24)
    pressure = build_chase_pressure(overs, target=37)
    candidates = build_turning_point_candidates(
        collapses=[], swings=[], partnerships=[], chase_pressure=pressure, required_rate_spike_delta=4.0,
    )
    assert any(c.kind == "required_rate_spike" for c in candidates)
    spike = next(c for c in candidates if c.kind == "required_rate_spike")
    assert spike.evidence.rrr_before is not None and spike.evidence.rrr_after is not None
    assert spike.evidence.rrr_after > spike.evidence.rrr_before
