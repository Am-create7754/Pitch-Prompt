"""The OPTIONAL AI-assisted structured parser (brief section 8, tier 2) -- only ever
consulted when the deterministic parser (`parser.py`) fails AND a provider is
configured (brief section 9: "never make OpenAI a mandatory gateway"). OpenAI is the
project's default provider (`ai.config.resolve_provider_choice`); any `AIProvider`
works.

The model may produce a STRUCTURED `CricketQuery` (via ONE tool call whose JSON
schema mirrors the AST exactly) -- it may NEVER produce SQL or free text that gets
executed, and it never computes a statistic. Whatever comes back is re-validated by
the EXACT SAME `validator.validate_query` a deterministically-parsed query goes
through (brief section 8: "AST MUST PASS THE SAME VALIDATOR") -- no special trust
for an AI-produced query; the executor only ever reads registry fields through
hardcoded getters and bound parameters.
"""

from __future__ import annotations

from ipl_intelligence.ai.provider import AIProvider, ProviderMessage, ToolSchema, describe_provider_error
from ipl_intelligence.search.model import CricketQuery, SearchTarget
from ipl_intelligence.search.patterns import PATTERN_DEFINITIONS, PatternThresholds
from ipl_intelligence.search.registry import CONDITION_REGISTRY

_TOOL_NAME = "build_cricket_query"


def _system_prompt() -> str:
    conditions = "\n".join(
        f"- {d.name} ({d.value_type}; targets: {', '.join(sorted(t.value for t in d.targets))}"
        + (f"; role: {d.requires_role}" if d.requires_role else "")
        + ("; supports checkpoint" if d.supports_checkpoint else "")
        + (" (checkpoint REQUIRED)" if d.requires_checkpoint else "")
        + f"): {d.description}"
        for d in CONDITION_REGISTRY.values()
    )
    patterns = "\n".join(f"- {d.pattern.value}: {d.definition}" for d in PATTERN_DEFINITIONS.values())
    thresholds = ", ".join(PatternThresholds.model_fields)
    return (
        f"You translate ONE natural-language IPL cricket search into a structured query by calling {_TOOL_NAME} exactly once.\n"
        "Rules:\n"
        "- NEVER write SQL, code, or an answer. NEVER compute or guess any statistic -- the system computes everything.\n"
        "- Use ONLY the condition fields listed below; if the question needs a concept not listed, do not call the tool.\n"
        "- Pass player/team/venue names as the raw text the user wrote (e.g. \"rcb\", \"virat kohli\") -- never an id.\n"
        f"- target is one of: {', '.join(t.value for t in SearchTarget)}. 'match' + innings=2 means chases.\n"
        "- season is a year string like \"2016\"; 'after YEAR' means date_from = (YEAR+1)-01-01; 'since YEAR' means YEAR-01-01; dates are YYYY-MM-DD.\n"
        "- checkpoint: set exactly ONE of after_balls (a batter's balls faced), after_over / at_over (0-INDEXED: 'after 10 overs' = 9), "
        "before_score (only for wickets: 'wickets before reaching N').\n"
        "- For a Detective question set `pattern` (target 'match'); pattern_thresholds may override only these keys: "
        f"{thresholds}.\n"
        "Condition fields:\n" + conditions + "\n"
        "Detective patterns:\n" + patterns
    )


def _tool_schema() -> ToolSchema:
    return ToolSchema(name=_TOOL_NAME, description="Build a structured cricket search query (never SQL).", parameters=CricketQuery.model_json_schema())


def parse_with_ai(question: str, provider: AIProvider) -> CricketQuery | None:
    """ONE bounded provider call (no agent loop, no follow-up reasoning) -- returns
    `None` on any failure (provider error, no/wrong tool call, a payload that fails
    `CricketQuery` validation) so `service.run_search` reports a clean structured
    error rather than crashing (brief section 42)."""
    return parse_with_ai_explained(question, provider)[0]


def parse_with_ai_explained(question: str, provider: AIProvider) -> tuple[CricketQuery | None, str | None]:
    """`parse_with_ai`, plus WHY it failed (for the user-facing error message)."""
    try:
        response = provider.complete(
            system=_system_prompt(),
            messages=[ProviderMessage(role="user", content=question)],
            tools=[_tool_schema()],
        )
    except Exception as exc:
        return None, f"AI provider error: {describe_provider_error(exc)}"
    if not response.tool_calls:
        return None, "the AI did not produce a structured query (the question may need a concept the search registry doesn't have)"
    call = response.tool_calls[0]
    if call.name != _TOOL_NAME:
        return None, "the AI called an unexpected tool"
    try:
        return CricketQuery.model_validate(call.arguments), None
    except Exception:
        return None, "the AI's structured query did not match the query schema"
