"""Unit tests for the AI tool-orchestration loop -- bounded multi-tool sequences,
the hard iteration limit, the grounding/hallucination-boundary heuristic, and
session-local conversation-context follow-ups. All via `FakeProvider` (no network).
"""

import pytest

from ipl_intelligence.ai.agent import Agent
from ipl_intelligence.ai.fake_provider import FakeProvider
from ipl_intelligence.ai.model import Route
from ipl_intelligence.ai.provider import ProviderResponse, ToolCallRequest
from ipl_intelligence.ai.session import ConversationSession


def test_multi_tool_bounded_sequence(synthetic_analytics_db):
    script = [
        ProviderResponse(tool_calls=(ToolCallRequest(id="1", name="player_stats", arguments={"player": "Player One", "stat_type": "batting"}),)),
        ProviderResponse(tool_calls=(ToolCallRequest(id="2", name="player_stats", arguments={"player": "Player Two", "stat_type": "batting"}),)),
        ProviderResponse(text="Player One scored more than Player Two based on both tool results."),
    ]
    provider = FakeProvider(script)
    agent = Agent(connection=synthetic_analytics_db, provider=provider, max_iterations=4)
    response = agent.ask("Compare Player One and Player Two in tight finishes")
    assert response.route == Route.AI
    assert response.iterations == 3
    assert [t.tool for t in response.tools_executed] == ["player_stats", "player_stats"]
    assert all(t.ok for t in response.tools_executed)


def test_iteration_limit_stops_safely(synthetic_analytics_db):
    """A provider that never stops asking for tools must not loop forever -- the
    agent stops at `max_iterations` and returns whatever evidence it gathered."""
    endless = [
        ProviderResponse(tool_calls=(ToolCallRequest(id=str(i), name="player_stats", arguments={"player": "Player One", "stat_type": "batting"}),))
        for i in range(20)
    ]
    provider = FakeProvider(endless)
    agent = Agent(connection=synthetic_analytics_db, provider=provider, max_iterations=3)
    response = agent.ask("some open-ended question needing endless tools")
    assert response.iterations == 3
    assert len(response.tools_executed) == 3
    assert "reasoning limit" in response.answer.lower()
    assert any("iteration limit" in w for w in response.warnings)


def test_grounding_flags_a_number_not_in_any_tool_result(synthetic_analytics_db):
    script = [
        ProviderResponse(tool_calls=(ToolCallRequest(id="1", name="player_stats", arguments={"player": "Player One", "stat_type": "batting"}),)),
        ProviderResponse(text="Player One's real total is 11 runs, but he also once scored 99999 in a legendary over."),
    ]
    provider = FakeProvider(script)
    agent = Agent(connection=synthetic_analytics_db, provider=provider, max_iterations=4)
    response = agent.ask("tell me something impressive about Player One")
    assert any("99999" in w for w in response.warnings)


def test_grounding_flags_final_answer_with_zero_tool_calls(synthetic_analytics_db):
    provider = FakeProvider([ProviderResponse(text="Player One has scored 12345 career runs.")])
    agent = Agent(connection=synthetic_analytics_db, provider=provider, max_iterations=4)
    response = agent.ask("some complex free-form question with no clean parse")
    assert response.tools_executed == []
    assert any("no tool was called" in w for w in response.warnings)


def test_conversation_followup_reuses_last_resolved_entities(synthetic_analytics_db):
    agent = Agent(connection=synthetic_analytics_db, provider=None, max_iterations=4)
    session = ConversationSession()

    first = agent.ask("Player One vs Bowler One", session)
    assert first.route == Route.DETERMINISTIC
    assert session.last_query is not None

    second = agent.ask("what about in the death overs?", session)
    assert second.route == Route.CONTEXT
    assert second.tools_executed[0].query_result.canonical_query.batter_id is not None
    assert second.tools_executed[0].query_result.canonical_query.phase == "death"


def test_followup_does_not_hijack_a_fresh_unrelated_question(synthetic_analytics_db):
    agent = Agent(connection=synthetic_analytics_db, provider=None, max_iterations=4)
    session = ConversationSession()
    agent.ask("Player One vs Bowler One", session)

    fresh = agent.ask("Player Two stats", session)
    assert fresh.route == Route.DETERMINISTIC
    assert fresh.tools_executed[0].query_result.data.display_name == "Player Two"


class _RaisingProvider:
    """A provider whose `complete()` always raises -- simulates a real provider-level
    failure (rate limit, auth error, network issue) without needing real network
    access. Confirmed against a real OpenAI account with no remaining credits, which
    raised `openai.RateLimitError` from inside `provider.complete()` -- this is the
    regression test for the agent handling that gracefully instead of crashing."""

    def complete(self, *, system, messages, tools):
        raise RuntimeError("insufficient_quota: no credits remaining")


def test_provider_call_failure_is_relayed_not_raised(synthetic_analytics_db):
    agent = Agent(connection=synthetic_analytics_db, provider=_RaisingProvider(), max_iterations=4)
    response = agent.ask("Compare Player One and Player Two in tight finishes")
    assert response.route == Route.BLOCKED
    assert "insufficient_quota" in response.answer
    assert "AI provider call failed" in response.warnings


class _OpenAIStyleQuotaError(Exception):
    """Shaped like `openai.RateLimitError`: a `.body` dict with the provider's full
    error, including an account billing URL that must never reach the user."""

    body = {"error": {"message": "You have no credits remaining. Add credits at https://platform.openai.com/settings/organization/billing/.",
                      "type": "insufficient_quota", "code": "credit_balance_exhausted"}}

    def __str__(self):
        return f"Error code: 429 - {self.body}"


class _QuotaProvider:
    def complete(self, *, system, messages, tools):
        raise _OpenAIStyleQuotaError()


def test_provider_error_is_explained_without_leaking_the_raw_response(synthetic_analytics_db):
    """Regression for the Ask page showing the raw `{'error': {...}}` dict and billing URL."""
    response = Agent(connection=synthetic_analytics_db, provider=_QuotaProvider(), max_iterations=4).ask(
        "Compare Player One and Player Two in tight finishes"
    )
    assert response.route == Route.BLOCKED
    assert "no credits left (credit_balance_exhausted)" in response.answer
    assert "https://" not in response.answer and "{" not in response.answer and "Error code: 429" not in response.answer
    assert "work without AI" in response.answer


@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (RuntimeError("invalid_api_key: Incorrect API key provided: sk-abc***"), "rejected the API key (invalid_api_key)"),
        (type("RateLimitError", (Exception,), {})("slow down"), "rate limit was reached"),
        (type("APIConnectionError", (Exception,), {})("connect failed to 10.0.0.1"), "could not be reached"),
        (ValueError("something odd with request id req_123"), "the AI provider call failed (ValueError)"),
    ],
)
def test_describe_provider_error(exc, expected):
    from ipl_intelligence.ai.provider import describe_provider_error

    text = describe_provider_error(exc)
    assert expected in text
    assert "sk-abc" not in text and "10.0.0.1" not in text and "req_123" not in text
