"""Unit tests for Phase 10's `nlu` extension -- the "story" family
(`rules._try_story`) that recognizes story-flavored comparison/career/matchup/match/
leaderboard questions and routes them to `story.planner.answer_story_request`
without needing the AI provider. Critically, a PLAIN "compare X and Y" (no
story-flavored keyword) must still fall through to Phase 6's existing `_try_compare`
family, unchanged -- see rules.py's "story" family docstring."""

from ipl_intelligence.nlu.model import ParseStatus
from ipl_intelligence.nlu.rules import parse
from ipl_intelligence.story.models import AnswerDepth, StoryType


def test_plain_compare_is_not_intercepted_by_the_story_family():
    result = parse("Compare Kohli and Rohit", None)
    assert result.status == ParseStatus.PARSED
    assert result.matched_rule == "compare"
    assert result.story_request is None
    assert result.query is not None


def test_compare_deeply_routes_to_story():
    result = parse("Compare Kohli and Rohit deeply and prove your conclusions.", None)
    assert result.status == ParseStatus.PARSED
    assert result.matched_rule == "story"
    req = result.story_request
    assert req.story_type == StoryType.PLAYER_COMPARISON
    assert req.depth == AnswerDepth.DEEP_DIVE
    assert req.players == ["kohli", "rohit"]
    assert result.query is None


def test_compare_in_detail_routes_to_story():
    result = parse("Compare Virat Kohli and RG Sharma in detail", None)
    req = result.story_request
    assert req.story_type == StoryType.PLAYER_COMPARISON
    assert req.depth == AnswerDepth.DEEP_DIVE
    assert req.players == ["virat kohli", "rg sharma"]


def test_full_comparison_of_routes_to_story():
    result = parse("Full comparison of Kohli and Rohit", None)
    assert result.story_request.story_type == StoryType.PLAYER_COMPARISON
    assert result.story_request.depth == AnswerDepth.DEEP_DIVE


def test_who_is_better_routes_to_story_analysis_depth():
    result = parse("Who is better, Dhoni or Pollard?", None)
    req = result.story_request
    assert req.story_type == StoryType.PLAYER_COMPARISON
    assert req.depth == AnswerDepth.ANALYSIS
    assert req.players == ["dhoni", "pollard"]


def test_career_story_tell_me_phrasing():
    result = parse("Tell me Kohli's IPL career story", None)
    req = result.story_request
    assert req.story_type == StoryType.PLAYER_CAREER
    assert req.players == ["kohli"]


def test_career_story_possessive_phrasing():
    result = parse("Kohli's career story", None)
    assert result.story_request.story_type == StoryType.PLAYER_CAREER


def test_when_was_at_his_best_routes_to_career():
    result = parse("When was Gayle at his best?", None)
    assert result.story_request.story_type == StoryType.PLAYER_CAREER
    assert result.story_request.players == ["gayle"]


def test_matchup_story_phrasing():
    result = parse("Matchup story Kohli vs Bumrah", None)
    req = result.story_request
    assert req.story_type == StoryType.MATCHUP_STORY
    assert req.batter == "kohli"
    assert req.bowler == "bumrah"


def test_prove_struggles_against_phrasing():
    result = parse("Prove Kohli struggles against Bumrah", None)
    req = result.story_request
    assert req.story_type == StoryType.MATCHUP_STORY
    assert req.batter == "kohli"
    assert req.bowler == "bumrah"


def test_tell_me_the_story_of_this_match():
    result = parse("Tell me the story of this match", None)
    req = result.story_request
    assert req.story_type == StoryType.MATCH_STORY
    assert req.match_id is None


def test_story_of_match_with_match_id():
    result = parse("Story of this match in match 1082591", None)
    req = result.story_request
    assert req.story_type == StoryType.MATCH_STORY
    assert req.match_id == "1082591"


def test_deep_analysis_of_the_match():
    result = parse("Give me a deep analysis of this match", None)
    req = result.story_request
    assert req.story_type == StoryType.MATCH_STORY
    assert req.depth == AnswerDepth.DEEP_DIVE


def test_explain_the_leaderboard():
    result = parse("Explain the strike rate leaderboard", None)
    req = result.story_request
    assert req.story_type == StoryType.LEADERBOARD_STORY
    assert req.metric == "strike_rate"


def test_extracted_bookkeeping():
    result = parse("Who is better, Dhoni or Pollard?", None)
    assert result.extracted["story_type"] == "player_comparison"
    assert result.extracted["depth"] == "analysis"
