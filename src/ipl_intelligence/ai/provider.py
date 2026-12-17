"""The AI provider abstraction: a small, provider-independent interface the agent
(`agent.py`) talks to. Deliberately minimal -- send messages + tool schemas, get back
either a final text answer or a bounded list of tool calls to execute. No provider
implementation detail (SDK types, HTTP client, auth) leaks past this module.

Concrete providers: `anthropic_provider.AnthropicProvider`,
`openai_provider.OpenAIProvider` and `gemini_provider.GeminiProvider` -- the agent
depends only on `AIProvider`, so each provider is a new class, never a rewrite.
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


_KNOWN_PROVIDER_ERRORS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("credit_balance_exhausted", "insufficient_quota"), "the AI provider account has no credits left"),
    (("invalid_api_key", "authenticationerror", "permissiondenied", "api_key_invalid", "api key not valid", "permission_denied"),
     "the AI provider rejected the API key"),
    (("rate_limit_exceeded", "ratelimiterror"), "the AI provider's rate limit was reached -- try again shortly"),
    (("resource_exhausted",), "the AI provider's rate limit or free-tier quota was reached -- try again later"),
    (("unavailable", "overloaded", "servererror"), "the AI provider is temporarily overloaded -- try again shortly"),
    (("apiconnectionerror", "apitimeouterror", "timeout", "connecterror"), "the AI provider could not be reached"),
    (("model_not_found", "not_found"), "the configured AI model isn't available to this account"),
)


def describe_provider_error(exc: Exception) -> str:
    """A short, user-facing, secret-free explanation of a provider failure: a plain
    reason plus the provider's error code (e.g. "the AI provider account has no
    credits left (insufficient_quota)"). Never the raw exception message, which can
    echo request details, account URLs or other response internals."""
    if isinstance(exc, ProviderUnavailableError):
        return str(exc)  # already a described reason (see GuardedProvider)
    code = None
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        err = body.get("error", body)
        if isinstance(err, dict):
            code = err.get("code") or err.get("type")
    code = code or getattr(exc, "code", None)
    haystack = f"{type(exc).__name__} {code or ''} {exc}".lower()
    for markers, explanation in _KNOWN_PROVIDER_ERRORS:
        hit = next((m for m in markers if m in haystack), None)
        if hit is not None:
            shown = code if isinstance(code, str) and len(code) < 60 else (hit if "_" in hit else None)
            return explanation + (f" ({shown})" if shown else "")
    return f"the AI provider call failed ({type(exc).__name__})"


_PERSISTENT_MARKERS = (
    "credit_balance_exhausted", "insufficient_quota", "invalid_api_key", "authenticationerror", "permissiondenied",
    "model_not_found", "api_key_invalid", "api key not valid", "permission_denied", "not_found",
)


class ProviderUnavailableError(RuntimeError):
    """Raised by `GuardedProvider` instead of calling a provider that just failed in a
    way that won't fix itself in seconds (no credits, rejected key) -- `str(exc)` is
    already a user-facing `describe_provider_error` reason."""


def is_persistent_provider_error(exc: Exception) -> bool:
    """No credits / rejected key / unknown model: retrying immediately can't help."""
    body = getattr(exc, "body", None)
    haystack = f"{type(exc).__name__} {getattr(exc, 'code', '') or ''} {body if isinstance(body, dict) else ''} {exc}".lower()
    return any(marker in haystack for marker in _PERSISTENT_MARKERS)


class GuardedProvider:
    """Wraps a real `AIProvider` with a tiny in-process circuit breaker. After a
    failure, further calls fail FAST with `ProviderUnavailableError` for a cooldown --
    10 minutes for a persistent failure (no credits, bad key), 30 seconds otherwise --
    instead of every AI-needing question waiting several seconds for the same 429.
    Deterministic questions never reach a provider at all, so they're unaffected."""

    PERSISTENT_COOLDOWN_SECONDS = 600.0
    TRANSIENT_COOLDOWN_SECONDS = 30.0

    def __init__(self, inner: "AIProvider", clock=None) -> None:
        import time

        self.inner = inner
        self._clock = clock or time.monotonic
        self._unavailable_until = 0.0
        self._reason: str | None = None

    @property
    def unavailable_reason(self) -> str | None:
        """The user-facing reason AI is currently unavailable, or `None`."""
        return self._reason if self._clock() < self._unavailable_until else None

    def complete(self, *, system: str, messages: list[ProviderMessage], tools: list[ToolSchema]) -> ProviderResponse:
        reason = self.unavailable_reason
        if reason is not None:
            raise ProviderUnavailableError(reason)
        try:
            return self.inner.complete(system=system, messages=messages, tools=tools)
        except Exception as exc:
            self._reason = describe_provider_error(exc)
            cooldown = self.PERSISTENT_COOLDOWN_SECONDS if is_persistent_provider_error(exc) else self.TRANSIENT_COOLDOWN_SECONDS
            self._unavailable_until = self._clock() + cooldown
            raise


class UnavailableProvider:
    """Stands in for a provider that could not even be constructed (SDK not installed,
    key missing) so the server still starts and every deterministic question still
    works: AI-needing questions get the same clean "AI unavailable" answer as a
    provider with no credits, never a crash at startup."""

    def __init__(self, reason: str) -> None:
        self.unavailable_reason = reason

    def complete(self, *, system: str, messages: list[ProviderMessage], tools: list[ToolSchema]) -> ProviderResponse:
        raise ProviderUnavailableError(self.unavailable_reason)
