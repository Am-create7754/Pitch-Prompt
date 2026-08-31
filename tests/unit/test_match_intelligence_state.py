"""Unit tests for delivery/over-state reconstruction (`match_intelligence.state`)
against the hand-constructed `match_intelligence_db` fixture (see tests/conftest.py
for the exact ball-by-ball design and hand-verified expected totals)."""

from ipl_intelligence.match_intelligence.state import build_over_states, reconstruct_innings_deliveries


def test_delivery_state_reconstruction_totals(match_intelligence_db):
    deliveries = reconstruct_innings_deliveries("mi1", 1, match_intelligence_db)
    assert len(deliveries) == 24
    assert deliveries[-1].score_after == 36
    assert deliveries[-1].wickets_after == 2
    # Running state must be non-decreasing (docs/ANALYTICS_SPEC.md invariant).
    scores = [d.score_after for d in deliveries]
    assert scores == sorted(scores)


def test_delivery_state_empty_for_nonexistent_innings(match_intelligence_db):
    assert reconstruct_innings_deliveries("mi1", 99, match_intelligence_db) == []


def test_non_striker_dismissal_recorded_correctly(match_intelligence_db):
    """P2 is run out despite never appearing as `batter` on any delivery -- the
    dismissal must still be attached to the correct ball with the correct player,
    independent of who was on strike (CLAUDE.md rule 15's non-striker case)."""
    deliveries = reconstruct_innings_deliveries("mi1", 1, match_intelligence_db)
    wicket_ball = next(d for d in deliveries if d.player_out_id == "P2")
    assert wicket_ball.dismissal_kind == "run out"
    assert wicket_ball.batter_id == "P1"  # P2 was the non-striker, not the batter, on this ball
    assert wicket_ball.non_striker_id == "P2"


def test_partnership_group_increments_on_pair_change(match_intelligence_db):
    deliveries = reconstruct_innings_deliveries("mi1", 1, match_intelligence_db)
    groups = [d.partnership_group for d in deliveries]
    assert groups == sorted(groups)  # monotonically non-decreasing
    assert groups[0] == 0
    assert groups[-1] == 2  # three partnerships: (P1,P2), (P1,P3), (P3,P4)


def test_over_state_reconstruction(match_intelligence_db):
    deliveries = reconstruct_innings_deliveries("mi1", 1, match_intelligence_db)
    overs = build_over_states(deliveries)
    assert len(overs) == 4
    assert [o.runs for o in overs] == [12, 6, 2, 16]
    assert [o.cumulative_runs for o in overs] == [12, 18, 20, 36]
    assert overs[1].wickets == 1  # P2 run out
    assert overs[2].wickets == 1  # P1 caught
    assert overs[-1].cumulative_wickets == 2


def test_over_state_empty_for_no_deliveries():
    assert build_over_states([]) == []


def test_chase_over_state_has_required_run_rate(match_intelligence_db):
    deliveries = reconstruct_innings_deliveries("mi1", 2, match_intelligence_db)
    overs = build_over_states(deliveries, target_runs=37, target_legal_balls=24)
    assert overs[0].runs_required == 29  # 37 - 8
    assert overs[0].balls_remaining == 18
    assert overs[0].required_run_rate == 29 / (18 / 6)
    # target reached exactly on the final ball -> 0 runs required, 0 balls remaining
    assert overs[-1].runs_required == 0
    assert overs[-1].balls_remaining == 0
    assert overs[-1].required_run_rate is None  # undefined once balls_remaining == 0


def test_over_state_non_chase_innings_has_no_required_run_rate(match_intelligence_db):
    deliveries = reconstruct_innings_deliveries("mi1", 1, match_intelligence_db)
    overs = build_over_states(deliveries)  # no target given -- not a chase
    assert all(o.required_run_rate is None and o.runs_required is None for o in overs)


def test_over_state_handles_a_shortened_innings_naturally(match_intelligence_db):
    """A rain-shortened innings simply has fewer overs present -- no rescaling, no
    special-casing (docs/ANALYTICS_SPEC.md "shortened innings" policy, unchanged for
    Phase 8). Simulated here by only reconstructing the first 2 overs' worth of
    deliveries (12 of the 24 legal balls actually bowled)."""
    deliveries = reconstruct_innings_deliveries("mi1", 1, match_intelligence_db)[:12]
    overs = build_over_states(deliveries)
    assert len(overs) == 2  # not 4 -- no fabricated overs, no rescaled boundary
    assert overs[-1].cumulative_runs == 18
    assert overs[-1].cumulative_legal_balls == 12
