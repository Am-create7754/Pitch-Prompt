"""Unit tests for Phase 8's small `nlu` extension -- the "match_intelligence" family
(`rules._try_match_intelligence`) that routes match-id questions straight to
`ai.match_tools` without needing the AI provider."""

from ipl_intelligence.nlu.model import ParseStatus
from ipl_intelligence.nlu.rules import parse


def test_what_happened_in_match():
    result = parse("What happened in match mi1?", None)
    assert result.status == ParseStatus.PARSED
    assert result.matched_rule == "match_intelligence"
    assert result.match_intelligence_request.match_id == "mi1"
    assert result.match_intelligence_request.capability == "inspect"
    assert result.query is None


def test_show_biggest_partnership_in_match():
    result = parse("Show the biggest partnership in match mi1", None)
    assert result.status == ParseStatus.PARSED
    assert result.match_intelligence_request.capability == "partnerships"
    assert result.match_intelligence_request.match_id == "mi1"


def test_were_there_any_collapses():
    result = parse("Were there any collapses in match mi1?", None)
    assert result.status == ParseStatus.PARSED
    assert result.match_intelligence_request.capability == "turning_points"


def test_show_match_progression():
    result = parse("Show the match progression for match mi1", None)
    assert result.status == ParseStatus.PARSED
    assert result.match_intelligence_request.capability == "inspect"


def test_bare_question_with_no_match_id_falls_through():
    """No match_id is given -- must never guess which match; falls through to the
    normal pipeline (MALFORMED here, absent any other recognizable pattern). Note
    "Where did the chase go wrong?" itself is now recognized by Phase 9's
    investigation family instead (with `match_id=None`, relying on session context)
    -- see tests/unit/test_nlu_investigation.py -- so a genuinely unmatched phrase is
    used here instead."""
    result = parse("Inspect this match somehow please", None)
    assert result.match_intelligence_request is None
    assert result.investigation_request is None
    assert result.status == ParseStatus.MALFORMED
