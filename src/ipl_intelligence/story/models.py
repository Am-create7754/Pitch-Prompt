"""Phase 10 structured contracts: evidence, claims, dimension comparisons, weighted
scores, story sections, and the top-level `StoryResult`. Generalizes Phase 9's
`EvidenceItem`/`Finding` "claim cites evidence" pattern to non-match-scoped analysis
(a player comparison or career story has no single `match_id`) -- see
docs/ANALYTICS_SPEC.md "Phase 10" for the full contract and
docs/AI_BOUNDARIES.md "Phase 10" for the reasoning-language rules every `Claim`/
`StorySection` is bound by.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

from ipl_intelligence.match_intelligence.models import VisualizationRecommendation


class StoryType(str, Enum):
    PLAYER_COMPARISON = "player_comparison"
    PLAYER_CAREER = "player_career"
    MATCHUP_STORY = "matchup_story"
    MATCH_STORY = "match_story"
    LEADERBOARD_STORY = "leaderboard_story"


class AnswerDepth(str, Enum):
    QUICK = "quick"
    """Direct conclusion, 2-4 strongest metrics, one chart if useful."""
    ANALYSIS = "analysis"
    """Conclusion, major findings, metric table, relevant charts, sample sizes,
    caveats -- the default depth."""
    DEEP_DIVE = "deep_dive"
    """More analytical DIMENSIONS and evidence, not merely more prose -- every
    supported dimension, season progression, contradictory evidence, methodology."""


class Evidence(BaseModel):
    """One deterministic fact, computed by an existing `analytics`/`match_intelligence`
    function -- never derived or estimated here. Structurally the non-match-scoped
    counterpart of `investigation.models.EvidenceItem` (that model's `match_id` is
    required, which doesn't fit a player comparison or career story spanning many
    matches/seasons)."""

    evidence_id: str
    evidence_type: str
    entities: list[str] = Field(default_factory=list)
    """Display names of the player(s)/team(s)/match(es) this evidence concerns."""
    values: dict = Field(default_factory=dict)
    source_tool: str
    significance: str | None = None
    sample_size: int | None = None
    qualification_met: bool | None = None
    """None when no qualification threshold applies to this evidence at all (e.g. a
    plain run-count); True/False when one does (see `story.directions`/
    `analytics.qualification.DEFAULT_QUALIFICATIONS`)."""
    visualization_ref: str | None = None


class Claim(BaseModel):
    """A proof bundle (this phase's requirement 16): a statement plus the evidence
    that supports it AND, where it exists, the evidence that complicates it. Every
    numeric claim in `statement` must trace to `evidence_ids`' `Evidence.values` --
    enforced by `story.claims.validate_claims`, not merely by convention."""

    claim_id: str
    statement: str
    evidence_ids: list[str]
    counter_evidence_ids: list[str] = Field(default_factory=list)
    strength: str
    """"strong" | "moderate" | "limited" -- same qualitative convention as
    `investigation.models.Finding.strength`, never a fabricated confidence percentage."""
    limitations: list[str] = Field(default_factory=list)


class DimensionResult(BaseModel):
    """One evidence-backed comparison dimension (this phase's requirement 8) -- e.g.
    "death overs strike rate". `leader` is `None` when the evidence doesn't support a
    clear leader (a tie, or an undefined metric for every entity) -- never guessed."""

    dimension: str
    definition: str
    direction: str
    """"higher_better" | "lower_better" -- see `story.directions`."""
    metric_values: dict[str, float | int | None]
    """entity display name -> raw metric value."""
    leader: str | None
    delta: float | None = None
    """Only set when exactly two entities are compared and both values are defined
    (this phase's requirement 31: only calculate deltas when metrics are directly
    comparable)."""
    sample_sizes: dict[str, int] = Field(default_factory=dict)
    qualification_met: dict[str, bool] = Field(default_factory=dict)
    evidence_ids: list[str] = Field(default_factory=list)


class WeightProfile(BaseModel):
    """A named, fully transparent weighting of dimensions (this phase's requirement 9
    -- "never hide the weighting"). `weights` keys must be dimension names actually
    present in the comparison; values must be non-negative and sum to ~1.0 -- see
    `story.weighting.validate_weight_profile`."""

    name: str
    weights: dict[str, float]


class WeightedScore(BaseModel):
    """The result of applying one `WeightProfile` to a set of `DimensionResult`s.
    `normalization_note` documents exactly how raw metrics were rescaled (this
    phase's requirement 11 -- never hide the transformation); `contributions` exposes
    each entity's per-dimension contribution to its score so the computation is
    auditable, not a black box."""

    profile: WeightProfile
    normalization_note: str
    scores: dict[str, float]
    contributions: dict[str, dict[str, float]]
    """entity display name -> dimension -> that dimension's contribution to the score."""


class MetricCard(BaseModel):
    """A visualization-ready metric card (this phase's requirement 30) -- e.g. "Death
    Overs" with each entity's SR/boundary%/balls side by side."""

    title: str
    entity_values: dict[str, dict[str, float | int | str | None]]
    """entity display name -> {metric label: value}."""


class StorySection(BaseModel):
    """One reusable, frontend-renderable section (this phase's requirement 38) --
    headline, verdict, finding, evidence table, chart, caveat, or methodology."""

    kind: str
    """"headline" | "verdict" | "finding" | "evidence" | "chart" | "caveat" |
    "methodology"."""
    title: str | None = None
    body: str | None = None
    claim_ids: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    visualization_ref: str | None = None
    metric_cards: list[MetricCard] = Field(default_factory=list)


class StoryResult(BaseModel):
    """The machine-readable story contract (this phase's requirement 39) -- not
    tightly coupled to HTML; `story.report` is one consumer, a future frontend is
    another."""

    model_config = {"arbitrary_types_allowed": True}

    story_type: StoryType
    depth: AnswerDepth
    question: str
    headline: str
    conclusion: str
    """The evidence-backed verdict -- may explicitly state that no single winner is
    supported (this phase's requirement 7)."""
    sections: list[StorySection] = Field(default_factory=list)
    claims: list[Claim] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    dimension_results: list[DimensionResult] = Field(default_factory=list)
    weighted_score: WeightedScore | None = None
    visualization_recommendations: list[VisualizationRecommendation] = Field(default_factory=list)
    methodology: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    route: str = "deterministic"
    """"deterministic" | "ai" -- mirrors `investigation.models.InvestigationResult.route`."""
    subject_player_ids: list[str] = Field(default_factory=list)
    """Cricsheet ids of the player(s) the story is about (additive) -- lets a client
    show the right player image/profile link without matching on display names
    (CLAUDE.md rule 13)."""
    match_story: object | None = None
    """Set only for `StoryType.MATCH_STORY` -- the underlying Phase 9
    `investigation.models.InvestigationResult` this story was built from, preserved
    as-is rather than re-modeled (this phase's "extend, don't rebuild" instruction).
    Typed `object` here to avoid a hard import cycle; always an `InvestigationResult`
    in practice."""
