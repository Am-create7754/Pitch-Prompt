"""The real `AIProvider` implementation, backed by Anthropic's Messages API.

The `anthropic` package is imported lazily, inside `AnthropicProvider.__init__`, not
at module import time -- so `ipl_intelligence.ai` stays importable (and the
deterministic Phase 6 CLI/tests stay fully usable) on a machine that never installed
the optional `ai` extra (`pip install -e ".[ai]"`) and never configured an API key.
See docs/DECISIONS.md "Phase 7: anthropic SDK is an optional dependency."
"""

from __future__ import annotations

from ipl_intelligence.ai.provider import ProviderMessage, ProviderResponse, TokenUsage, ToolCallRequest, ToolSchema


class AnthropicProvider:
    """`AIProvider` backed by `anthropic.Anthropic`. Construction requires the
    `anthropic` package to be installed and a real API key -- both checked eagerly so
    a misconfiguration fails at agent-construction time with a clear message, not
    deep inside a tool loop."""

    def __init__(self, api_key: str, model: str, max_output_tokens: int = 1024) -> None:
        try:
            import anthropic
        except ImportError as exc:
            raise RuntimeError(
                "The 'anthropic' package is not installed. Install it with `pip install -e \".[ai]\"` "
                "to use the AI-enabled agent, or omit --ai to use deterministic mode only."
            ) from exc
        self._client = anthropic.Anthropic(api_key=api_key)
        self._model = model
        self._max_output_tokens = max_output_tokens

    def complete(
        self, *, system: str, messages: list[ProviderMessage], tools: list[ToolSchema]
    ) -> ProviderResponse:
        response = self._client.messages.create(
            model=self._model,
            max_tokens=self._max_output_tokens,
            system=system,
            messages=[_to_anthropic_message(m) for m in messages],
            tools=[_to_anthropic_tool(t) for t in tools] if tools else [],
        )
        return _from_anthropic_response(response)


def _to_anthropic_tool(tool: ToolSchema) -> dict:
    return {"name": tool.name, "description": tool.description, "input_schema": tool.parameters}


def _to_anthropic_message(message: ProviderMessage) -> dict:
    if message.role == "tool":
        return {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": message.tool_call_id, "content": message.content or ""}
            ],
        }
    if message.role == "assistant" and message.tool_calls:
        blocks = []
        if message.content:
            blocks.append({"type": "text", "text": message.content})
        for call in message.tool_calls:
            blocks.append({"type": "tool_use", "id": call.id, "name": call.name, "input": call.arguments})
        return {"role": "assistant", "content": blocks}
    return {"role": message.role, "content": message.content or ""}


def _from_anthropic_response(response) -> ProviderResponse:
    text_parts: list[str] = []
    tool_calls: list[ToolCallRequest] = []
    for block in response.content:
        if block.type == "text":
            text_parts.append(block.text)
        elif block.type == "tool_use":
            tool_calls.append(ToolCallRequest(id=block.id, name=block.name, arguments=dict(block.input or {})))
    return ProviderResponse(
        text="\n".join(text_parts) if text_parts else None, tool_calls=tuple(tool_calls), usage=_extract_usage(response)
    )


def _extract_usage(response) -> TokenUsage | None:
    """Defensive, same reasoning as `openai_provider._extract_usage`: `response.usage`
    has been a stable `input_tokens`/`output_tokens` shape across SDK versions, but a
    token-count miss must never break a real answer."""
    raw = getattr(response, "usage", None)
    if raw is None:
        return None
    input_tokens = getattr(raw, "input_tokens", None)
    output_tokens = getattr(raw, "output_tokens", None)
    if input_tokens is None or output_tokens is None:
        return None
    return TokenUsage(input_tokens=input_tokens, output_tokens=output_tokens)
