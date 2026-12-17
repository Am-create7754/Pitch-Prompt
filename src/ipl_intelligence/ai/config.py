"""Environment configuration -- read directly from `os.environ`, no `.env` loader
dependency added (CLAUDE.md rule 8: don't add a dependency without a demonstrated
need; exporting these variables in the shell, or via the platform's own environment
configuration, is sufficient). See `.env.example` for the documented variable
names/defaults.

Three providers are supported (`anthropic_provider.AnthropicProvider`,
`openai_provider.OpenAIProvider`, `gemini_provider.GeminiProvider`) -- which one
`agent.create_agent` constructs is `resolve_provider_choice`'s job: an explicit
`IPL_AI_PROVIDER` override if set, otherwise whichever provider actually has an API
key configured (OpenAI, then Anthropic, then Gemini -- OpenAI has been the default
since Phase 9; see docs/DECISIONS.md "Phase 7.1: OpenAI as a second provider", "Phase
9: OpenAI as the default provider" and "Gemini as a third provider"). Most users only
need to set ONE key.

`load_env_file` reads a repo-root `.env` (gitignored) with the standard library only,
never overriding a variable the process already has -- so a key can live in `.env`
instead of a system-wide environment variable. Disabled with `IPL_DOTENV=0` (the test
suite does this, so a developer's `.env` can never make tests call a real provider).
"""

from __future__ import annotations

import os
from pathlib import Path

DEFAULT_MODEL = "claude-sonnet-5"
DEFAULT_OPENAI_MODEL = "gpt-5.6"
DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"
"""Google's current stable Flash model (https://ai.google.dev/gemini-api/docs/models,
checked 2026-09-29). Override with `IPL_AI_MODEL`."""

API_KEY_ENV_VAR = "ANTHROPIC_API_KEY"
OPENAI_API_KEY_ENV_VAR = "OPENAI_API_KEY"
GEMINI_API_KEY_ENV_VAR = "GEMINI_API_KEY"
MODEL_ENV_VAR = "IPL_AI_MODEL"
"""Overrides the model string for whichever provider ends up selected -- one
variable, not one per provider, since only one provider is ever active at a time."""
PROVIDER_ENV_VAR = "IPL_AI_PROVIDER"
"""Optional explicit override: `"anthropic"`, `"openai"` or `"gemini"`. Unset (the common case)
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


def get_gemini_api_key() -> str | None:
    """The Google AI Studio (Gemini API) key, if configured."""
    return os.environ.get(GEMINI_API_KEY_ENV_VAR) or None


def get_model() -> str:
    return os.environ.get(MODEL_ENV_VAR) or DEFAULT_MODEL


def get_openai_model() -> str:
    return os.environ.get(MODEL_ENV_VAR) or DEFAULT_OPENAI_MODEL


def get_gemini_model() -> str:
    return os.environ.get(MODEL_ENV_VAR) or DEFAULT_GEMINI_MODEL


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


def gemini_configured() -> bool:
    """Whether a Gemini key is configured."""
    return get_gemini_api_key() is not None


def any_provider_configured() -> bool:
    """Whether enough configuration exists to construct ANY real provider. The
    CLI/agent must remain fully usable in deterministic mode when this is False --
    never crash, never silently fall back to an unconfigured client."""
    return ai_configured() or openai_configured() or gemini_configured()


def resolve_provider_choice() -> str | None:
    """`"anthropic"` | `"openai"` | `None` (no provider configured -- deterministic
    mode only). `IPL_AI_PROVIDER` forces a choice (even one with no key configured,
    so a misconfiguration surfaces as a clear error at provider construction time
    rather than silently falling back). Otherwise: OpenAI if its key is set (this
    project's Phase 9 default), else Anthropic if its key is set -- so a user with
    only `ANTHROPIC_API_KEY` still gets a working agent with zero extra
    configuration, just not as the preferred default when both are present."""
    explicit = (os.environ.get(PROVIDER_ENV_VAR) or "").strip().lower() or None
    if explicit in ("anthropic", "openai", "gemini"):
        return explicit
    if openai_configured():
        return "openai"
    if ai_configured():
        return "anthropic"
    if gemini_configured():
        return "gemini"
    return None


DOTENV_ENV_VAR = "IPL_DOTENV"
_REPO_ROOT = Path(__file__).resolve().parents[3]


def load_env_file(path: Path | None = None) -> list[str]:
    """Read `KEY=VALUE` lines from the repo-root `.env` into `os.environ`, WITHOUT
    overriding anything already set (a real environment variable always wins).
    Returns the names it set -- never the values. Blank lines, `#` comments, an
    optional `export ` prefix and matching surrounding quotes are handled; empty
    values are skipped (so `.env.example`'s blank placeholders set nothing). A no-op
    when `IPL_DOTENV=0` or the file doesn't exist."""
    if os.environ.get(DOTENV_ENV_VAR, "").strip() == "0":
        return []
    env_path = path or (_REPO_ROOT / ".env")
    if not env_path.is_file():
        return []
    loaded = []
    for raw in env_path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.removeprefix("export ").split("=", 1)
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        if key and value and key not in os.environ:
            os.environ[key] = value
            loaded.append(key)
    return loaded


# Run once when configuration is first imported (API, CLI and agent all import this
# module before reading any key), so every entry point sees the same `.env` values.
load_env_file()
