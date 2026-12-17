"""Zero-credit operation: the product must stay fully useful with an AI provider that
is unavailable (OpenAI 429 / insufficient_quota / credit_balance_exhausted), and a
provider failure must never surface as a raw error. The synthetic parts need no
dataset; the real-data parts use the API fixtures' skip-if-absent convention
(tests/unit/conftest.py)."""

import time

import pytest
from fastapi.testclient import TestClient

from ipl_intelligence.ai.agent import Agent
from ipl_intelligence.ai.model import Route
from ipl_intelligence.ai.provider import GuardedProvider, ProviderUnavailableError, describe_provider_error, is_persistent_provider_error
from ipl_intelligence.ai.session import ConversationSession
from ipl_intelligence.api.app import app
from ipl_intelligence.api.dependencies import get_agent, get_connection
from ipl_intelligence.nlu.rules import parse


class OpenAIQuotaError(Exception):
    """Shaped like `openai.RateLimitError` for an account with no credits."""

    body = {"error": {"message": "You have no credits remaining. Add credits at https://platform.openai.com/settings/organization/billing/.",
                      "type": "insufficient_quota", "param": None, "code": "credit_balance_exhausted"}}

    def __str__(self):
        return f"Error code: 429 - {self.body}"


class NoCreditsProvider:
    """Every call fails exactly like the real exhausted OpenAI account; counts calls."""

    def __init__(self):
        self.calls = 0

    def complete(self, **_kwargs):
        self.calls += 1
        raise OpenAIQuotaError()


RAW_LEAKS = ("https://", "Error code", "{'error'", "billing", "Traceback")


def _assert_clean(answer: str):
    for leak in RAW_LEAKS:
        assert leak not in answer, (leak, answer)


# ---------------------------------------------------------------------------
# GuardedProvider (circuit breaker)
# ---------------------------------------------------------------------------


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_breaker_fails_fast_after_a_quota_error_and_recovers_after_cooldown():
    inner, clock = NoCreditsProvider(), FakeClock()
    guarded = GuardedProvider(inner, clock=clock)
    with pytest.raises(OpenAIQuotaError):
        guarded.complete(system="", messages=[], tools=[])
    assert guarded.unavailable_reason == "the AI provider account has no credits left (credit_balance_exhausted)"
    with pytest.raises(ProviderUnavailableError):
        guarded.complete(system="", messages=[], tools=[])
    assert inner.calls == 1  # the second call never reached the provider
    clock.now += GuardedProvider.PERSISTENT_COOLDOWN_SECONDS + 1
    assert guarded.unavailable_reason is None
    with pytest.raises(OpenAIQuotaError):
        guarded.complete(system="", messages=[], tools=[])
    assert inner.calls == 2


def test_transient_errors_get_a_short_cooldown():
    class Flaky:
        def complete(self, **_kw):
            raise type("APIConnectionError", (Exception,), {})("connection reset")

    clock = FakeClock()
    guarded = GuardedProvider(Flaky(), clock=clock)
    with pytest.raises(Exception):
        guarded.complete(system="", messages=[], tools=[])
    assert guarded.unavailable_reason == "the AI provider could not be reached"
    clock.now += GuardedProvider.TRANSIENT_COOLDOWN_SECONDS + 1
    assert guarded.unavailable_reason is None


def test_quota_errors_are_persistent_and_described_cleanly():
    exc = OpenAIQuotaError()
    assert is_persistent_provider_error(exc)
    text = describe_provider_error(exc)
    assert text == "the AI provider account has no credits left (credit_balance_exhausted)"
    _assert_clean(text)
    assert describe_provider_error(ProviderUnavailableError(text)) == text


# ---------------------------------------------------------------------------
# NLU: the reported example is a deterministic leaderboard
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("question", [
    "Best qualified death-over bowlers", "best death bowlers", "best death over bowlers", "Best qualified death bowlers",
])
def test_best_death_bowlers_is_the_qualified_death_economy_leaderboard(question):
    result = parse(question, None)
    assert result.matched_rule == "leaderboard"
    assert (result.query.metric, result.query.phase, result.query.stat_type.value) == ("economy", "death", "bowling")


# ---------------------------------------------------------------------------
# Agent with zero credits (synthetic dataset -- no real data needed)
# ---------------------------------------------------------------------------


