"""Golden/reference validation for Phase 9 (`investigation`) against several real IPL
matches from the local dataset, chosen to cover distinct scenarios (this phase's
requirement 35): a failed chase with a major, independently-documented collapse, a
high-scoring successful chase, a DLS-shortened chase, a genuinely close match (the
2017 final, decided by 1 run), and a Super-Over-resolved tie (the real case that
originally exposed the `eliminator_winner` bug -- see docs/DECISIONS.md). Same
skip-if-absent pattern as every other golden test file.

Assertions check STRUCTURE and grounding (every finding cites real evidence, every
evidence value traces to `match_intelligence`) plus a small number of real,
independently-verifiable facts (scores, winners, wicket counts already pinned by
`tests/golden/test_match_intelligence_reference.py`) -- never exact prose, per this
phase's "do not hardcode famous-match narratives" requirement.
"""

from pathlib import Path

import duckdb
import pytest

from ipl_intelligence.ai.agent import Agent
from ipl_intelligence.ai.fake_provider import FakeProvider
from ipl_intelligence.ai.model import Route
from ipl_intelligence.ai.provider import ProviderResponse, ToolCallRequest
from ipl_intelligence.ai.session import ConversationSession
from ipl_intelligence.investigation.models import InvestigationResult, InvestigationType
from ipl_intelligence.investigation.planner import investigate
from ipl_intelligence.investigation.templates import TEMPLATES
from ipl_intelligence.match_intelligence.match import build_match_intelligence
from ipl_intelligence.match_intelligence.models import CollapseCriteria

DB_PATH = Path("data/processed/ipl.duckdb")

pytestmark = pytest.mark.skipif(
    not DB_PATH.exists()
    or not duckdb.connect(str(DB_PATH), read_only=True).execute(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = 'deliveries_resolved'"
    ).fetchone()[0],
    reason="Real processed + analytics-built dataset not present locally -- run "
    "`python -m ipl_intelligence.ingestion --download`, `python -m ipl_intelligence.rules`, "
    "then `python -m ipl_intelligence.analytics build` first.",
)


@pytest.fixture(scope="module")
def con():
    connection = duckdb.connect(str(DB_PATH), read_only=True)
    yield connection
    connection.close()


def _assert_grounded(result: InvestigationResult) -> None:
    evidence_ids = {e.evidence_id for e in result.evidence}
    for finding in result.findings:
        assert finding.evidence_ids
        assert set(finding.evidence_ids) <= evidence_ids
        assert finding.strength in ("strong", "moderate", "limited")
    # No fabricated visualization dimensions (CLAUDE.md rule 16) and no fake
    # win-probability-shaped numbers anywhere in the conclusion (rule 17).
    assert "win probability" not in result.conclusion.lower()
    assert "%" not in result.conclusion


# 1. Failed chase + major collapse -- SRH 207/4 vs RCB, RCB collapse from 154/5 to 172
# all out, independently pinned by tests/golden/test_match_intelligence_reference.py.
def test_failed_chase_loss_analysis(con):
    result = investigate("1082591", InvestigationType.LOSS_ANALYSIS, con)
    assert result.team_focus == "Royal Challengers Bangalore"
    assert result.route == "deterministic"
    _assert_grounded(result)
    # Never asserts unsupported causality/counterfactuals -- just that the honest,
    # measurable conclusion doesn't invent a "if only" claim.
    assert "if " not in result.conclusion.lower()


def test_failed_chase_rejects_the_actual_winner(con):
    """Regression coverage against real data for the eliminator_winner-style bug class
    -- an explicit team_focus equal to the real winner must never get a loss
    narrative, even for a plain (non-tie) result."""
    result = investigate("1082591", InvestigationType.LOSS_ANALYSIS, con, team_focus_text="Sunrisers Hyderabad")
    assert "did not lose" in result.conclusion
    assert "Sunrisers Hyderabad" in result.conclusion


def test_batting_collapse_matches_independently_verified_numbers(con):
    mi = build_match_intelligence("1082591", connection=con, collapse_criteria=CollapseCriteria(min_wickets=5, max_runs=20))
    result = TEMPLATES[InvestigationType.COLLAPSE_ANALYSIS](mi, "how did the collapse happen?", team_focus=None, innings_focus=None)
    _assert_grounded(result)
    assert "5 wickets" in result.conclusion
    # The collapse evidence must carry the same real numbers already pinned by the
    # Phase 8 golden test (start_score=154, end_score=172).
    collapse_evidence = next(e for e in result.evidence if e.evidence_type == "COLLAPSE")
    assert collapse_evidence.values["start_score"] == 154
    assert collapse_evidence.values["end_score"] == 172


def test_biggest_partnership_investigation_traces_to_real_partnerships(con):
    mi = build_match_intelligence("1082591", connection=con)
    result = TEMPLATES[InvestigationType.PARTNERSHIP_ANALYSIS](mi, "biggest partnership?", team_focus=None, innings_focus=None)
    _assert_grounded(result)
    from ipl_intelligence.investigation.rankings import biggest_partnership

    real_biggest = biggest_partnership(mi)
    assert str(real_biggest.runs) in result.conclusion


# 2. High-scoring successful chase (265 chased) -- also pinned in Phase 8's golden file.
def test_successful_high_scoring_chase(con):
    result = investigate("1529278", InvestigationType.CHASE_ANALYSIS, con)
    assert result.route == "deterministic"
    _assert_grounded(result)
    assert "successfully chased" in result.conclusion


