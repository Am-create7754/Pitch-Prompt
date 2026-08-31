"""Unit tests for `story.planner.answer_story_request` -- the single entry point
both the deterministic route and the AI-facing `story` tool use, mirroring
`investigation.planner.investigate`'s design. Entity text is resolved through Phase
5's real `resolve_player`, never a second resolver."""

import pytest

from ipl_intelligence.story.planner import StoryError, answer_story_request
from ipl_intelligence.story.models import StoryType


def test_comparison_by_id(synthetic_analytics_db):
    story = answer_story_request(StoryType.PLAYER_COMPARISON, synthetic_analytics_db, player_ids=["P1", "P2"], role="batting")
    assert story.story_type == StoryType.PLAYER_COMPARISON


def test_comparison_by_raw_text(synthetic_analytics_db):
    story = answer_story_request(StoryType.PLAYER_COMPARISON, synthetic_analytics_db, players=["Player One", "Player Two"], role="batting")
    assert "Player One" in story.headline


def test_comparison_requires_two_players(synthetic_analytics_db):
    with pytest.raises(StoryError, match="at least 2"):
        answer_story_request(StoryType.PLAYER_COMPARISON, synthetic_analytics_db, players=["Player One"], role="batting")


def test_unresolvable_player_raises(synthetic_analytics_db):
    with pytest.raises(StoryError, match="does not resolve"):
        answer_story_request(StoryType.PLAYER_COMPARISON, synthetic_analytics_db, players=["Player One", "Zzznotreal"], role="batting")


def test_career_by_raw_text(synthetic_analytics_db):
    story = answer_story_request(StoryType.PLAYER_CAREER, synthetic_analytics_db, players=["Player One"], role="batting")
    assert story.story_type == StoryType.PLAYER_CAREER


def test_matchup_by_raw_text(synthetic_analytics_db):
    story = answer_story_request(StoryType.MATCHUP_STORY, synthetic_analytics_db, batter="Player One", bowler="Bowler One")
    assert story.story_type == StoryType.MATCHUP_STORY


def test_match_story_requires_match_id(synthetic_analytics_db):
    with pytest.raises(StoryError, match="requires a match_id"):
        answer_story_request(StoryType.MATCH_STORY, synthetic_analytics_db)


def test_match_story_by_id(match_intelligence_db):
    story = answer_story_request(StoryType.MATCH_STORY, match_intelligence_db, match_id="mi1")
    assert story.story_type == StoryType.MATCH_STORY


def test_leaderboard_requires_metric(synthetic_analytics_db):
    with pytest.raises(StoryError, match="requires a metric"):
        answer_story_request(StoryType.LEADERBOARD_STORY, synthetic_analytics_db)


def test_leaderboard_by_metric(synthetic_analytics_db):
    story = answer_story_request(StoryType.LEADERBOARD_STORY, synthetic_analytics_db, metric="runs", role="batting")
    assert story.story_type == StoryType.LEADERBOARD_STORY


def test_weight_profile_is_applied(synthetic_analytics_db):
    from ipl_intelligence.story.models import WeightProfile

    story = answer_story_request(
        StoryType.PLAYER_COMPARISON, synthetic_analytics_db, players=["Player One", "Player Two"], role="batting",
        weight_profile=WeightProfile(name="p", weights={"runs": 1.0}),
    )
    assert story.weighted_score is not None