def test_ai_needing_question_gets_a_clean_message_and_trips_the_breaker(synthetic_analytics_db):
    inner = NoCreditsProvider()
    agent = Agent(connection=synthetic_analytics_db, provider=GuardedProvider(inner), max_iterations=4)
    first = agent.ask("Explain the vibe of the season")
    assert first.route == Route.BLOCKED and inner.calls == 1
    assert "no credits left" in first.answer and "work without AI" in first.answer
    _assert_clean(first.answer)
    started = time.monotonic()
    second = agent.ask("Explain the vibe of another season")
    assert inner.calls == 1  # breaker: no second 429 round trip
    assert time.monotonic() - started < 1.0
    _assert_clean(second.answer)


def test_no_provider_gives_the_same_clean_message(synthetic_analytics_db):
    response = Agent(connection=synthetic_analytics_db, provider=None, max_iterations=4).ask("Explain the vibe of the season")
    assert response.route == Route.BLOCKED
    assert "no AI provider is configured" in response.answer and "work without AI" in response.answer
    _assert_clean(response.answer)


# ---------------------------------------------------------------------------
# Real data: deterministic questions never touch the provider
# ---------------------------------------------------------------------------

DETERMINISTIC_QUESTIONS = [
    "Best qualified death-over bowlers",
    "Who has the best economy in the death overs?",
    "Virat Kohli batting stats",
    "Compare V Kohli and RG Sharma",
    "Who dismissed RG Sharma most?",
    "Why did RCB lose this match in match 1082591?",
    "Tell me V Kohli's IPL career story",
    "Find successful 180+ chases",
    "successful 180+ chases after 2020",
    "Find matches with a late collapse",
    "centuries in 2016",
]


@pytest.mark.parametrize("question", DETERMINISTIC_QUESTIONS)
def test_deterministic_questions_work_with_zero_credits(api_connection, question):
    inner = NoCreditsProvider()
    response = Agent(connection=api_connection, provider=GuardedProvider(inner), max_iterations=4).ask(question, ConversationSession())
    assert inner.calls == 0, question
    assert response.route in (Route.DETERMINISTIC, Route.CONTEXT), (question, response.answer)


def test_reported_example_returns_the_actual_leaderboard(api_connection):
    inner = NoCreditsProvider()
    response = Agent(connection=api_connection, provider=GuardedProvider(inner), max_iterations=4).ask("Best qualified death-over bowlers")
    result = response.tools_executed[-1].query_result
    assert inner.calls == 0
    assert result.data[0].display_name == "SP Narine"
    assert all(row.meets_qualification for row in result.data)


def test_api_with_exhausted_openai(api_connection):
    """/api/ask, /api/meta and /api/search with the provider in the exact state the
    user hit (429 credit_balance_exhausted)."""
    inner = NoCreditsProvider()
    agent = Agent(connection=api_connection, provider=GuardedProvider(inner), max_iterations=4)
    app.dependency_overrides[get_connection] = lambda: api_connection
    app.dependency_overrides[get_agent] = lambda: agent
    try:
        with TestClient(app) as client:
            ok = client.post("/api/ask", json={"question": "Best qualified death-over bowlers"}).json()
            assert ok["route"] == "deterministic" and ok["metadata"]["ai_used"] is False
            assert client.get("/api/meta").json()["ai_unavailable_reason"] is None  # nothing has failed yet

            needs_ai = client.post("/api/ask", json={"question": "Which bowler has been RG Sharma's biggest headache in the IPL?"}).json()
            _assert_clean(needs_ai["answer"])
            assert "no credits left" in needs_ai["answer"]
            assert client.get("/api/meta").json()["ai_unavailable_reason"].startswith("the AI provider account has no credits left")

            search = client.post("/api/search", json={"question": "kkr games that went right down to the wire"}).json()
            assert search["errors"][0]["code"] == "ai_parser_unavailable"
            _assert_clean(search["errors"][0]["message"])
            deterministic_search = client.post("/api/search", json={"question": "Find close finishes involving kkr since 2018"}).json()
            assert deterministic_search["errors"] == [] and deterministic_search["total_count"] > 0
    finally:
        app.dependency_overrides.clear()
    assert inner.calls == 1  # the breaker absorbed every later AI attempt
