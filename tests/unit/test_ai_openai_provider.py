"""Unit tests for `ai.openai_provider` -- message/tool translation to and from the
OpenAI Responses API shape. No real network call: `OpenAIProvider._client` is
replaced with a stub after construction, so `openai.OpenAI(api_key=...)` still runs
(proving construction itself doesn't need network access) but `.responses.create` is
never actually invoked over the network.
"""

import json
from types import SimpleNamespace

from ipl_intelligence.ai.openai_provider import OpenAIProvider, _from_openai_response, _to_openai_items, _to_openai_tool
from ipl_intelligence.ai.provider import ProviderMessage, ToolCallRequest, ToolSchema


def _function_call_item(call_id: str, name: str, arguments: dict):
    return SimpleNamespace(type="function_call", call_id=call_id, name=name, arguments=json.dumps(arguments))


def test_to_openai_tool_shape_is_flat():
    schema = ToolSchema(name="player_stats", description="desc", parameters={"type": "object", "properties": {}})
    tool = _to_openai_tool(schema)
    assert tool == {"type": "function", "name": "player_stats", "description": "desc", "parameters": {"type": "object", "properties": {}}}


def test_to_openai_items_user_message():
    items = _to_openai_items(ProviderMessage(role="user", content="Kohli vs Rabada"))
    assert items == [{"role": "user", "content": "Kohli vs Rabada"}]


def test_to_openai_items_assistant_with_tool_calls():
    call = ToolCallRequest(id="call_1", name="player_stats", arguments={"player": "V Kohli", "stat_type": "batting"})
    items = _to_openai_items(ProviderMessage(role="assistant", content="Let me check.", tool_calls=(call,)))
    assert items[0] == {"role": "assistant", "content": "Let me check."}
    assert items[1]["type"] == "function_call"
    assert items[1]["call_id"] == "call_1"
    assert items[1]["name"] == "player_stats"
    assert json.loads(items[1]["arguments"]) == {"player": "V Kohli", "stat_type": "batting"}


def test_to_openai_items_tool_result():
    items = _to_openai_items(ProviderMessage(role="tool", tool_call_id="call_1", tool_name="player_stats", content="9336 runs"))
    assert items == [{"type": "function_call_output", "call_id": "call_1", "output": "9336 runs"}]


def test_from_openai_response_extracts_tool_calls():
    response = SimpleNamespace(
        output=[_function_call_item("call_1", "player_stats", {"player": "V Kohli", "stat_type": "batting"})],
        output_text="",
    )
    result = _from_openai_response(response)
    assert result.tool_calls == (ToolCallRequest(id="call_1", name="player_stats", arguments={"player": "V Kohli", "stat_type": "batting"}),)


def test_from_openai_response_extracts_final_text():
    response = SimpleNamespace(output=[], output_text="Kohli has scored 9336 runs.")
    result = _from_openai_response(response)
    assert result.text == "Kohli has scored 9336 runs."
    assert result.tool_calls == ()


def test_openai_provider_complete_round_trip_without_network():
    provider = OpenAIProvider(api_key="sk-fake-test-key", model="gpt-5.6")

    captured = {}

    class _StubResponses:
        def create(self, **kwargs):
            captured.update(kwargs)
            return SimpleNamespace(output=[], output_text="Final answer.")

    provider._client = SimpleNamespace(responses=_StubResponses())

    result = provider.complete(
        system="You are the IPL Intelligence Agent.",
        messages=[ProviderMessage(role="user", content="Kohli stats")],
        tools=[ToolSchema(name="player_stats", description="d", parameters={"type": "object", "properties": {}})],
    )
    assert result.text == "Final answer."
    assert captured["model"] == "gpt-5.6"
    assert captured["instructions"] == "You are the IPL Intelligence Agent."
    assert captured["input"] == [{"role": "user", "content": "Kohli stats"}]
    assert captured["tools"][0]["name"] == "player_stats"
