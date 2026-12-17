"""Unit tests for `ipl_intelligence.understanding` mechanics (real-data behavior is in
tests/golden/test_understanding_reference.py)."""

from ipl_intelligence.analytics.batting import BATTING_LEADERBOARD_METRICS
from ipl_intelligence.analytics.bowling import BOWLING_LEADERBOARD_METRICS
from ipl_intelligence.analytics.phases import PHASE_OVER_RANGES, VALID_PHASES
from ipl_intelligence.understanding.entities import Candidate, PlayerFacts, dominant_candidate, player_facts
from ipl_intelligence.understanding.interpret import names_distinct, normalize_question, understand
from ipl_intelligence.understanding.lexicon import (
    LOWER_IS_BETTER,
    MATCHUP_PHRASES,
    METRIC_TERMS,
    PHASE_TERMS,
    phase_description,
)
from ipl_intelligence.understanding.model import Confidence


def test_every_lexicon_metric_is_one_the_engine_computes():
    for term in METRIC_TERMS:
        valid = {"batting": BATTING_LEADERBOARD_METRICS, "bowling": BOWLING_LEADERBOARD_METRICS}.get(
            term.stat_type, BATTING_LEADERBOARD_METRICS | BOWLING_LEADERBOARD_METRICS
        )
        assert term.metric in valid, term


def test_every_lexicon_phase_is_a_defined_phase():
    assert {t.phase for t in PHASE_TERMS} <= VALID_PHASES


def test_phase_descriptions_come_from_the_phase_definition():
    lo, hi = PHASE_OVER_RANGES["death"]
    assert phase_description("death") == f"death overs (overs {lo + 1}–{hi + 1})" == "death overs (overs 16–20)"


def test_lower_is_better_matches_the_bowling_leaderboard_default():
    # analytics.bowling ranks economy/average/strike_rate ascending by default.
    assert LOWER_IS_BETTER == {("bowling", "economy"), ("bowling", "average"), ("bowling", "strike_rate")}


def test_a_bare_v_is_never_a_versus_cue():
    assert "v" not in MATCHUP_PHRASES  # "V Kohli" would lose its initial


def test_normalize_question_strips_possessives_and_punctuation():
    assert normalize_question("Kohli's wagon-wheel?!") == "kohli wagon-wheel"


def test_primary_role_needs_a_clear_majority():
    assert PlayerFacts(10, 50, 3000).primary_role == "bowling"
    assert PlayerFacts(10, 3000, 50).primary_role == "batting"
    assert PlayerFacts(10, 1000, 900).primary_role is None
    assert PlayerFacts(0, 0, 0).primary_role is None


def test_a_dominant_candidate_needs_many_more_appearances():
    a, b = Candidate("a", "V Kohli"), Candidate("b", "T Kohli")
    assert dominant_candidate([a, b], {"a": PlayerFacts(275, 1, 1), "b": PlayerFacts(3, 1, 1)}) == a
    assert dominant_candidate([a, b], {"a": PlayerFacts(60, 1, 1), "b": PlayerFacts(40, 1, 1)}) is None
    assert dominant_candidate([a, b], {"a": PlayerFacts(12, 1, 1), "b": PlayerFacts(1, 1, 1)}) is None  # too few to judge


def test_shared_display_names_are_never_told_apart_by_name():
    assert names_distinct([Candidate("a", "V Kohli"), Candidate("b", "T Kohli")])
    assert not names_distinct([Candidate("a", "Harmeet Singh"), Candidate("b", "Harmeet Singh")])


def test_a_database_without_deliveries_gives_no_routing_signal_and_no_crash(resolution_db):
    assert player_facts(resolution_db) == {}


def test_a_question_about_nothing_recorded_is_unclear(synthetic_analytics_db):
    interp = understand("what's up", synthetic_analytics_db).interpretation
    assert interp.confidence == Confidence.UNCLEAR
    assert interp.needed and not interp.options


def test_a_missing_dimension_is_named(synthetic_analytics_db):
    interp = understand("fastest ball ever bowled", synthetic_analytics_db).interpretation
    assert any("Ball speed" in u for u in interp.unavailable)
