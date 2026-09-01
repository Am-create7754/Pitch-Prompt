"""Unit tests for Phase 9's `nlu` extension -- the "investigation" family
(`rules._try_investigation`) that recognizes why/how/what-changed questions and routes
them to `investigation.planner.investigate` without needing the AI provider.

`match_id` is optional throughout this family (unlike Phase 8's match_intelligence
family) -- a bare investigative question relies on the agent filling in
`session.last_match_id`; `nlu` itself never touches session state. `parse(text, None)`
is safe here because no investigation pattern consults the connection (only
`_try_vs_clause`, in the generic pipeline, does that -- never reached once the
investigation family matches).
"""

from ipl_intelligence.investigation.models import InvestigationType
from ipl_intelligence.nlu.model import ParseStatus
from ipl_intelligence.nlu.rules import parse


def test_why_did_team_lose_with_match_id():
    result = parse("Why did RCB lose match mi1?", None)
    assert result.status == ParseStatus.PARSED
    assert result.matched_rule == "investigation"
    req = result.investigation_request
    assert req.investigation_type == InvestigationType.LOSS_ANALYSIS
    assert req.team_focus == "rcb"
    assert req.match_id == "mi1"
    assert result.query is None
    assert result.match_intelligence_request is None


def test_why_did_team_lose_this_match_no_match_id():
    result = parse("Why did RCB lose this match?", None)
    assert result.status == ParseStatus.PARSED
    req = result.investigation_request
    assert req.investigation_type == InvestigationType.LOSS_ANALYSIS
    assert req.team_focus == "rcb"
    assert req.match_id is None


def test_why_did_team_lose_this_match_combined_with_an_explicit_match_id():
    """Phase 12 regression: found via a real browser session -- "this match" wording
    combined with an explicit "in match ID" suffix (a natural way to ask the question
    while also naming the match) used to fall through to UNSUPPORTED entirely, since
    the original regex only recognized "this match" OR "match ID" as mutually
    exclusive alternatives, never combined. See docs/DECISIONS.md "Phase 12"."""
    result = parse("Why did RCB lose this match in match 1082591?", None)
    assert result.status == ParseStatus.PARSED
    req = result.investigation_request
    assert req.investigation_type == InvestigationType.LOSS_ANALYSIS
    assert req.team_focus == "rcb"
    assert req.match_id == "1082591"


def test_why_did_they_lose_pseudo_team_is_none():
    """"they" is a pronoun, not a real team reference -- must not be captured as
    team_focus, relying on the agent's session context instead."""
    result = parse("Why did they lose?", None)
    assert result.status == ParseStatus.PARSED
    req = result.investigation_request
    assert req.investigation_type == InvestigationType.LOSS_ANALYSIS
    assert req.team_focus is None


def test_where_did_the_chase_go_wrong_optional_match_id():
    result = parse("Where did the chase go wrong?", None)
    assert result.status == ParseStatus.PARSED
    req = result.investigation_request
    assert req.investigation_type == InvestigationType.CHASE_ANALYSIS
    assert req.match_id is None


def test_where_did_the_chase_go_wrong_with_match_id():
    result = parse("Where did the chase go wrong in match mi1?", None)
    req = result.investigation_request
    assert req.investigation_type == InvestigationType.CHASE_ANALYSIS
    assert req.match_id == "mi1"


def test_how_did_team_pull_off_the_chase():
    result = parse("How did Mumbai Indians successfully pull off this chase?", None)
    req = result.investigation_request
    assert req.investigation_type == InvestigationType.CHASE_ANALYSIS
    assert req.team_focus == "mumbai indians"


def test_why_was_the_chase_successful():
    result = parse("Why was this chase successful?", None)
    assert result.investigation_request.investigation_type == InvestigationType.CHASE_ANALYSIS


def test_why_did_the_chase_fail():
    result = parse("Why did the chase fail for match mi1?", None)
    req = result.investigation_request
    assert req.investigation_type == InvestigationType.CHASE_ANALYSIS
    assert req.match_id == "mi1"


def test_how_did_the_collapse_happen():
    result = parse("How did the batting collapse happen?", None)
    assert result.investigation_request.investigation_type == InvestigationType.COLLAPSE_ANALYSIS


def test_did_they_collapse_or_score_too_slowly():
    result = parse("Did they collapse or simply score too slowly?", None)
    assert result.investigation_request.investigation_type == InvestigationType.COLLAPSE_ANALYSIS


def test_when_did_the_batting_side_lose_control():
    result = parse("When did the batting side lose control?", None)
    assert result.investigation_request.investigation_type == InvestigationType.COLLAPSE_ANALYSIS


def test_where_did_team_lose_control():
    result = parse("Where did CSK lose control in match mi1?", None)
    req = result.investigation_request
    assert req.investigation_type == InvestigationType.COLLAPSE_ANALYSIS
    assert req.team_focus == "csk"
    assert req.match_id == "mi1"


