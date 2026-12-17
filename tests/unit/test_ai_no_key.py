"""Unit tests for Phase 7's no-key behavior -- the deterministic system (and the
agent's deterministic/context/blocked routes) must work with zero AI configuration,
never crash, and never silently fall back to an unconfigured client. Also covers
provider selection between Anthropic and OpenAI (`config.resolve_provider_choice`).

Every test that needs a clean slate explicitly clears all three relevant env vars
(`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `IPL_AI_PROVIDER`) rather than assuming
neither is set -- a real development environment may well have one configured (e.g.
for a user who only has OpenAI access), and these tests must pass either way.
"""

import pytest

from ipl_intelligence.ai import config
from ipl_intelligence.ai.agent import Agent, create_agent
from ipl_intelligence.ai.model import Route


@pytest.fixture
def no_ai_env(monkeypatch):
    """Clears every provider-selection env var so a test starts from a known "nothing
    configured" state, regardless of what's actually set in the real environment."""
    monkeypatch.delenv(config.API_KEY_ENV_VAR, raising=False)
    monkeypatch.delenv(config.OPENAI_API_KEY_ENV_VAR, raising=False)
    monkeypatch.delenv(config.GEMINI_API_KEY_ENV_VAR, raising=False)
    monkeypatch.delenv(config.PROVIDER_ENV_VAR, raising=False)


def test_ai_configured_false_without_api_key(no_ai_env):
    assert config.ai_configured() is False
    assert config.get_api_key() is None
    assert config.openai_configured() is False
    assert config.any_provider_configured() is False
    assert config.resolve_provider_choice() is None


def test_ai_configured_true_with_anthropic_key(no_ai_env, monkeypatch):
    monkeypatch.setenv(config.API_KEY_ENV_VAR, "sk-fake-test-key")
    assert config.ai_configured() is True
    assert config.get_api_key() == "sk-fake-test-key"
    assert config.resolve_provider_choice() == "anthropic"


def test_openai_configured_true_with_openai_key_only(no_ai_env, monkeypatch):
    """The user's actual scenario: no Anthropic access, only an OpenAI key -- the
    agent must pick OpenAI automatically, with zero extra configuration."""
    monkeypatch.setenv(config.OPENAI_API_KEY_ENV_VAR, "sk-fake-openai-key")
    assert config.ai_configured() is False  # still no Anthropic key
    assert config.openai_configured() is True
    assert config.any_provider_configured() is True
    assert config.resolve_provider_choice() == "openai"


def test_openai_preferred_when_both_keys_present(no_ai_env, monkeypatch):
    """As of Phase 9, OpenAI is the project's default/preferred provider -- see
    docs/DECISIONS.md "Phase 9: OpenAI as the default provider"."""
    monkeypatch.setenv(config.API_KEY_ENV_VAR, "sk-fake-anthropic-key")
    monkeypatch.setenv(config.OPENAI_API_KEY_ENV_VAR, "sk-fake-openai-key")
    assert config.resolve_provider_choice() == "openai"


def test_anthropic_still_used_when_only_anthropic_key_present(no_ai_env, monkeypatch):
    monkeypatch.setenv(config.API_KEY_ENV_VAR, "sk-fake-anthropic-key")
    assert config.resolve_provider_choice() == "anthropic"


def test_explicit_provider_override(no_ai_env, monkeypatch):
    monkeypatch.setenv(config.API_KEY_ENV_VAR, "sk-fake-anthropic-key")
    monkeypatch.setenv(config.OPENAI_API_KEY_ENV_VAR, "sk-fake-openai-key")
    monkeypatch.setenv(config.PROVIDER_ENV_VAR, "openai")
    assert config.resolve_provider_choice() == "openai"


def test_create_agent_without_any_key_has_no_provider(no_ai_env, synthetic_analytics_db):
    agent = create_agent(synthetic_analytics_db, use_ai=True)
    assert agent.provider is None


def test_create_agent_with_openai_key_only_constructs_openai_provider(no_ai_env, monkeypatch, synthetic_analytics_db):
    monkeypatch.setenv(config.OPENAI_API_KEY_ENV_VAR, "sk-fake-openai-key")
    agent = create_agent(synthetic_analytics_db, use_ai=True)
    # wrapped in the credit/outage circuit breaker (ai.provider.GuardedProvider)
    assert type(agent.provider).__name__ == "GuardedProvider"
    assert type(agent.provider.inner).__name__ == "OpenAIProvider"


def test_create_agent_use_ai_false_never_constructs_a_provider(no_ai_env, monkeypatch, synthetic_analytics_db):
    monkeypatch.setenv(config.API_KEY_ENV_VAR, "sk-fake-test-key")
    agent = create_agent(synthetic_analytics_db, use_ai=False)
    assert agent.provider is None


def test_deterministic_questions_work_with_no_provider(synthetic_analytics_db):
    agent = Agent(connection=synthetic_analytics_db, provider=None, max_iterations=4)
    response = agent.ask("Player One stats")
    assert response.route == Route.DETERMINISTIC
    assert "Player One" in response.answer


def test_ai_needing_question_with_no_provider_explains_rather_than_crashes(synthetic_analytics_db):
    agent = Agent(connection=synthetic_analytics_db, provider=None, max_iterations=4)
    response = agent.ask("Compare Player One and Player Two at their peaks")
    assert response.route == Route.CLARIFY  # grounded options, asked back -- never a crash
    assert response.answer  # a real, non-empty explanation, not an exception


def test_get_max_iterations_default_and_override(monkeypatch):
    monkeypatch.delenv(config.MAX_ITERATIONS_ENV_VAR, raising=False)
    assert config.get_max_iterations() == config.DEFAULT_MAX_ITERATIONS
    monkeypatch.setenv(config.MAX_ITERATIONS_ENV_VAR, "2")
    assert config.get_max_iterations() == 2
    monkeypatch.setenv(config.MAX_ITERATIONS_ENV_VAR, "not-a-number")
    assert config.get_max_iterations() == config.DEFAULT_MAX_ITERATIONS
