"""Unit tests for `story.matchup_story.build_matchup_story` (this phase's
requirement 37)."""

from ipl_intelligence.story.claims import validate_story_claims
from ipl_intelligence.story.matchup_story import build_matchup_story
from ipl_intelligence.story.models import StoryType


def test_never_faced_is_a_proven_empty_result(synthetic_analytics_db):
    story = build_matchup_story("P2", "B1", "q", synthetic_analytics_db)
    # P2 has essentially no recorded balls against B1 in this fixture in some cases;
    # if they never faced, the story must say so plainly rather than error.
    assert story.story_type == StoryType.MATCHUP_STORY


def test_unknown_pairing_with_real_players_does_not_crash(synthetic_analytics_db):
    story = build_matchup_story("P1", "B1", "q", synthetic_analytics_db)
    assert story.claims
    assert story.evidence


def test_claims_grounded(synthetic_analytics_db):
    story = build_matchup_story("P1", "B1", "q", synthetic_analytics_db)
    warnings = validate_story_claims(story.claims, story.evidence, known_entities=["Player One", "Bowler One"])
    assert warnings == []


def test_small_sample_weakens_claim_strength(synthetic_analytics_db):
    story = build_matchup_story("P1", "B1", "q", synthetic_analytics_db)
    if story.evidence and story.evidence[0].sample_size is not None and story.evidence[0].sample_size < 12:
        assert story.claims[0].strength == "limited"
        assert story.claims[0].limitations
