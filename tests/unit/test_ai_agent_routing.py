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
    # Words no lexicon term or dataset entity explains ("tight finishes") -> the AI
    # route, when a provider is usable (a grounded reading would drop them).
    response = agent.ask("Compare Player One and Player Two in tight finishes")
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
    # Asked back (what didn't match, and how players are named) -- still never AI.
    assert response.route == Route.CLARIFY
    assert provider.calls == []
    assert "zzznotarealname" in response.interpretation.needed


def test_entity_ambiguity_stays_deterministic_and_lists_candidates(resolution_db):
    provider = FakeProvider(script=[ProviderResponse(text="should never be reached")])
    agent = Agent(connection=resolution_db, provider=provider, max_iterations=4)
    response = agent.ask("Kohli stats")
    # `resolution_db` has no deliveries, so neither Kohli dominates by appearances:
    # nothing is executed or guessed -- one option per candidate, never AI.
    assert response.route == Route.CLARIFY
    assert provider.calls == []
    assert response.tools_executed == []
    questions = [o.question for o in response.interpretation.options]
    assert any("V Kohli" in q for q in questions) and any("T Kohli" in q for q in questions)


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
    # "at their peaks" is grounded (each player's career story shows the peak
    # seasons) but could mean either player or a plain comparison: asked, not guessed.
    assert response.route == Route.CLARIFY
    assert response.tools_executed == []
    labels = " ".join(o.label for o in response.interpretation.options)
    assert "Player One's batting career story" in labels and "Player Two's batting career story" in labels


def test_malformed_question_with_provider_routes_to_ai(synthetic_analytics_db):
    provider = FakeProvider(script=[ProviderResponse(text="I don't have enough to say for sure.")])
    agent = Agent(connection=synthetic_analytics_db, provider=provider, max_iterations=4)
    response = agent.ask("asdkjf qwerty zzz foo bar baz qux")
    assert response.route == Route.AI
