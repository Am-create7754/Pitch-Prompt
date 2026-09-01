"""The AI provider abstraction: a small, provider-independent interface the agent
(`agent.py`) talks to. Deliberately minimal -- send messages + tool schemas, get back
either a final text answer or a bounded list of tool calls to execute. No provider
implementation detail (SDK types, HTTP client, auth) leaks past this module.

Only one concrete provider is implemented (`anthropic_provider.AnthropicProvider`) per
this phase's "support one practical provider first, don't build an unnecessary
multi-provider framework" instruction -- but the agent depends only on `AIProvider`,
so a second provider is a new class, not a rewrite.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class ToolSchema:
    """One tool the provider may call -- name, description, and a JSON Schema for its
    arguments (from a tool's Pydantic args model, see `tools.py`). Provider
    implementations translate this into whatever shape their SDK wants."""

    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class ToolCallRequest:
    """One tool invocation the model asked for."""

    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ProviderMessage:
    """One turn in the conversation sent TO the provider. `role` is one of "user",
    "assistant", or "tool" (a tool result being reported back). An assistant turn
    that requested tools carries `tool_calls` instead of (or alongside) `content`; a
    tool turn carries `tool_call_id`/`tool_name` so the provider can match it to the
    request."""

    role: str
    content: str | None = None
    tool_calls: tuple[ToolCallRequest, ...] = ()
    tool_call_id: str | None = None
    tool_name: str | None = None


@dataclass(frozen=True)
class TokenUsage:
    """Token counts for one `complete()` call, when the provider's SDK response
    reports them (Phase 12: OpenAI-efficiency measurement -- see
    `docs/DECISIONS.md` "Phase 12"). `None` on `ProviderResponse.usage` -- not an
    all-zero `TokenUsage` -- means the provider didn't report usage for that call."""

    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class ProviderResponse:
    """One reply FROM the provider: either a final text answer (`tool_calls` empty)
    or a bounded set of tool calls to execute before asking the model again."""

    text: str | None = None
    tool_calls: tuple[ToolCallRequest, ...] = field(default_factory=tuple)
    usage: TokenUsage | None = None


class AIProvider(Protocol):
    """The complete provider contract. Implementations: `AnthropicProvider` (real),
    `FakeProvider` (deterministic, for tests -- see `fake_provider.py`)."""

    def complete(
        self, *, system: str, messages: list[ProviderMessage], tools: list[ToolSchema]
    ) -> ProviderResponse: ...
