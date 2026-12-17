"""Player DNA result contracts. Every number here is computed deterministically from
the existing analytics layer (docs/ANALYTICS_SPEC.md "Phase 15: Player DNA"); the
models only carry values, their provenance and plain-language explanations."""

from __future__ import annotations

from pydantic import BaseModel, Field


class DnaDimension(BaseModel):
    key: str
    """e.g. "death_strike_rate"."""
    label: str
    """e.g. "Death-over strike rate"."""
    group: str
    """"Scoring" | "Consistency" | "Phase profile" | "Usage" | "Wicket-taking" | "Control"."""
    unit: str
    """How to read `value`: "runs per 100 balls", "% of balls faced", ..."""
    definition: str
    value: float | None
    """None when the player's sample for this dimension is below its minimum (see
    `sample` / `minimum_sample`) or the quantity is undefined (e.g. no dismissals)."""
    sample: int
    """Balls (faced or legal balls bowled) behind this value."""
    minimum_sample: int
    percentile: float | None = None
    """Share (0-100) of the qualified population with a LOWER value -- a position in
    the distribution, not a quality judgement (a low economy percentile is economical)."""
    z: float | None = None
    """Standard score within the qualified population (clipped to +-3)."""
    population_median: float | None = None
    standing: str | None = None
    """The percentile in words, in the dimension's own direction: "cheaper than 94%",
    "faster than 81%" -- so a low economy percentile never reads as a bad rank."""
    missing_reason: str | None = None


class PlayerDNA(BaseModel):
    player_id: str
    display_name: str
    role: str
    """"batting" | "bowling" -- a DNA is only ever compared with the same role's."""
    eligible: bool
    """False when the player's overall sample is below the role's minimum -- then no
    dimensions are standardized and the player isn't in the similarity population."""
    eligibility_reason: str | None = None
    sample: int
    """Balls faced (batting) or legal balls bowled (bowling), Super Overs excluded."""
    minimum_sample: int
    matches: int
    population_size: int
    """How many qualified players of this role the percentiles/z-scores are relative to."""
    dimensions: list[DnaDimension] = Field(default_factory=list)
    traits: list[str] = Field(default_factory=list)
    """The player's most distinctive dimensions, in words, each with its value and
    percentile (deterministic templates, no AI)."""


class DimensionContrast(BaseModel):
    key: str
    label: str
    unit: str
    value_a: float
    value_b: float
    percentile_a: float | None
    percentile_b: float | None
    population_median: float | None
    z_gap: float
    """|z_a - z_b| in population standard deviations."""
    contribution: float
    """This dimension's share of the cosine similarity (z_a * z_b / (|a| |b|))."""
    text: str


class SimilarPlayer(BaseModel):
    player_id: str
    display_name: str
    role: str
    similarity: float
    """Cosine similarity of the two standardized DNA vectors over their shared
    dimensions: 1 = identical shape of profile, 0 = unrelated, -1 = opposite."""
    typical_gap: float
    """Root-mean-square z difference over the shared dimensions (population standard
    deviations) -- how far apart the actual numbers are, which cosine alone ignores."""
    shared_dimensions: int
    total_dimensions: int
    shared_traits: list[DimensionContrast] = Field(default_factory=list)
    """Dimensions that pull the similarity UP: both players on the same side of the
    population average, far from it."""
    differences: list[DimensionContrast] = Field(default_factory=list)
    """Dimensions where the two differ most (largest z gap)."""
    explanation: str


class DnaComparison(BaseModel):
    role: str
    a: PlayerDNA
    b: PlayerDNA
    similarity: SimilarPlayer | None
    """None when either player isn't eligible for this role's DNA."""
    note: str | None = None


