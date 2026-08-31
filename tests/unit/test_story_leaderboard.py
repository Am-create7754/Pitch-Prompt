"""Unit tests for `story.leaderboard_story.build_leaderboard_story` (this phase's
requirement 36 -- explain the leaderboard, don't just restate it)."""

from ipl_intelligence.story.claims import validate_story_claims
from ipl_intelligence.story.leaderboard_story import build_leaderboard_story
from ipl_intelligence.story.models import StoryType


def test_unmet_qualification_is_honest(synthetic_analytics_db):
    from ipl_intelligence.analytics.qualification import Qualification

    story = build_leaderboard_story(
        "strike_rate", "batting", "q", synthetic_analytics_db, qualification=Qualification(min_balls_faced=100000),
    )
    assert "No player meets the qualification" in story.conclusion
    assert story.limitations


def test_leaderboard_story_basic(synthetic_analytics_db):
    story = build_leaderboard_story("runs", "batting", "q", synthetic_analytics_db)
    assert story.story_type == StoryType.LEADERBOARD_STORY
    assert "Player One" in story.conclusion  # the fixture's dominant batter


def test_claims_grounded(synthetic_analytics_db):
    story = build_leaderboard_story("runs", "batting", "q", synthetic_analytics_db)
    warnings = validate_story_claims(story.claims, story.evidence)
    assert warnings == []
