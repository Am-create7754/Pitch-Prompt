"""Structured Phase 9 result models. Every public `investigation` function returns
one of these (CLAUDE.md rule 5) -- never a formatted string, never a bare dict. An
`InvestigationResult`'s `answer` text is deliberately concise; the richer evidence and
findings underneath are what a future UI (or a test) inspects (this phase's "the text
answer should be concise, the structured evidence underneath may be richer"
requirement).
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

from ipl_intelligence.match_intelligence.models import VisualizationRecommendation


class InvestigationType(str, Enum):
    """A focused, reusable set (this phase's explicit "do not build dozens of
    near-identical investigation classes" instruction) -- every type shares the same
    `EvidenceItem`/`Finding`/`InvestigationResult` shape and composes evidence from
    the same `match_intelligence` object; only WHICH evidence each collects differs
    (see `templates.py`)."""

    MATCH_EXPLANATION = "match_explanation"
    """"What happened in this match?" / "Explain this match like a cricket analyst.\""""
    LOSS_ANALYSIS = "loss_analysis"
    """"Why did RCB lose?\""""
    CHASE_ANALYSIS = "chase_analysis"
    """Covers BOTH "where did the chase go wrong?" and "how did they pull off this
    chase?" -- the same evidence recipe (chase pressure, dot/boundary bursts,
    partnerships, final overs), with the template's conclusion framing driven by the
    innings' own `chase_successful` flag rather than needing two separate types."""
    COLLAPSE_ANALYSIS = "collapse_analysis"
    """"How did this batting collapse happen?\""""
    PARTNERSHIP_ANALYSIS = "partnership_analysis"
    """"Which partnership had the biggest impact?\""""
    TURNING_POINT_ANALYSIS = "turning_point_analysis"
    """"What changed the game?\""""
    INNINGS_COMPARISON = "innings_comparison"
    """"Compare the two innings and explain the difference." / "Which phase cost them
    the match?\""""


class EvidenceItem(BaseModel):
    """One piece of deterministic evidence -- always traceable to a specific
    `match_intelligence` source, never invented (this phase's requirement 7)."""

    evidence_id: str
    """"E1", "E2", ... -- stable within one `InvestigationResult`."""
    evidence_type: str
    """"COLLAPSE" | "PARTNERSHIP" | "CHASE_PRESSURE" | "SCORE_PROGRESSION" |
    "PHASE_COMPARISON" | "TURNING_POINT" | "OVER" | "PLAYER_PERFORMANCE\""""
    match_id: str
    innings_number: int | None = None
    over_range: tuple[int, int] | None = None
    """(start_over, end_over), inclusive, 0-indexed -- when applicable."""
    entities: list[str] = Field(default_factory=list)
    """Display names of players/teams this evidence concerns."""
    values: dict = Field(default_factory=dict)
    """The actual measured numbers (e.g. `{"score": 142, "runs_required": 64,
    "balls_remaining": 30, "required_run_rate": 12.8}`) -- an LLM reasoning over this
    evidence may restate these values but must never state a number absent here."""
    source_tool: str
    """Which `match_intelligence` function/field this was built from (e.g.
    "match_intelligence.collapses.detect_collapses") -- audit trail, not shown to the
    end user."""
    significance: str | None = None
    """A short, deterministic (template-generated) description of what this evidence
    shows -- never a subjective judgment."""
    visualization_ref: str | None = None
    """A `visualization` spec_type this evidence relates to (e.g. "chase_pressure")
    -- see `docs/QUERY_ENGINE_SPEC.md` "Phase 9: evidence-linked visualizations"."""
    highlight_range: tuple[float, float] | None = None
    """The (start, end) over range a frontend should highlight on that chart, when
    applicable -- distinct from `over_range` only in that this is display-oriented
    (may use fractional overs) while `over_range` is the raw evidence window."""


class Finding(BaseModel):
    """One claim, always backed by specific evidence (this phase's requirement 8) --
    the claim/evidence relationship is internal grounding, not user-facing citation
    formatting."""

    finding_id: str
    """"F1", "F2", ..."""
    claim: str
    """A single sentence. Evidence-based language only ("a major factor", "coincided
    with", "placed the chase under pressure") -- never unqualified strict causal
    language like "the reason was" (this phase's requirement 13), and never a
    counterfactual (requirement 22)."""
    evidence_ids: list[str]
    strength: str
    """"strong" | "moderate" | "limited" -- qualitative, from transparent criteria
    (`templates.classify_strength`), never a fabricated percentage (requirement 33)."""
    limitations: str | None = None
    visualization_ref: str | None = None
    highlight_range: tuple[float, float] | None = None


class InvestigationResult(BaseModel):
    """The complete Phase 9 evidence object for one investigation."""

    model_config = {"arbitrary_types_allowed": True}

    investigation_type: InvestigationType
    match_id: str
    team_focus: str | None = None
    innings_focus: int | None = None
    question: str
    route: str
    """"deterministic" | "ai" -- which path produced `conclusion`/`findings`."""

    conclusion: str
    """A concise (2-4 sentence) answer, always composed from `findings` -- never
    containing a claim absent from them."""
    findings: list[Finding]
    evidence: list[EvidenceItem]
    limitations: list[str] = Field(default_factory=list)
    """Match-level caveats (e.g. "no chase in this match", "no collapse detected
    under the default criteria") -- distinct from a single finding's own
    `limitations`."""
    visualization_recommendations: list[VisualizationRecommendation] = Field(default_factory=list)
