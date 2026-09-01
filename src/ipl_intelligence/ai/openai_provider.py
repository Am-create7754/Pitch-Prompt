"""A second `AIProvider` implementation, backed by OpenAI's Responses API (the
current-generation API OpenAI recommends for new integrations over the legacy Chat
Completions API -- confirmed via https://developers.openai.com/api/docs/guides/
migrate-to-responses as of this writing). Added so the agent works for a user who has
an OpenAI key but not an Anthropic one -- see docs/DECISIONS.md "Phase 7.1: OpenAI as
a second provider."

The `openai` package is imported lazily, inside `OpenAIProvider.__init__`, for the
same reason as `anthropic_provider.AnthropicProvider`: the deterministic system must
stay fully usable without either optional SDK installed.
"""

from __future__ import annotations

import json

from ipl_intelligence.ai.provider import ProviderMessage, ProviderResponse, TokenUsage, ToolCallRequest, ToolSchema


class OpenAIProvider:
    """`AIProvider` backed by `openai.OpenAI().responses.create`. Construction
    requires the `openai` package to be installed and a real API key -- both checked
    eagerly, matching `AnthropicProvider`'s fail-fast-at-construction behavior."""

    def __init__(self, api_key: str, model: str, max_output_tokens: int = 1024) -> None:
        try:
            import openai
        except ImportError as exc:
            raise RuntimeError(
                "The 'openai' package is not installed. Install it with `pip install -e \".[ai]\"` "
                "to use the AI-enabled agent, or omit --ai to use deterministic mode only."
            ) from exc
        self._client = openai.OpenAI(api_key=api_key)
        self._model = model
        self._max_output_tokens = max_output_tokens

    def complete(
        self, *, system: str, messages: list[ProviderMessage], tools: list[ToolSchema]
    ) -> ProviderResponse:
        input_items = [item for message in messages for item in _to_openai_items(message)]
        response = self._client.responses.create(
            model=self._model,
            instructions=system,
            input=input_items,
            tools=[_to_openai_tool(t) for t in tools] if tools else [],
            max_output_tokens=self._max_output_tokens,
        )
        return _from_openai_response(response)


def _to_openai_tool(tool: ToolSchema) -> dict:
    # The Responses API's tool shape is flat (name/description/parameters directly on
    # the tool object) -- unlike the legacy Chat Completions API, which nests these
    # under a "function" key.
    return {"type": "function", "name": tool.name, "description": tool.description, "parameters": tool.parameters}


def _to_openai_items(message: ProviderMessage) -> list[dict]:
    if message.role == "tool":
        return [{"type": "function_call_output", "call_id": message.tool_call_id, "output": message.content or ""}]
    if message.role == "assistant" and message.tool_calls:
        items = []
        if message.content:
            items.append({"role": "assistant", "content": message.content})
        for call in message.tool_calls:
            items.append({"type": "function_call", "call_id": call.id, "name": call.name, "arguments": json.dumps(call.arguments)})
        return items
    return [{"role": message.role, "content": message.content or ""}]


def _from_openai_response(response) -> ProviderResponse:
    tool_calls: list[ToolCallRequest] = []
    for item in response.output:
        if getattr(item, "type", None) == "function_call":
            raw_arguments = item.arguments
            arguments = json.loads(raw_arguments) if isinstance(raw_arguments, str) else dict(raw_arguments or {})
            tool_calls.append(ToolCallRequest(id=item.call_id, name=item.name, arguments=arguments))
    text = response.output_text or None
    return ProviderResponse(text=text, tool_calls=tuple(tool_calls), usage=_extract_usage(response))


def _extract_usage(response) -> TokenUsage | None:
    """Defensive: the Responses API's `usage` shape has been stable across SDK
    versions, but this must never raise (a token-count miss shouldn't break a real
    answer) -- falls back to `None` (meaning "not reported"), never a fabricated 0."""
    raw = getattr(response, "usage", None)
    if raw is None:
        return None
    input_tokens = getattr(raw, "input_tokens", None)
    output_tokens = getattr(raw, "output_tokens", None)
    if input_tokens is None or output_tokens is None:
        return None
    return TokenUsage(input_tokens=input_tokens, output_tokens=output_tokens)