class DnaReport(BaseModel):
    """Everything the Player DNA view needs for one player."""

    player_id: str
    display_name: str
    primary_role: str | None
    dna: dict[str, PlayerDNA]
    """role -> DNA, for every role the player has any record in."""
    similar: dict[str, list[SimilarPlayer]] = Field(default_factory=dict)
    """role -> most similar qualified players (only for eligible roles)."""
    archetypes: dict[str, "ArchetypeMembership"] = Field(default_factory=dict)
    """Phase 16: role -> the player's discovered archetype (eligible roles only)."""
    method: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Phase 16: archetypes, strengths/weaknesses, cross-feature search
# ---------------------------------------------------------------------------


class FactorScore(BaseModel):
    key: str
    label: str
    score: float
    """Mean z-score of the factor's dimensions (sign-adjusted so + reads as the label)."""


class ArchetypeFeature(BaseModel):
    key: str
    label: str
    unit: str
    centre_z: float
    members_mean: float | None
    population_median: float | None
    direction: str
    """"above" / "below" the qualified average."""


class Archetype(BaseModel):
    id: str
    role: str
    name: str
    """Generated from `factors` by the documented naming rule -- never hand-assigned."""
    size: int
    factors: list[FactorScore]
    defining_features: list[ArchetypeFeature]
    exemplars: list[dict]
    """The members closest to the archetype's centre: {player_id, display_name}."""
    cohesion: float
    """Mean distance of members to the centre (standard deviations)."""


class ArchetypeMembership(BaseModel):
    archetype: Archetype
    distance: float
    clear: bool
    nearest_other: str
    nearest_other_id: str
    fit_text: str


class ArchetypeCatalog(BaseModel):
    role: str
    k: int
    silhouette_by_k: dict[int, float]
    """Mean silhouette per candidate k (the chosen k has the highest)."""
    population_size: int
    archetypes: list[Archetype]
    method: list[str] = Field(default_factory=list)


class Finding(BaseModel):
    """One strength or weakness, with the numbers that justify it."""

    kind: str
    """"weakness" | "strength"."""
    area: str
    """"phase" | "profile" | "dismissal" | "matchup"."""
    title: str
    dimension_key: str | None = None
    """The DNA dimension this finding is about (for cross-feature queries), if any."""
    metric: str
    unit: str
    player_value: float
    reference_value: float
    reference_label: str
    """e.g. "qualified batters' median", "the player's career rate", "qualified batters' share"."""
    sample: int
    sample_unit: str
    percentile: float | None = None
    test_statistic: float | None = None
    """z of the one-sided test used (dismissal/matchup findings), else None."""
    p_value: float | None = None
    """Bonferroni-adjusted one-sided p-value across every comparison of the same kind
    made for this player (dismissal types / matchups), else None."""
    strength: str
    """"strong" | "moderate" -- never below: smaller evidence isn't reported."""
    evidence: str
    """The finding in words, with the numbers."""


class WeaknessReport(BaseModel):
    player_id: str
    display_name: str
    role: str
    eligible: bool
    eligibility_reason: str | None = None
    archetype: ArchetypeMembership | None = None
    strengths: list[Finding] = Field(default_factory=list)
    weaknesses: list[Finding] = Field(default_factory=list)
    checked: list[str] = Field(default_factory=list)
    """Every area examined, so an empty weakness list reads as "checked, none found"."""
    method: list[str] = Field(default_factory=list)


class StrongerCandidate(BaseModel):
    player_id: str
    display_name: str
    similarity: float
    typical_gap: float
    value: float
    """The candidate's value on the target dimension."""
    percentile: float | None
    gain_z: float
    """How much better than the subject on that dimension, in standard deviations."""
    explanation: str


class StrongerSearch(BaseModel):
    """ "players similar to X but stronger in X's weakest area" """

    player_id: str
    display_name: str
    role: str
    target: Finding | None
    """The weakness searched on (the strongest one that maps to a DNA dimension)."""
    target_dimension_label: str | None = None
    subject_value: float | None = None
    candidates: list[StrongerCandidate] = Field(default_factory=list)
    pool_size: int = 0
    """How many most-similar players were searched."""
    note: str | None = None


DnaReport.model_rebuild()
