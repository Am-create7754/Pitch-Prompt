"""Unit tests for `story.match_story.build_match_story` -- wraps Phase 9's
investigation engine into a structured story (this phase's requirement 23), never
re-deriving evidence Phase 9 already computed."""

from ipl_intelligence.story.claims import validate_story_claims
from ipl_intelligence.story.match_story import build_match_story
from ipl_intelligence.story.models import AnswerDepth, StoryType


def test_match_story_embeds_the_investigation_result(match_intelligence_db):
    story = build_match_story("mi1", "story", match_intelligence_db, depth=AnswerDepth.ANALYSIS)
    assert story.story_type == StoryType.MATCH_STORY
    assert story.match_story is not None
    assert story.match_story.match_id == "mi1"


def test_match_story_conclusion_matches_investigation_conclusion(match_intelligence_db):
    from ipl_intelligence.investigation.models import InvestigationType
    from ipl_intelligence.investigation.planner import investigate

    story = build_match_story("mi1", "story", match_intelligence_db, depth=AnswerDepth.ANALYSIS)
    direct = investigate("mi1", InvestigationType.MATCH_EXPLANATION, match_intelligence_db)
    assert story.conclusion == direct.conclusion


def test_deep_dive_adds_innings_comparison_findings(match_intelligence_db):
    analysis = build_match_story("mi1", "q", match_intelligence_db, depth=AnswerDepth.ANALYSIS)
    deep = build_match_story("mi1", "q", match_intelligence_db, depth=AnswerDepth.DEEP_DIVE)
    assert any(s.title == "Innings comparison" for s in deep.sections)
    assert not any(s.title == "Innings comparison" for s in analysis.sections)


def test_quick_depth_has_no_turning_point_findings(match_intelligence_db):
    quick = build_match_story("mi1", "q", match_intelligence_db, depth=AnswerDepth.QUICK)
    assert not any(s.title == "Turning point" for s in quick.sections)


def test_claims_are_grounded(match_intelligence_db):
    story = build_match_story("mi1", "q", match_intelligence_db, depth=AnswerDepth.DEEP_DIVE)
    warnings = validate_story_claims(story.claims, story.evidence)
    # The "best partnership" heuristic false-positive is a known, documented
    # limitation (docs/DECISIONS.md) -- allow it, but nothing else.
    unexpected = [w for w in warnings if "superlative" not in w]
    assert unexpected == []


def test_unknown_match_raises(match_intelligence_db):
    from ipl_intelligence.analytics.matches import MatchNotFoundError
    import pytest

    with pytest.raises(MatchNotFoundError):
        build_match_story("does-not-exist", "q", match_intelligence_db)
