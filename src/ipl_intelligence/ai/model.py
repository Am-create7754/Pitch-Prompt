"""The agent's response contract -- evidence/provenance preserved end to end (this
phase's requirement 6), so a future frontend can render "answer based on 37 matchup
balls across 11 matches" instead of trusting unsupported AI prose.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel

from ipl_intelligence.ai.execution import ToolResult
from ipl_intelligence.investigation.models import InvestigationResult
from ipl_intelligence.dna.model import ArchetypeCatalog, DnaComparison, DnaReport, StrongerSearch, WeaknessReport
from ipl_intelligence.research.model import ResearchReport
from ipl_intelligence.visualization.spec import VisualizationSpec
from ipl_intelligence.story.models import StoryResult
from ipl_intelligence.understanding.model import Interpretation


class Route(str, Enum):
    """How a question was answered -- kept explicit so a caller (or test) never has
    to infer it from response shape."""

    DETERMINISTIC = "deterministic"
    """Phase 6 parsed the question directly; no AI call was made."""
    CONTEXT = "context"
    """Phase 6 alone couldn't parse it, but it was a follow-up merged deterministically
    with the previous turn's resolved query (still no AI call)."""
    AI = "ai"
    """Routed to the AI tool-orchestration loop."""
    BLOCKED = "blocked"
    """Recognized as needing AI reasoning, but no provider is configured -- or
    recognized as an unsupported/ambiguous case that must never be resolved by
    guessing, AI or otherwise."""
    CLARIFY = "clarify"
    """Several grounded readings fit (or none did): nothing was executed; the
    response's `interpretation` carries the "Did you mean" options or explains what's
    missing (see `understanding`)."""


class AgentResponse(BaseModel):
    model_config = {"arbitrary_types_allowed": True}

    question: str
    route: Route
    answer: str
    """Always grounded in `tools_executed`'s evidence for any factual claim -- see
    docs/AI_BOUNDARIES.md."""
    tools_executed: list[ToolResult] = []
    warnings: list[str] = []
    """Non-fatal caveats: sample-size shortfalls, iteration-limit truncation, or an
    unverified-numeric-claim flag from the grounding check -- never silently dropped."""
    iterations: int = 0
    """Number of AI reasoning/tool rounds actually used (0 for DETERMINISTIC/CONTEXT/
    BLOCKED routes)."""
    duration_seconds: float = 0.0
    model_calls: int = 0
    """Number of `provider.complete()` invocations actually made (0 for
    DETERMINISTIC/CONTEXT/BLOCKED routes; Phase 12 OpenAI-efficiency measurement)."""
    input_tokens: int | None = None
    output_tokens: int | None = None
    """Summed across every `model_calls` this turn -- `None` when the provider (e.g.
    `FakeProvider`, or a real call whose SDK response didn't report usage) never
    supplied token counts, not a fabricated `0`."""
    investigation: InvestigationResult | None = None
    """Set only when this question was answered via Phase 9's investigation engine
    (deterministic template or the AI-assisted `investigate` tool) -- the full
    structured evidence/findings object `answer` was composed from (or, for the AI
    route, that the model reasoned over). A future frontend renders this directly
    instead of re-deriving it from `answer`'s prose."""
    story: StoryResult | None = None
    """Set only when this question was answered via Phase 10's story engine
    (deterministic template or the AI-assisted `story` tool) -- the full structured
    `StoryResult` (claims, evidence, dimension results, sections) `answer` was
    composed from. A future frontend renders this directly instead of re-deriving it
    from `answer`'s prose."""
    search: dict | None = None
    """Set only when this question was answered via Phase 13's Universal Search/
    Detective engine -- a JSON-safe dump of the full `search.model.SearchResponse`
    (`items`/`evidence`/`visualizations`/`interpretation`), the same way
    `investigation`/`story` above expose their full structured object rather than
    just `answer`'s prose. `dict`, not the Pydantic type itself, to avoid this
    Phase 7 module importing Phase 13's package at the type-annotation level."""
    dna_report: DnaReport | None = None
    """Phase 15: a player's DNA + similar players (deterministic route or the AI's
    `player_dna` tool)."""
    dna_comparison: DnaComparison | None = None
    """Phase 15: two players' DNA side by side with their explained similarity."""
    weakness_report: WeaknessReport | None = None
    """Phase 16: a player's archetype, strengths and statistically meaningful weaknesses."""
    stronger_search: StrongerSearch | None = None
    """Phase 16: similar players stronger in the player's weakest (or a named) area."""
    archetype_catalogs: list[ArchetypeCatalog] | None = None
    """Phase 16: the discovered archetypes of one or both roles."""
    research: ResearchReport | None = None
    """Phase 17: a structured research report (plan, evidence, counter-evidence,
    verdicts, synthesis) for a multi-part research question."""
    research_visualizations: dict[str, VisualizationSpec] = {}
    """The charts the research report refers to (`research.chart_refs`)."""
    interpretation: Interpretation | None = None
    """How the question was understood when the understanding layer was involved:
    MEDIUM (executed, with "I interpreted your question as ..."), LOW/UNCLEAR
    (route CLARIFY, options or what's needed). None for questions the fixed-phrase
    parser recognized outright."""
