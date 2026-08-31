"""Unit tests for `ipl_intelligence.ai.agent.Agent` routing -- deterministic-first
behavior, and that ambiguity/unsupported cases never reach the AI provider (this
phase's "respect Phase 5/6 ambiguity contracts" / "AI must not bypass deterministic
capability boundaries" requirements). Uses `synthetic_analytics_db` (has full
deliveries so deterministic execution actually succeeds) and `resolution_db` (for
entity-ambiguity-only scenarios) plus `FakeProvider` for the no-network AI path.
"""

from ipl_intelligence.ai.agent import Agent
from ipl_intelligence.ai.fake_provider import FakeProvider
from ipl_intelligence.ai.model import Route
from ipl_intelligence.ai.provider import ProviderResponse, ToolCallRequest
from ipl_intelligence.ai.session import ConversationSession
from ipl_intelligence.query_engine.model import QueryErrorCode, QueryStatus


def test_simple_deterministic_question_never_calls_ai(synthetic_analytics_db):
    provider = FakeProvider(script=[ProviderResponse(text="should never be reached")])
    agent = Agent(connection=synthetic_analytics_db, provider=provider, max_iterations=4)
    response = agent.ask("Player One stats")
    assert response.route == Route.DETERMINISTIC
    assert provider.calls == []
    assert "Player One" in response.answer


def test_complex_question_invokes_ai_path(synthetic_analytics_db):
    provider = FakeProvider(script=[ProviderResponse(text="Here is a synthesized answer.")])
    agent = Agent(connection=synthetic_analytics_db, provider=provider, max_iterations=4)
    response = agent.ask("Compare Player One and Player Two at their peaks")
    assert response.route == Route.AI
    assert len(provider.calls) == 1
    assert response.answer == "Here is a synthesized answer."


def test_unsupported_concept_never_reaches_ai(synthetic_analytics_db):
    provider = FakeProvider(script=[ProviderResponse(text="should never be reached")])
    agent = Agent(connection=synthetic_analytics_db, provider=provider, max_iterations=4)
    response = agent.ask("Who is the most clutch IPL player ever?")
    assert response.route == Route.BLOCKED
    assert provider.calls == []
    assert "clutch" in response.answer


def test_ambiguous_intent_never_reaches_ai(resolution_db):
    provider = FakeProvider(script=[ProviderResponse(text="should never be reached")])
    agent = Agent(connection=resolution_db, provider=provider, max_iterations=4)
    response = agent.ask("MS Dhoni vs Zzznotarealname")
    assert response.route == Route.BLOCKED
    assert provider.calls == []


def test_entity_ambiguity_stays_deterministic_and_lists_candidates(resolution_db):
    provider = FakeProvider(script=[ProviderResponse(text="should never be reached")])
    agent = Agent(connection=resolution_db, provider=provider, max_iterations=4)
    response = agent.ask("Kohli stats")
    assert response.route == Route.DETERMINISTIC
    assert provider.calls == []
    assert response.tools_executed[0].query_result.error.code == QueryErrorCode.AMBIGUOUS_PLAYER
    assert "V Kohli" in response.answer and "T Kohli" in response.answer


def test_zero_result_operation_is_not_treated_as_an_error(synthetic_analytics_db):
    agent = Agent(connection=synthetic_analytics_db, provider=None, max_iterations=4)
    response = agent.ask("Player One innings above 100000")
    assert response.route == Route.DETERMINISTIC
    assert response.tools_executed[0].query_result.status == QueryStatus.SUCCESS
    assert response.tools_executed[0].query_result.data == []
    assert "No matching records" in response.answer


def test_no_provider_configured_blocks_ai_needing_question_without_crashing(synthetic_analytics_db):
    agent = Agent(connection=synthetic_analytics_db, provider=None, max_iterations=4)
    response = agent.ask("Compare Player One and Player Two at their peaks")
    assert response.route == Route.BLOCKED
    assert "no ai provider" in " ".join(response.warnings).lower() or "AI" in response.answer


def test_malformed_question_with_provider_routes_to_ai(synthetic_analytics_db):
    provider = FakeProvider(script=[ProviderResponse(text="I don't have enough to say for sure.")])
    agent = Agent(connection=synthetic_analytics_db, provider=provider, max_iterations=4)
    response = agent.ask("asdkjf qwerty zzz foo bar baz qux")
    assert response.route == Route.AI