def test_which_partnership_had_the_biggest_impact():
    result = parse("Which partnership had the biggest impact?", None)
    assert result.investigation_request.investigation_type == InvestigationType.PARTNERSHIP_ANALYSIS


def test_which_partnership_changed_the_match():
    result = parse("Which partnership changed the match?", None)
    assert result.investigation_request.investigation_type == InvestigationType.PARTNERSHIP_ANALYSIS


def test_biggest_partnership_bare():
    result = parse("Biggest partnership in match mi1", None)
    req = result.investigation_request
    assert req.investigation_type == InvestigationType.PARTNERSHIP_ANALYSIS
    assert req.match_id == "mi1"


def test_what_changed_the_match():
    result = parse("What changed the match?", None)
    assert result.investigation_request.investigation_type == InvestigationType.TURNING_POINT_ANALYSIS


def test_what_were_the_most_important_moments():
    result = parse("What were the most important moments?", None)
    assert result.investigation_request.investigation_type == InvestigationType.TURNING_POINT_ANALYSIS


def test_what_was_the_turning_point_of_the_match():
    result = parse("What was the turning point of the match?", None)
    assert result.investigation_request.investigation_type == InvestigationType.TURNING_POINT_ANALYSIS


def test_which_overs_hurt_the_batting_side_most():
    result = parse("Which overs hurt the batting side most?", None)
    assert result.investigation_request.investigation_type == InvestigationType.TURNING_POINT_ANALYSIS


def test_how_did_the_bowling_side_pull_the_match_back():
    result = parse("How did the bowling side pull the match back?", None)
    assert result.investigation_request.investigation_type == InvestigationType.TURNING_POINT_ANALYSIS


def test_compare_the_two_innings():
    result = parse("Compare the two innings and explain the difference.", None)
    assert result.investigation_request.investigation_type == InvestigationType.INNINGS_COMPARISON


def test_compare_the_two_innings_bare():
    result = parse("Compare the two innings", None)
    assert result.investigation_request.investigation_type == InvestigationType.INNINGS_COMPARISON


def test_explain_this_match_like_a_cricket_analyst():
    result = parse("Explain this match like a cricket analyst.", None)
    assert result.investigation_request.investigation_type == InvestigationType.MATCH_EXPLANATION


def test_explain_the_match_with_match_id():
    result = parse("Explain the match in match mi1", None)
    req = result.investigation_request
    assert req.investigation_type == InvestigationType.MATCH_EXPLANATION
    assert req.match_id == "mi1"


def test_what_happened_after_the_powerplay():
    result = parse("What happened after the powerplay?", None)
    assert result.investigation_request.investigation_type == InvestigationType.MATCH_EXPLANATION


def test_show_evidence_falls_through_not_recognized():
    """"Show evidence for your conclusion" is a follow-up instruction, not a fresh
    investigation question -- it's not part of this family's pattern set and must not
    be misrouted; it falls through to the normal pipeline."""
    result = parse("Show evidence for your conclusion", None)
    assert result.investigation_request is None


# ---------------------------------------------------------------------------
# Hinglish -- the small, fixed set from the brief.
# ---------------------------------------------------------------------------


def test_hinglish_ye_match_kyu_haari():
    result = parse("RCB ye match kyu haari?", None)
    assert result.status == ParseStatus.PARSED
    req = result.investigation_request
    assert req.investigation_type == InvestigationType.LOSS_ANALYSIS
    assert req.team_focus == "rcb"


def test_hinglish_chase_kaha_kharab_hui():
    result = parse("Chase kaha kharab hui?", None)
    assert result.investigation_request.investigation_type == InvestigationType.CHASE_ANALYSIS


def test_hinglish_match_ka_turning_point_kya_tha():
    result = parse("Match ka turning point kya tha?", None)
    assert result.investigation_request.investigation_type == InvestigationType.TURNING_POINT_ANALYSIS


def test_hinglish_team_ka_collapse_kaha_hua():
    result = parse("RCB ka collapse kaha hua?", None)
    req = result.investigation_request
    assert req.investigation_type == InvestigationType.COLLAPSE_ANALYSIS
    assert req.team_focus == "rcb"


# ---------------------------------------------------------------------------
# extracted / matched_rule bookkeeping
# ---------------------------------------------------------------------------


def test_extracted_omits_none_fields():
    result = parse("What changed the match?", None)
    assert result.extracted == {"investigation_type": "turning_point_analysis"}


def test_extracted_includes_team_and_match_id_when_present():
    result = parse("Why did RCB lose match mi1?", None)
    assert result.extracted == {
        "match_id": "mi1",
        "investigation_type": "loss_analysis",
        "team_focus": "rcb",
    }
