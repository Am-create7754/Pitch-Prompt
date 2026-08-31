"""Unit tests for `match_intelligence.partnerships` against `match_intelligence_db`
(see tests/conftest.py for the exact hand-verified ball-by-ball design)."""

from ipl_intelligence.match_intelligence.partnerships import reconstruct_partnerships
from ipl_intelligence.match_intelligence.state import reconstruct_innings_deliveries


def test_partnership_runs_sum_to_final_score(match_intelligence_db):
    deliveries = reconstruct_innings_deliveries("mi1", 1, match_intelligence_db)
    partnerships = reconstruct_partnerships(deliveries)
    assert sum(p.runs for p in partnerships) == deliveries[-1].score_after == 36


def test_three_partnerships_reconstructed_in_order(match_intelligence_db):
    deliveries = reconstruct_innings_deliveries("mi1", 1, match_intelligence_db)
    partnerships = reconstruct_partnerships(deliveries)
    assert [p.runs for p in partnerships] == [18, 2, 16]
    assert [p.legal_balls for p in partnerships] == [12, 6, 6]
    assert [p.start_score for p in partnerships] == [0, 18, 20]
    assert [p.end_score for p in partnerships] == [18, 20, 36]


def test_non_striker_dismissal_still_ends_the_partnership_correctly(match_intelligence_db):
    """P2 (non-striker) is run out -- the partnership must still be recorded as ended
    by a dismissal, crediting the correct player, even though P2 never appears as
    `batter` on any delivery in it."""
    deliveries = reconstruct_innings_deliveries("mi1", 1, match_intelligence_db)
    first_partnership = reconstruct_partnerships(deliveries)[0]
    assert first_partnership.ended_by_dismissal is True
    assert first_partnership.dismissed_player_display_name == "Player Two"
    assert first_partnership.dismissal_kind == "run out"
    # P2 faced 0 balls as striker -- 0 runs credited, but still a real partnership party
    assert {first_partnership.batter_a_display_name, first_partnership.batter_b_display_name} == {"Player One", "Player Two"}
    p2_runs = first_partnership.batter_a_runs if first_partnership.batter_a_display_name == "Player Two" else first_partnership.batter_b_runs
    assert p2_runs == 0


def test_last_partnership_of_the_innings_is_unbeaten(match_intelligence_db):
    deliveries = reconstruct_innings_deliveries("mi1", 1, match_intelligence_db)
    last_partnership = reconstruct_partnerships(deliveries)[-1]
    assert last_partnership.ended_by_dismissal is False
    assert last_partnership.dismissed_player_id is None


def test_successful_chase_partnerships(match_intelligence_db):
    deliveries = reconstruct_innings_deliveries("mi1", 2, match_intelligence_db)
    partnerships = reconstruct_partnerships(deliveries)
    assert [p.runs for p in partnerships] == [22, 15]
    assert partnerships[-1].ended_by_dismissal is False  # chase completed unbeaten


def test_reconstruct_partnerships_empty_input():
    assert reconstruct_partnerships([]) == []
