"""A third `AIProvider` implementation, backed by Google's Gemini API through the
official Google GenAI SDK (`google-genai`, `from google import genai`) and its
stateless `models.generate_content` call -- the agent already resends the full
conversation each round, so no server-side conversation state is used. Added so the
agent works with a Google AI Studio key -- see docs/DECISIONS.md "Gemini as a third
provider".

Same contract and boundaries as the OpenAI/Anthropic providers: the model receives
tool schemas and may request tool calls (e.g. the Search AI parser's single
`build_cricket_query` call, whose arguments are then validated like any
deterministically-parsed AST). It never gets a SQL or code tool, and SDK-side
automatic function calling is disabled -- the agent alone executes tools.

`google-genai` is imported lazily, inside `GeminiProvider.__init__`, so the
deterministic system stays fully usable without it installed.
"""

from __future__ import annotations

import uuid
from collections import OrderedDict

from ipl_intelligence.ai.provider import ProviderMessage, ProviderResponse, TokenUsage, ToolCallRequest, ToolSchema

_SIGNATURE_CACHE_SIZE = 512

_HTTP_OPTIONS = {
    "timeout": 60_000,  # ms
    # Gemini answers 503 "high demand" in bursts (seen 2026-09-29); Google advises
    # retrying with backoff. Bounded: at most 3 attempts, <= ~5 s extra. 429 (quota) is
    # deliberately NOT retried -- that only burns more of the quota -- and falls through
    # to GuardedProvider's cooldown and the clean "unavailable" answer.
    "retry_options": {"attempts": 3, "initial_delay": 1.0, "max_delay": 4.0, "http_status_codes": [500, 502, 503, 504]},
}


class GeminiProvider:
    """`AIProvider` backed by `genai.Client(api_key=...).models.generate_content`.
    Construction requires the `google-genai` package and a key -- both checked
    eagerly, matching the other providers' fail-fast-at-construction behavior.

    Gemini attaches an opaque `thought_signature` to a function-call part, and a
    multi-turn request should hand it back unchanged on that call. The agent's
    provider-independent `ToolCallRequest` has nowhere to carry it, so this provider
    remembers, per call id it hands out, the call's original id and signature
    (bounded LRU) and restores them when the agent sends the turn back."""

    def __init__(self, api_key: str | None, model: str, max_output_tokens: int = 2048, client=None) -> None:
        if client is None:
            if not api_key:
                raise RuntimeError("GEMINI_API_KEY is not set.")
            try:
                from google import genai
            except ImportError as exc:
                raise RuntimeError(
                    "The 'google-genai' package is not installed. Install it with `pip install -e \".[ai]\"`."
                ) from exc
            client = genai.Client(api_key=api_key, http_options=_HTTP_OPTIONS)
        self._client = client
        self._model = model
        self._max_output_tokens = max_output_tokens
        self._calls: OrderedDict[str, tuple[str, str | None, bytes | None]] = OrderedDict()

    def complete(self, *, system: str, messages: list[ProviderMessage], tools: list[ToolSchema]) -> ProviderResponse:
        config: dict = {
            "system_instruction": system,
            "max_output_tokens": self._max_output_tokens,
            "automatic_function_calling": {"disable": True},
        }
        if tools:
            config["tools"] = [{"function_declarations": [_to_gemini_function(t) for t in tools]}]
        response = self._client.models.generate_content(model=self._model, contents=self._to_contents(messages), config=config)
        return self._from_response(response)

    # ---- request ----

    def _to_contents(self, messages: list[ProviderMessage]) -> list[dict]:
        contents: list[dict] = []
        for message in messages:
            if message.role == "tool":
                part = {"function_response": self._function_response(message)}
                # Gemini expects all results for one model turn together in one user turn.
                if contents and contents[-1].get("_tool_turn"):
                    contents[-1]["parts"].append(part)
                else:
                    contents.append({"role": "user", "parts": [part], "_tool_turn": True})
                continue
            if message.role == "assistant":
                parts = [{"text": message.content}] if message.content else []
                parts += [self._function_call_part(call) for call in message.tool_calls]
                contents.append({"role": "model", "parts": parts or [{"text": ""}]})
                continue
            contents.append({"role": "user", "parts": [{"text": message.content or ""}]})
        for content in contents:
            content.pop("_tool_turn", None)
        return contents

    def _function_call_part(self, call: ToolCallRequest) -> dict:
        _name, original_id, signature = self._calls.get(call.id, (call.name, None, None))
        function_call = {"name": call.name, "args": call.arguments}
        if original_id:
            function_call["id"] = original_id
        part: dict = {"function_call": function_call}
        if signature:
            part["thought_signature"] = signature
        return part

    def _function_response(self, message: ProviderMessage) -> dict:
        name, original_id, _signature = self._calls.get(message.tool_call_id or "", (message.tool_name, None, None))
        response = {"name": message.tool_name or name, "response": {"result": message.content or ""}}
        if original_id:
            response["id"] = original_id
        return response

    # ---- response ----

    def _from_response(self, response) -> ProviderResponse:
        texts: list[str] = []
        tool_calls: list[ToolCallRequest] = []
        candidates = getattr(response, "candidates", None) or []
        parts = (getattr(getattr(candidates[0], "content", None), "parts", None) or []) if candidates else []
        for part in parts:
            if getattr(part, "thought", False):
                continue  # the model's own reasoning summary, never shown as the answer
            fc = getattr(part, "function_call", None)
            if fc is not None and getattr(fc, "name", None):
                call_id = self._remember(fc.name, getattr(fc, "id", None), getattr(part, "thought_signature", None))
                tool_calls.append(ToolCallRequest(id=call_id, name=fc.name, arguments=dict(getattr(fc, "args", None) or {})))
            elif getattr(part, "text", None):
                texts.append(part.text)
        return ProviderResponse(text="".join(texts) or None, tool_calls=tuple(tool_calls), usage=_extract_usage(response))

    def _remember(self, name: str, original_id: str | None, signature: bytes | None) -> str:
        call_id = original_id or f"gemini-{uuid.uuid4().hex[:16]}"
        self._calls[call_id] = (name, original_id, signature)
        self._calls.move_to_end(call_id)
        while len(self._calls) > _SIGNATURE_CACHE_SIZE:
            self._calls.popitem(last=False)
        return call_id


def _to_gemini_function(tool: ToolSchema) -> dict:
    # `parameters_json_schema` takes the tool's JSON Schema as-is (Pydantic output with
    # $defs/anyOf), unlike `parameters`, which only accepts Gemini's OpenAPI subset.
    return {"name": tool.name, "description": tool.description, "parameters_json_schema": tool.parameters}


def _extract_usage(response) -> TokenUsage | None:
    """Never raises; `None` (not reported) rather than a fabricated 0. Output counts
    include the model's thinking tokens, which are billed as output."""
    raw = getattr(response, "usage_metadata", None)
    if raw is None:
        return None
    prompt = getattr(raw, "prompt_token_count", None)
    candidates = getattr(raw, "candidates_token_count", None)
    if prompt is None or candidates is None:
        return None
    return TokenUsage(input_tokens=prompt, output_tokens=candidates + (getattr(raw, "thoughts_token_count", None) or 0))
