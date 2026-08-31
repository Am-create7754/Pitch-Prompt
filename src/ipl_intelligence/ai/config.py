"""Environment configuration -- read directly from `os.environ`, no `.env` loader
dependency added (CLAUDE.md rule 8: don't add a dependency without a demonstrated
need; exporting these variables in the shell, or via the platform's own environment
configuration, is sufficient). See `.env.example` for the documented variable
names/defaults.

Two providers are supported (`anthropic_provider.AnthropicProvider`,
`openai_provider.OpenAIProvider`) -- which one `agent.create_agent` constructs is
`resolve_provider_choice`'s job: an explicit `IPL_AI_PROVIDER` override if set,
otherwise whichever provider actually has an API key configured (OpenAI preferred if
both are present -- as of Phase 9 this project's primary/default provider, per an
explicit switch away from Anthropic; Anthropic support is unchanged and still fully
usable via `IPL_AI_PROVIDER=anthropic` or by only setting `ANTHROPIC_API_KEY`. See
docs/DECISIONS.md "Phase 7.1: OpenAI as a second provider" and "Phase 9: OpenAI as
the default provider"). Most users only need to set ONE key.
"""

from __future__ import annotations

import os

DEFAULT_MODEL = "claude-sonnet-5"
DEFAULT_OPENAI_MODEL = "gpt-5.6"

API_KEY_ENV_VAR = "ANTHROPIC_API_KEY"
OPENAI_API_KEY_ENV_VAR = "OPENAI_API_KEY"
MODEL_ENV_VAR = "IPL_AI_MODEL"
"""Overrides the model string for whichever provider ends up selected -- one
variable, not one per provider, since only one provider is ever active at a time."""
PROVIDER_ENV_VAR = "IPL_AI_PROVIDER"
"""Optional explicit override: `"anthropic"` or `"openai"`. Unset (the common case)
means "auto-detect from whichever API key is present" -- see
`resolve_provider_choice`."""
MAX_ITERATIONS_ENV_VAR = "IPL_AI_MAX_TOOL_ITERATIONS"

DEFAULT_MAX_ITERATIONS = 4
"""Hard cap on tool-call/reasoning rounds per question (this phase's "bounded, not an
unrestricted autonomous loop" requirement)."""


def get_api_key() -> str | None:
    """The Anthropic API key, if configured."""
    return os.environ.get(API_KEY_ENV_VAR) or None


def get_openai_api_key() -> str | None:
    """The OpenAI API key, if configured."""
    return os.environ.get(OPENAI_API_KEY_ENV_VAR) or None


def get_model() -> str:
    return os.environ.get(MODEL_ENV_VAR) or DEFAULT_MODEL


def get_openai_model() -> str:
    return os.environ.get(MODEL_ENV_VAR) or DEFAULT_OPENAI_MODEL


def get_max_iterations() -> int:
    raw = os.environ.get(MAX_ITERATIONS_ENV_VAR)
    if not raw:
        return DEFAULT_MAX_ITERATIONS
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_MAX_ITERATIONS
    return value if value > 0 else DEFAULT_MAX_ITERATIONS


def ai_configured() -> bool:
    """Whether an Anthropic key specifically is configured. Kept for backward
    compatibility (existing tests/callers) -- prefer `any_provider_configured()` for
    "is ANY real provider usable"."""
    return get_api_key() is not None


def openai_configured() -> bool:
    """Whether an OpenAI key is configured."""
    return get_openai_api_key() is not None


def any_provider_configured() -> bool:
    """Whether enough configuration exists to construct ANY real provider. The
    CLI/agent must remain fully usable in deterministic mode when this is False --
    never crash, never silently fall back to an unconfigured client."""
    return ai_configured() or openai_configured()


def resolve_provider_choice() -> str | None:
    """`"anthropic"` | `"openai"` | `None` (no provider configured -- deterministic
    mode only). `IPL_AI_PROVIDER` forces a choice (even one with no key configured,
    so a misconfiguration surfaces as a clear error at provider construction time
    rather than silently falling back). Otherwise: OpenAI if its key is set (this
    project's Phase 9 default), else Anthropic if its key is set -- so a user with
    only `ANTHROPIC_API_KEY` still gets a working agent with zero extra
    configuration, just not as the preferred default when both are present."""
    explicit = (os.environ.get(PROVIDER_ENV_VAR) or "").strip().lower() or None
    if explicit in ("anthropic", "openai"):
        return explicit
    if openai_configured():
        return "openai"
    if ai_configured():
        return "anthropic"
    return None
