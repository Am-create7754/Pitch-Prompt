"""Unit tests for `story.career` -- peak-season analysis and career trend detection
(this phase's requirements 20-21)."""

from ipl_intelligence.analytics.models import BattingStats
from ipl_intelligence.story.career import _career_trend, build_career_story
from ipl_intelligence.story.claims import validate_story_claims
from ipl_intelligence.story.models import AnswerDepth, StoryType


def _stats(runs=0, sr=None, balls=250):
    return BattingStats(
        player_id="p1", display_name="Test Player", matches=10, innings=10, not_outs=0, runs=runs,
        balls_faced=balls, highest_score=runs, highest_score_is_not_out=False, average=runs / 10,
        average_undefined_reason=None, strike_rate=sr, strike_rate_undefined_reason=None if sr else "no_balls_faced",
        fours=0, sixes=0, dot_balls=0, dot_ball_percentage=0.0, thirties_plus=0, fifties=0, hundreds=0,
    )


def test_career_trend_insufficient_data_with_fewer_than_3_seasons():
    by_season = {"2020": _stats(sr=100), "2021": _stats(sr=110)}
    assert _career_trend(by_season, "strike_rate") is None


def test_career_trend_computes_early_late_split():
    by_season = {str(y): _stats(sr=100 + y) for y in range(2015, 2024)}  # 9 seasons, SR 115..123
    trend = _career_trend(by_season, "strike_rate")
    assert trend is not None
    assert trend["n_seasons"] == 9
    assert trend["late_mean"] > trend["early_mean"]
    assert trend["delta"] > 0


def test_career_trend_excludes_seasons_without_the_metric():
    by_season = {"2020": _stats(sr=None), "2021": _stats(sr=100), "2022": _stats(sr=110), "2023": _stats(sr=120)}
    trend = _career_trend(by_season, "strike_rate")
    # Only 3 seasons have a defined strike_rate -- the None season must not count.
    assert trend is not None
    assert trend["n_seasons"] == 3


def test_unknown_player_raises(match_intelligence_db):
    from ipl_intelligence.analytics.db import PlayerNotFoundError
    import pytest

    with pytest.raises(PlayerNotFoundError):
        build_career_story("does-not-exist", "batting", "q", match_intelligence_db)


def test_no_season_data_is_honest(synthetic_analytics_db):
    """A real player with zero batting involvement has no season data -- the story
    must say so honestly rather than crash or fabricate a career."""
    synthetic_analytics_db.execute("INSERT INTO players VALUES ('P9', 'Player Nine', [])")
    story = build_career_story("P9", "batting", "q", synthetic_analytics_db)
    assert "No season-level data" in story.conclusion
    assert story.limitations


def test_career_story_basic_structure(synthetic_analytics_db):
    story = build_career_story("P1", "batting", "q", synthetic_analytics_db, depth=AnswerDepth.ANALYSIS)
    assert story.story_type == StoryType.PLAYER_CAREER
    assert story.claims
    assert story.evidence
    warnings = validate_story_claims(story.claims, story.evidence, known_entities=["Player One"])
    assert warnings == []


def test_deep_dive_adds_phase_evolution_sections(synthetic_analytics_db):
    quick_or_analysis = build_career_story("P1", "batting", "q", synthetic_analytics_db, depth=AnswerDepth.ANALYSIS)
    deep = build_career_story("P1", "batting", "q", synthetic_analytics_db, depth=AnswerDepth.DEEP_DIVE)
    assert len(deep.sections) >= len(quick_or_analysis.sections)
