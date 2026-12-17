"""Gemini provider (`ai.gemini_provider.GeminiProvider`) and its configuration --
exercised through a fake client, so no SDK, key or network is needed. Pins: the
request shape sent to `models.generate_content` (tools as JSON-Schema function
declarations, SDK auto-calling disabled), tool calls and text parsed back, thought
signatures handed back on the next turn, parallel tool results grouped, usage, clean
error descriptions, provider selection, `.env` loading, and that a provider which
can't start never takes the deterministic engine down."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest

from ipl_intelligence.ai import config
from ipl_intelligence.ai.gemini_provider import GeminiProvider
from ipl_intelligence.ai.provider import (
    ProviderMessage,
    ProviderUnavailableError,
    ToolCallRequest,
    ToolSchema,
    UnavailableProvider,
    describe_provider_error,
    is_persistent_provider_error,
)

TOOL = ToolSchema(
    name="build_cricket_query",
    description="Build a structured query.",
    parameters={"type": "object", "properties": {"target": {"type": "string"}}, "$defs": {}, "required": ["target"]},
)


class FakeModels:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def generate_content(self, *, model, contents, config):
        self.calls.append({"model": model, "contents": contents, "config": config})
        return self.responses.pop(0)


def _client(*responses):
    return NS(models=FakeModels(responses))


def _response(*parts, usage=None):
    return NS(candidates=[NS(content=NS(parts=list(parts)))], usage_metadata=usage)


def test_request_shape_and_tool_call_round_trip_with_thought_signature():
    client = _client(
        _response(
            NS(thought=True, text="thinking...", function_call=None),
            NS(text=None, function_call=NS(name="build_cricket_query", args={"target": "match"}, id=None), thought_signature=b"sig-1"),
            usage=NS(prompt_token_count=120, candidates_token_count=30, thoughts_token_count=12),
        ),
        _response(NS(text="Done.", function_call=None)),
    )
    provider = GeminiProvider(api_key=None, model="gemini-3.8-flash", client=client)

    first = provider.complete(system="SYS", messages=[ProviderMessage(role="user", content="180+ chases")], tools=[TOOL])
    call = client.models.calls[0]
    assert call["model"] == "gemini-3.8-flash"
    assert call["contents"] == [{"role": "user", "parts": [{"text": "180+ chases"}]}]
    assert call["config"]["system_instruction"] == "SYS"
    assert call["config"]["automatic_function_calling"] == {"disable": True}  # the agent runs tools, not the SDK
    assert call["config"]["tools"] == [{"function_declarations": [{"name": "build_cricket_query", "description": "Build a structured query.", "parameters_json_schema": TOOL.parameters}]}]
    assert first.text is None  # the thought part is never surfaced as the answer
    assert len(first.tool_calls) == 1 and first.tool_calls[0].name == "build_cricket_query"
    assert first.tool_calls[0].arguments == {"target": "match"}
    assert first.usage.input_tokens == 120 and first.usage.output_tokens == 42  # thinking billed as output

    tc = first.tool_calls[0]
    provider.complete(
        system="SYS",
        messages=[
            ProviderMessage(role="user", content="180+ chases"),
            ProviderMessage(role="assistant", tool_calls=(tc,)),
            ProviderMessage(role="tool", content="3 rows", tool_call_id=tc.id, tool_name=tc.name),
        ],
        tools=[TOOL],
    )
    contents = client.models.calls[1]["contents"]
    model_part = contents[1]["parts"][0]
    assert contents[1]["role"] == "model"
    assert model_part["thought_signature"] == b"sig-1"  # handed back unchanged
    assert "id" not in model_part["function_call"]  # Gemini gave no id -> none invented on the wire
    assert contents[2] == {"role": "user", "parts": [{"function_response": {"name": "build_cricket_query", "response": {"result": "3 rows"}}}]}


def test_parallel_tool_results_share_one_turn_and_keep_gemini_ids():
    client = _client(_response(NS(text="ok", function_call=None)))
    provider = GeminiProvider(api_key=None, model="m", client=client)
    provider._remember("a", "id-a", None)
    provider._remember("b", "id-b", None)
    provider.complete(
        system="S",
        messages=[
            ProviderMessage(role="assistant", tool_calls=(ToolCallRequest("id-a", "a", {}), ToolCallRequest("id-b", "b", {}))),
            ProviderMessage(role="tool", content="A", tool_call_id="id-a", tool_name="a"),
            ProviderMessage(role="tool", content="B", tool_call_id="id-b", tool_name="b"),
        ],
        tools=[],
    )
    contents = client.models.calls[0]["contents"]
    assert "tools" not in client.models.calls[0]["config"]
    assert len(contents) == 2 and [p["function_response"]["id"] for p in contents[1]["parts"]] == ["id-a", "id-b"]


def test_plain_text_answer_and_missing_usage():
    provider = GeminiProvider(api_key=None, model="m", client=_client(_response(NS(text="Kohli ", function_call=None), NS(text="leads.", function_call=None))))
    out = provider.complete(system="S", messages=[ProviderMessage(role="user", content="q")], tools=[])
    assert out.text == "Kohli leads." and out.tool_calls == () and out.usage is None


def test_construction_needs_a_key():
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY is not set"):
        GeminiProvider(api_key=None, model="m")


class _GenaiError(Exception):
    def __init__(self, code, status, message):
        super().__init__(f"{code} {status}. {message}")
        self.code = code
        self.status = status


@pytest.mark.parametrize(
    ("exc", "reason", "persistent"),
    [
        (_GenaiError(400, "INVALID_ARGUMENT", "API key not valid. Please pass a valid API key."), "rejected the API key", True),
        (_GenaiError(429, "RESOURCE_EXHAUSTED", "You exceeded your current quota."), "free-tier quota", False),
        (_GenaiError(404, "NOT_FOUND", "models/gemini-9 is not found"), "model isn't available", True),
        (_GenaiError(503, "UNAVAILABLE", "This model is currently experiencing high demand."), "temporarily overloaded", False),
    ],
)
def test_gemini_errors_are_described_cleanly(exc, reason, persistent):
    text = describe_provider_error(exc)
    assert reason in text and "Please pass" not in text and "exceeded" not in text  # never the raw message
    assert is_persistent_provider_error(exc) is persistent


def test_provider_selection(monkeypatch):
    for var in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "IPL_AI_PROVIDER", "IPL_AI_MODEL"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    assert config.resolve_provider_choice() == "gemini"  # the only key -> used automatically
    monkeypatch.setenv("OPENAI_API_KEY", "y")
    assert config.resolve_provider_choice() == "openai"  # existing default unchanged
    monkeypatch.setenv("IPL_AI_PROVIDER", "gemini")
    assert config.resolve_provider_choice() == "gemini"  # explicit switch
    assert config.get_gemini_model() == config.DEFAULT_GEMINI_MODEL
    monkeypatch.setenv("IPL_AI_MODEL", "gemini-3.5-flash")
    assert config.get_gemini_model() == "gemini-3.5-flash"


def test_env_file_loader(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text(
        '# comment\nGEMINI_API_KEY="k-123"\nexport IPL_AI_PROVIDER=gemini\nOPENAI_API_KEY=from-file\nIPL_AI_MODEL=\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("OPENAI_API_KEY", "real-env")
    # setenv-then-delenv makes monkeypatch record each variable's ORIGINAL state, so
    # whatever load_env_file writes directly into os.environ is undone at teardown.
    for var in ("GEMINI_API_KEY", "IPL_AI_PROVIDER", "IPL_AI_MODEL", "IPL_DOTENV"):
        monkeypatch.setenv(var, "placeholder")
        monkeypatch.delenv(var)
    loaded = config.load_env_file(env)
    assert sorted(loaded) == ["GEMINI_API_KEY", "IPL_AI_PROVIDER"]  # names only; empty value skipped
    import os

    assert os.environ["GEMINI_API_KEY"] == "k-123" and os.environ["IPL_AI_PROVIDER"] == "gemini"
    assert os.environ["OPENAI_API_KEY"] == "real-env"  # a real environment variable always wins
    monkeypatch.setenv("IPL_DOTENV", "0")
    monkeypatch.delenv("GEMINI_API_KEY")
    assert config.load_env_file(env) == [] and "GEMINI_API_KEY" not in os.environ


def test_a_provider_that_cannot_start_keeps_deterministic_answers_working(monkeypatch, api_connection):
    from ipl_intelligence.ai.agent import create_agent
    from ipl_intelligence.ai.session import ConversationSession

    monkeypatch.setenv("IPL_AI_PROVIDER", "gemini")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    agent = create_agent(api_connection, use_ai=True)  # must not raise
    assert isinstance(agent.provider, UnavailableProvider)
    assert "GEMINI_API_KEY is not set" in agent.provider.unavailable_reason
    with pytest.raises(ProviderUnavailableError):
        agent.provider.complete(system="s", messages=[], tools=[])
    answer = agent.ask("V Kohli batting stats", ConversationSession())
    assert answer.route.value == "deterministic" and "9336" in answer.answer
