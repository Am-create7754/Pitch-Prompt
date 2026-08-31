"""Unit tests for the agent's Phase 9 investigation routing -- a recognized
investigation question routes deterministically (no AI call) via
`investigation.planner.investigate`, the AI tool loop can call the single high-level
`investigate` tool, grounding still catches unsupported numeric claims when the
evidence source is an investigation, ambiguous team focus is surfaced (never guessed),
and match/team context carries across a follow-up -- all without a real network call.
"""

from ipl_intelligence.ai.agent import Agent
from ipl_intelligence.ai.fake_provider import FakeProvider
from ipl_intelligence.ai.model import Route
from ipl_intelligence.ai.provider import ProviderResponse, ToolCallRequest
from ipl_intelligence.ai.session import ConversationSession


def test_why_did_home_lose_is_deterministic(match_intelligence_db):
    provider = FakeProvider(script=[ProviderResponse(text="should never be reached")])
    agent = Agent(connection=match_intelligence_db, provider=provider, max_iterations=4)
    response = agent.ask("Why did Home lose match mi1?")
    assert response.route == Route.DETERMINISTIC
    assert provider.calls == []
    assert response.investigation is not None
    assert response.investigation.investigation_type.value == "loss_analysis"
    assert response.investigation.team_focus == "Home"
    assert response.tools_executed[0].tool == "investigate"
    assert response.tools_executed[0].ok is True


def test_deterministic_investigation_works_with_no_provider_at_all(match_intelligence_db):
    """The no-key requirement: deterministic investigations must not require any AI
    provider to be configured."""
    agent = Agent(connection=match_intelligence_db, provider=None, max_iterations=4)
    response = agent.ask("What changed the match in match mi1?")
    assert response.route == Route.DETERMINISTIC
    assert response.investigation is not None
    assert response.investigation.investigation_type.value == "turning_point_analysis"


def test_loss_analysis_rejects_the_actual_winner_at_agent_level(match_intelligence_db):
    """Away actually won the chase -- the agent must relay the honest correction, not
    a fabricated loss narrative, even when the question is phrased as a loss question."""
    agent = Agent(connection=match_intelligence_db, provider=None, max_iterations=4)
    response = agent.ask("Why did Away lose match mi1?")
    assert response.route == Route.DETERMINISTIC
    assert "did not lose" in response.answer
    assert "won" in response.answer


def test_unknown_match_id_is_handled_gracefully(match_intelligence_db):
    agent = Agent(connection=match_intelligence_db, provider=None, max_iterations=4)
    response = agent.ask("Explain the match in match zzz-does-not-exist")
    assert response.route == Route.BLOCKED
    assert "could not be answered" in response.answer


def test_ambiguous_team_focus_is_surfaced_not_guessed(match_intelligence_db):
    match_intelligence_db.execute("INSERT INTO teams VALUES ('rcb_old', 'Royal Challengers Bangalore')")
    match_intelligence_db.execute("INSERT INTO teams VALUES ('rcb_new', 'Royal Challengers Bengaluru')")
    agent = Agent(connection=match_intelligence_db, provider=None, max_iterations=4)
    response = agent.ask("Why did RCB lose match mi1?")
    assert response.route == Route.BLOCKED
    assert "ambiguous" in response.answer.lower()


def test_no_match_context_asks_for_clarification(match_intelligence_db):
    """A bare investigative question with no match_id AND no prior session context
    must ask which match, never guess."""
    agent = Agent(connection=match_intelligence_db, provider=None, max_iterations=4)
    response = agent.ask("Why did they lose?")
    assert response.route == Route.BLOCKED
    assert "which match" in response.answer.lower()


def test_followup_reuses_match_context_from_a_prior_investigation(match_intelligence_db):
    agent = Agent(connection=match_intelligence_db, provider=None, max_iterations=4)
    session = ConversationSession()

    first = agent.ask("Explain the match in match mi1", session)
    assert first.route == Route.DETERMINISTIC
    assert session.last_match_id == "mi1"

    second = agent.ask("Where did Home lose control?", session)
    assert second.route == Route.DETERMINISTIC
    assert second.investigation is not None
    assert second.investigation.match_id == "mi1"
    assert second.investigation.investigation_type.value == "collapse_analysis"
    assert second.investigation.team_focus == "Home"


def test_followup_reuses_match_context_from_a_prior_match_intelligence_question(match_intelligence_db):
    """Match context set by a Phase 8 match_intelligence question is equally valid
    context for a Phase 9 investigation follow-up -- both routes call
    `session.record_match_context`."""
    agent = Agent(connection=match_intelligence_db, provider=None, max_iterations=4)
    session = ConversationSession()

    first = agent.ask("What happened in match mi1?", session)
    assert first.route == Route.DETERMINISTIC
    assert session.last_match_id == "mi1"

    second = agent.ask("What changed the match?", session)
    assert second.route == Route.DETERMINISTIC
    assert second.investigation.match_id == "mi1"


def test_ai_route_can_call_investigate_tool(match_intelligence_db):
    script = [
        ProviderResponse(
            tool_calls=(ToolCallRequest(id="1", name="investigate", arguments={"match_id": "mi1", "investigation_type": "chase_analysis"}),)
        ),
        ProviderResponse(text="Away successfully chased the target, based on the investigate result."),
    ]
    agent = Agent(connection=match_intelligence_db, provider=FakeProvider(script), max_iterations=4)
    response = agent.ask("Tell me an interesting analytical story about how the chase in match mi1 succeeded")
    assert response.route == Route.AI
    assert response.tools_executed[0].tool == "investigate"
    assert response.tools_executed[0].ok is True
    assert response.investigation is not None
    assert response.investigation.investigation_type.value == "chase_analysis"
    assert response.warnings == []


def test_ai_route_grounding_flags_unsupported_number_from_investigation_evidence(match_intelligence_db):
    script = [
        ProviderResponse(
            tool_calls=(ToolCallRequest(id="1", name="investigate", arguments={"match_id": "mi1", "investigation_type": "loss_analysis"}),)
        ),
        ProviderResponse(text="Home actually lost by a margin of 99999 runs, an all-time record."),
    ]
    agent = Agent(connection=match_intelligence_db, provider=FakeProvider(script), max_iterations=4)
    response = agent.ask("Give me a dramatic explanation of why Home lost match mi1")
    assert response.route == Route.AI
    assert any("99999" in w for w in response.warnings)


def test_ai_route_investigation_sets_session_match_context(match_intelligence_db):
    script = [
        ProviderResponse(
            tool_calls=(ToolCallRequest(id="1", name="investigate", arguments={"match_id": "mi1", "investigation_type": "match_explanation"}),)
        ),
        ProviderResponse(text="Away won based on the investigate result."),
    ]
    session = ConversationSession()
    agent = Agent(connection=match_intelligence_db, provider=FakeProvider(script), max_iterations=4)
    agent.ask("Explain match mi1 to me like an analyst, considering everything that happened", session)
    assert session.last_match_id == "mi1"