def test_successful_chase_never_fabricates_a_win_probability(con):
    """CLAUDE.md rule 17 / this phase's "no fake win probability" requirement, checked
    directly against a real close-margin chase evidence set."""
    result = investigate("1529278", InvestigationType.MATCH_EXPLANATION, con)
    for evidence in result.evidence:
        assert "probability" not in evidence.evidence_type.lower()
        assert "probability" not in str(evidence.values).lower()


# 3. DLS-shortened chase -- target correctly reconstructed as 48 off 36 balls (pinned
# in Phase 8's golden file), so the chase investigation's evidence must reflect the
# REVISED target, never the original one.
def test_dls_shortened_chase_uses_the_revised_target(con):
    result = investigate("1082648", InvestigationType.CHASE_ANALYSIS, con)
    _assert_grounded(result)
    assert "48" in result.conclusion or any("48" in str(e.values) for e in result.evidence)


# 4. A genuinely close match -- 2017 final, Mumbai Indians beat Rising Pune Supergiant
# by 1 run. A real, dramatic required-rate/turning-point case without needing to
# assert any hardcoded narrative sentence.
def test_close_match_turning_points_are_grounded(con):
    result = investigate("1082650", InvestigationType.TURNING_POINT_ANALYSIS, con)
    _assert_grounded(result)
    assert result.findings  # a 1-run finish must surface at least one candidate


def test_close_match_failed_chase_loss_analysis(con):
    result = investigate("1082650", InvestigationType.LOSS_ANALYSIS, con, team_focus_text="Rising Pune Supergiant")
    assert result.team_focus == "Rising Pune Supergiant"
    _assert_grounded(result)


# 5. Super-Over-resolved tie -- Gujarat Lions vs Mumbai Indians, Mumbai Indians won the
# Super Over. This is the exact real match that originally exposed the eliminator_winner
# bug (docs/DECISIONS.md "Phase 9: a real bug -- loss analysis didn't check for a
# Super-Over-resolved tie").
def test_super_over_tie_rejects_the_eliminator_winner_as_a_loser(con):
    result = investigate("1082625", InvestigationType.LOSS_ANALYSIS, con, team_focus_text="Mumbai Indians")
    assert "did not lose" in result.conclusion
    assert "Super Over" in result.conclusion


def test_super_over_tie_produces_a_real_loss_analysis_for_the_actual_loser(con):
    result = investigate("1082625", InvestigationType.LOSS_ANALYSIS, con, team_focus_text="Gujarat Lions")
    assert result.team_focus == "Gujarat Lions"
    assert "did not lose" not in result.conclusion
    _assert_grounded(result)


def test_super_over_tie_match_explanation_mentions_the_super_over(con):
    result = investigate("1082625", InvestigationType.MATCH_EXPLANATION, con)
    assert "Super Over" in result.conclusion
    assert "Mumbai Indians" in result.conclusion


# 6. Innings comparison -- measurable phase differences, not just restated totals.
def test_innings_comparison_is_measurable(con):
    result = investigate("1082591", InvestigationType.INNINGS_COMPARISON, con)
    _assert_grounded(result)
    assert any(f.evidence_ids for f in result.findings)


# 7. End-to-end through the real Agent (not just the planner directly) -- proves the
# agent layer doesn't alter any statistical result, matching the existing Phase 7/8
# golden pattern.
def test_agent_deterministic_investigation_matches_direct_planner_call(con):
    agent = Agent(connection=con, provider=None, max_iterations=4)
    response = agent.ask("Why did Royal Challengers Bangalore lose match 1082591?")
    assert response.route == Route.DETERMINISTIC
    direct = investigate("1082591", InvestigationType.LOSS_ANALYSIS, con, team_focus_text="Royal Challengers Bangalore")
    assert response.investigation.conclusion == direct.conclusion
    assert len(response.investigation.evidence) == len(direct.evidence)


def test_agent_followup_context_across_a_real_investigation(con):
    agent = Agent(connection=con, provider=None, max_iterations=4)
    session = ConversationSession()
    first = agent.ask("Explain this match like a cricket analyst in match 1082591.", session)
    assert first.route == Route.DETERMINISTIC
    assert session.last_match_id == "1082591"

    second = agent.ask("Where did Royal Challengers Bangalore lose control?", session)
    assert second.route == Route.DETERMINISTIC
    assert second.investigation.match_id == "1082591"
    assert second.investigation.investigation_type == InvestigationType.COLLAPSE_ANALYSIS


# 8. Minimal real-data AI-assisted validation, via `FakeProvider` calling the real
# `investigate` tool against real data (no live API key required or used -- this
# phase's explicit allowance, matching the existing Phase 7 golden pattern exactly).
def test_ai_assisted_investigation_against_real_data_is_grounded(con):
    script = [
        ProviderResponse(
            tool_calls=(ToolCallRequest(id="1", name="investigate", arguments={"match_id": "1082591", "investigation_type": "collapse_analysis"}),)
        ),
        ProviderResponse(
            text="RCB's middle-order collapsed from 154 for 5 to 172 all out, losing 5 wickets for 18 runs, based on the investigate result."
        ),
    ]
    agent = Agent(connection=con, provider=FakeProvider(script), max_iterations=4)
    response = agent.ask("Walk me through how RCB's innings fell apart in match 1082591")
    assert response.route == Route.AI
    assert response.tools_executed[0].ok is True
    assert response.warnings == []
