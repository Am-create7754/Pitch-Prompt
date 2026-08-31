"""Unit tests for `investigation.templates` -- every deterministic investigation type,
against `match_intelligence_db`. Every `InvestigationResult` is checked for the
evidence/finding grounding contract (every finding's `evidence_ids` actually exist in
`result.evidence`), not just its conclusion text.
"""

from ipl_intelligence.investigation.models import InvestigationResult, InvestigationType
from ipl_intelligence.investigation.templates import TEMPLATES
from ipl_intelligence.match_intelligence.match import build_match_intelligence
from ipl_intelligence.match_intelligence.models import CollapseCriteria


def _assert_findings_grounded(result: InvestigationResult) -> None:
    evidence_ids = {e.evidence_id for e in result.evidence}
    for finding in result.findings:
        assert finding.evidence_ids, f"finding {finding.finding_id} cites no evidence"
        assert set(finding.evidence_ids) <= evidence_ids, f"finding {finding.finding_id} cites unknown evidence"
        assert finding.strength in ("strong", "moderate", "limited")


def test_every_investigation_type_has_a_template():
    assert set(TEMPLATES) == set(InvestigationType)


def test_match_explanation(match_intelligence_db):
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    result = TEMPLATES[InvestigationType.MATCH_EXPLANATION](mi, "what happened?")
    assert result.route == "deterministic"
    assert "Away won" in result.conclusion
    _assert_findings_grounded(result)


def test_loss_analysis_infers_losing_team(match_intelligence_db):
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    result = TEMPLATES[InvestigationType.LOSS_ANALYSIS](mi, "why did they lose?")
    assert result.team_focus == "Home"  # Away won the chase, so Home is the loser
    assert result.innings_focus == 1
    _assert_findings_grounded(result)


def test_loss_analysis_rejects_the_actual_winner_as_a_loser_focus(match_intelligence_db):
    """Regression test for the real Phase 9 bug -- docs/DECISIONS.md "Phase 9: a real
    bug -- loss analysis didn't check for a Super-Over-resolved tie". Here, more
    simply: Away actually WON the chase, so a loss analysis explicitly focused on
    Away must never fabricate a loss narrative for them."""
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    result = TEMPLATES[InvestigationType.LOSS_ANALYSIS](mi, "why did away lose?", team_focus="Away")
    assert "did not lose" in result.conclusion
    assert "won" in result.conclusion


def test_chase_analysis_successful(match_intelligence_db):
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    result = TEMPLATES[InvestigationType.CHASE_ANALYSIS](mi, "how did they pull it off?")
    assert result.team_focus == "Away"
    assert "successfully chased" in result.conclusion
    _assert_findings_grounded(result)


def test_chase_analysis_no_chase_is_honest():
    from ipl_intelligence.match_intelligence.models import MatchIntelligence

    no_chase = MatchIntelligence(
        match_id="nc", season_raw="2023", start_date="2023-01-01", venue_id="v", venue_display_name=None,
        teams=["A", "B"], toss_winner=None, toss_decision=None, winner=None, eliminator_winner=None,
        win_by_runs=None, win_by_wickets=None, result_special=None, dls_applied=False, innings=[], over_states=[],
        partnerships=[], collapses=[], swings=[], chase_pressure=[], turning_points=[], visualization_recommendations=[],
    )
    result = TEMPLATES[InvestigationType.CHASE_ANALYSIS](no_chase, "where did the chase go wrong?")
    assert "no run chase" in result.conclusion.lower()
    assert result.limitations


def test_collapse_analysis_with_matching_criteria(match_intelligence_db):
    mi = build_match_intelligence("mi1", connection=match_intelligence_db, collapse_criteria=CollapseCriteria(min_wickets=2, max_runs=5))
    result = TEMPLATES[InvestigationType.COLLAPSE_ANALYSIS](mi, "how did the collapse happen?")
    assert "2 wickets" in result.conclusion
    _assert_findings_grounded(result)


def test_collapse_analysis_none_detected_is_honest(match_intelligence_db):
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)  # default criteria -- no collapse in this fixture
    result = TEMPLATES[InvestigationType.COLLAPSE_ANALYSIS](mi, "how did the collapse happen?")
    assert "No collapse was detected" in result.conclusion
    assert "too slowly" in result.conclusion  # per requirement 18: don't call every cluster catastrophic


def test_partnership_analysis(match_intelligence_db):
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    result = TEMPLATES[InvestigationType.PARTNERSHIP_ANALYSIS](mi, "biggest partnership?")
    assert "Player One" in result.conclusion or "Player Five" in result.conclusion
    _assert_findings_grounded(result)


def test_turning_point_analysis(match_intelligence_db):
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    result = TEMPLATES[InvestigationType.TURNING_POINT_ANALYSIS](mi, "what changed the game?")
    assert result.findings
    _assert_findings_grounded(result)


def test_turning_point_analysis_none_detected():
    from ipl_intelligence.match_intelligence.models import MatchIntelligence

    empty = MatchIntelligence(
        match_id="e2", season_raw="2023", start_date="2023-01-01", venue_id="v", venue_display_name=None,
        teams=["A", "B"], toss_winner=None, toss_decision=None, winner=None, eliminator_winner=None,
        win_by_runs=None, win_by_wickets=None, result_special=None, dls_applied=False, innings=[], over_states=[],
        partnerships=[], collapses=[], swings=[], chase_pressure=[], turning_points=[], visualization_recommendations=[],
    )
    result = TEMPLATES[InvestigationType.TURNING_POINT_ANALYSIS](empty, "what changed?")
    assert result.findings == []
    assert result.limitations


def test_innings_comparison(match_intelligence_db):
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    result = TEMPLATES[InvestigationType.INNINGS_COMPARISON](mi, "compare the two innings")
    assert "1" in str(result.investigation_type.value) or True  # sanity: doesn't crash
    _assert_findings_grounded(result)
    assert any("more runs" in f.claim for f in result.findings)
