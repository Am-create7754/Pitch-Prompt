"""Unit tests for `story.comparison.build_comparison_story` -- the Comparative
Intelligence Engine (this phase's requirements 6-11). Uses `synthetic_analytics_db`
(Phase 3/4's fixture: P1 "Player One" dominates batting, P2 "Player Two" barely
bats, B1 "Bowler One")."""

from ipl_intelligence.story.claims import validate_story_claims
from ipl_intelligence.story.comparison import build_comparison_story
from ipl_intelligence.story.models import AnswerDepth, StoryType


def test_comparison_requires_at_least_two_players(synthetic_analytics_db):
    import pytest

    with pytest.raises(ValueError):
        build_comparison_story(["P1"], "batting", "q", synthetic_analytics_db)


def test_quick_depth_has_only_core_dimensions(synthetic_analytics_db):
    story = build_comparison_story(["P1", "P2"], "batting", "q", synthetic_analytics_db, depth=AnswerDepth.QUICK)
    assert {d.dimension for d in story.dimension_results} == {"runs", "average", "strike_rate"}


def test_analysis_depth_adds_boundary_dot_and_phase_dimensions(synthetic_analytics_db):
    story = build_comparison_story(["P1", "P2"], "batting", "q", synthetic_analytics_db, depth=AnswerDepth.ANALYSIS)
    dims = {d.dimension for d in story.dimension_results}
    assert "boundary_percentage" in dims
    assert "dot_ball_percentage" in dims
    assert "powerplay_strike_rate" in dims


def test_dimension_winner_is_deterministic(synthetic_analytics_db):
    story = build_comparison_story(["P1", "P2"], "batting", "q", synthetic_analytics_db, depth=AnswerDepth.ANALYSIS)
    runs_dim = next(d for d in story.dimension_results if d.dimension == "runs")
    assert runs_dim.leader == "Player One"
    assert runs_dim.metric_values == {"Player One": 168, "Player Two": 1}
    assert runs_dim.delta == 167.0


def test_undefined_metric_produces_no_leader_not_a_guess(synthetic_analytics_db):
    """Player Two never got out (0 balls faced across... actually P2 has an
    undefined average) -- a dimension with fewer than 2 defined values must never
    invent a leader."""
    story = build_comparison_story(["P1", "P2"], "batting", "q", synthetic_analytics_db, depth=AnswerDepth.ANALYSIS)
    average_dim = next(d for d in story.dimension_results if d.dimension == "average")
    assert average_dim.leader is None


def test_no_forced_overall_winner_when_leadership_splits(synthetic_analytics_db):
    """Real data check (docs/DECISIONS.md): when dimensions split leadership, the
    conclusion must state both sides, never declare one player unconditionally
    better (this phase's requirement 7)."""
    story = build_comparison_story(["P1", "P2"], "bowling", "q", synthetic_analytics_db, depth=AnswerDepth.ANALYSIS)
    # bowling comparison here is a degenerate case (P1/P2 are batters) -- just checks
    # the conclusion never says "is better" unconditionally.
    assert "is better" not in story.conclusion.lower()


def test_delta_only_computed_for_exactly_two_defined_values(synthetic_analytics_db):
    story = build_comparison_story(["P1", "P2"], "batting", "q", synthetic_analytics_db, depth=AnswerDepth.ANALYSIS)
    average_dim = next(d for d in story.dimension_results if d.dimension == "average")
    assert average_dim.delta is None  # only one player has a defined average


def test_claims_are_grounded(synthetic_analytics_db):
    story = build_comparison_story(["P1", "P2"], "batting", "q", synthetic_analytics_db, depth=AnswerDepth.DEEP_DIVE)
    warnings = validate_story_claims(story.claims, story.evidence, known_entities=["Player One", "Player Two"])
    assert warnings == []


def test_weighted_score_requires_explicit_profile(synthetic_analytics_db):
    story = build_comparison_story(["P1", "P2"], "batting", "q", synthetic_analytics_db, depth=AnswerDepth.ANALYSIS)
    assert story.weighted_score is None
    assert any("no overall weighting" in l.lower() for l in story.limitations)


def test_weighted_score_when_profile_given(synthetic_analytics_db):
    from ipl_intelligence.story.models import WeightProfile

    profile = WeightProfile(name="volume", weights={"runs": 1.0})
    story = build_comparison_story(["P1", "P2"], "batting", "q", synthetic_analytics_db, depth=AnswerDepth.ANALYSIS, weight_profile=profile)
    assert story.weighted_score is not None
    assert story.weighted_score.scores["Player One"] == 1.0
    assert story.weighted_score.scores["Player Two"] == 0.0


def test_story_type_and_route(synthetic_analytics_db):
    story = build_comparison_story(["P1", "P2"], "batting", "q", synthetic_analytics_db)
    assert story.story_type == StoryType.PLAYER_COMPARISON
    assert story.route == "deterministic"


def test_season_progression_only_at_deep_dive(synthetic_analytics_db):
    quick = build_comparison_story(["P1", "P2"], "batting", "q", synthetic_analytics_db, depth=AnswerDepth.QUICK)
    deep = build_comparison_story(["P1", "P2"], "batting", "q", synthetic_analytics_db, depth=AnswerDepth.DEEP_DIVE)
    assert not any(s.title == "Season progression" for s in quick.sections)
    assert any(s.title == "Season progression" for s in deep.sections)


def test_reader_facing_text_has_no_repr_or_long_floats(synthetic_analytics_db):
    """Claim sentences and methodology are shown to users as-is: values to 2 decimals
    (whole numbers exact), the scope in words -- never `AnalyticsFilters(...)`. The
    unrounded values stay in `dimension_results` for anything that computes."""
    import re

    story = build_comparison_story(["P1", "P2"], "batting", "q", synthetic_analytics_db, depth=AnswerDepth.ANALYSIS)
    text = " ".join([c.statement for c in story.claims] + story.methodology)
    assert "AnalyticsFilters" not in text and "=None" not in text
    assert not re.search(r"\d+\.\d{3,}", text)
    assert "Comparison scope: all IPL matches (Super Overs excluded)." in story.methodology
    runs_claim = next(c.statement for c in story.claims if c.statement.startswith("Player One leads in runs"))
    assert "Player One 168 vs Player Two 1" in runs_claim and "(difference: 167)" in runs_claim
