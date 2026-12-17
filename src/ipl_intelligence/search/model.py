"""The typed, serializable Cricket Query AST (Phase 13 requirement 4).

`CricketQuery` is the ONE thing every layer agrees on: the deterministic parser
(`parser.py`), the optional AI-assisted parser (`ai_parser.py`), the validator
(`validator.py`), and the safe executor (`executor.py`) all produce/consume exactly
this Pydantic model -- so an AI-parsed query passes through the SAME validation an
NL-parsed one does (Phase 13 requirement 8: "AST MUST PASS THE SAME VALIDATOR").

Deliberately NOT a general database query language (section 3 of the brief): no raw
field/table names, no free-form expressions -- every `Condition.field` must be a name
registered in `registry.CONDITION_REGISTRY`, checked by `validator.validate_query`.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class SearchTarget(str, Enum):
    """What kind of thing a search returns one row per -- see brief section 3."""

    MATCH = "match"
    INNINGS = "innings"
    """One team's innings in one match (team totals, chase innings, ...)."""
    PLAYER_INNINGS = "player_innings"
    """One player's batting or bowling performance in one innings -- `role`
    disambiguates which (see `CricketQuery.role`)."""
    BATTER = "batter"
    """Career/aggregate batting search across players (e.g. "batters with 500+ death
    runs and SR > 170")."""
    BOWLER = "bowler"
    MATCHUP = "matchup"
    """One batter-vs-bowler pairing's aggregate record."""
    PARTNERSHIP = "partnership"
    TEAM_INNINGS = "team_innings"
    """Alias-shaped like INNINGS but scoped to team-total-style conditions -- kept
    distinct per the brief's target list; the executor treats it identically to
    INNINGS (both read `innings_state`)."""


class ComparisonOp(str, Enum):
    EQ = "="
    NE = "!="
    GT = ">"
    GTE = ">="
    LT = "<"
    LTE = "<="
    BETWEEN = "between"
    IN = "in"


class LogicalOp(str, Enum):
    AND = "and"
    OR = "or"


class Checkpoint(BaseModel):
    """A single bounded temporal/state primitive (brief section 16) -- exactly one
    field set. Generalizes every example in the brief ("score after 20 balls",
    "wickets before score 50", "required rate at over 15") as ONE mechanism rather
    than a bespoke condition per phrasing."""

    after_balls: int | None = None
    """State after this many legal balls faced (by the batter, for PLAYER_INNINGS)."""
    after_over: int | None = None
    """State after this (0-indexed) over completes, for MATCH/INNINGS-level fields."""
    before_score: int | None = None
    """State at the point the innings/batter LAST had fewer runs than this -- used
    for "wickets lost before reaching score X"."""
    at_over: int | None = None
    """State AT this specific over boundary (e.g. required_run_rate at_over=15)."""

    def is_set(self) -> bool:
        return any(v is not None for v in (self.after_balls, self.after_over, self.before_score, self.at_over))


class Condition(BaseModel):
    field: str
    """Must name an entry in `registry.CONDITION_REGISTRY` -- validated, never a raw
    column/table name (brief section 5/6)."""
    op: ComparisonOp
    value: float | int | str | bool | list[str] | list[float] | list[int] | None = None
    value2: float | int | None = None
    """Upper bound for `ComparisonOp.BETWEEN` only."""
    checkpoint: Checkpoint | None = None
    """Set only for a temporal/state condition (brief section 16) -- e.g. "wickets
    lost before score 50" is `Condition(field="wickets", op=GTE, value=3,
    checkpoint=Checkpoint(before_score=50))`. Absent (`None`) means the condition
    applies to the target's FINAL/aggregate value."""


class SortSpec(BaseModel):
    field: str
    direction: str = "desc"
    """"asc" | "desc\""""


class CricketQuery(BaseModel):
    """The canonical, serializable representation of one cricket search -- produced
    by `parser.py`/`ai_parser.py`, checked by `validator.py`, executed by
    `executor.py`. Serializes via `.model_dump_json()`/`.model_validate_json()`
    (brief section 31 -- no custom serialization needed)."""

    target: SearchTarget
    role: str | None = None
    """"batting" | "bowling" -- disambiguates PLAYER_INNINGS/role-ambiguous
    conditions; irrelevant for other targets."""
    conditions: list[Condition] = Field(default_factory=list)
    logic: LogicalOp = LogicalOp.AND
    """Applied uniformly across every condition in `conditions` -- ONE logic operator
    per query (brief section 3's "AND/OR composition", not a general boolean tree;
    every real example in the brief is a plain conjunction)."""

    # Entity/scope filters -- raw text, resolved at execution time via
    # query_engine.resolution (same pattern as query_engine.model.StructuredQuery),
    # never assumed pre-resolved by the parser.
    player: str | None = None
    batter: str | None = None
    bowler: str | None = None
    team: str | None = None
    opponent_team: str | None = None
    venue: str | None = None
    season: str | None = None
    phase: str | None = None
    date_from: str | None = None
    date_to: str | None = None

    innings: int | None = None
    """1 = batting first, 2 = chasing -- restricts MATCH/INNINGS/TEAM_INNINGS rows and
    Detective matches to that innings ("chases with a partnership rescue")."""

    pattern: str | None = None
    """Set only for a Cricket Detective search -- a `patterns.PatternType` value.
    Composes with every filter/condition above (brief section 15): match-level
    conditions are checked against the innings the pattern was found in."""
    min_pattern_strength: float | None = None
    pattern_thresholds: dict[str, float | int] | None = None
    """Overrides for `patterns.PatternThresholds` fields (e.g.
    `{"collapse_min_wickets": 5}`) -- validated against that model's fields and
    bounds; unknown keys are rejected."""

    min_sample_size: int | None = None
    sort: SortSpec | None = None
    limit: int = 20

    def model_dump_summary(self) -> dict:
        """A compact, human-oriented dict for `service.QueryInterpretation` (brief
        section 10: "I interpreted your question as...") -- never chain-of-thought,
        just the AST itself in a friendlier shape."""
        return self.model_dump(exclude_none=True, mode="json")


class SearchWarningCode(str, Enum):
    UNSUPPORTED_CONDITION = "unsupported_condition"
    AMBIGUOUS_ENTITY = "ambiguous_entity"
    INVALID_QUERY = "invalid_query"
    QUERY_TOO_COMPLEX = "query_too_complex"
    NO_RESULTS = "no_results"
    AI_PARSER_UNAVAILABLE = "ai_parser_unavailable"
    INSUFFICIENT_SAMPLE = "insufficient_sample"
    TRUNCATED = "truncated"
    """More items matched than `limit` returned -- `total_count` says how many."""


class SearchError(BaseModel):
    code: SearchWarningCode
    message: str
    candidates: list[str] = Field(default_factory=list)
    """Display names, populated only for `AMBIGUOUS_ENTITY`."""


class ResultMetric(BaseModel):
    """One measured value backing a result item's inclusion -- e.g.
    `{"field": "target_runs", "value": 184}`."""

    field: str
    value: float | int | str | bool


class SearchResultItem(BaseModel):
    """One row of a Universal Search result -- brief section 19: "stable entity IDs,
    display labels, metrics explaining match, evidence references, navigation
    target."""

    entity_id: str
    """A stable id: match_id, player_id, or a composite ("match_id:innings_number")
    -- never a display-only string."""
    display_label: str
    match_id: str | None = None
    innings_number: int | None = None
    metrics: list[ResultMetric] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    """References into `SearchResponse.evidence` -- never inline-duplicated."""
    navigation_target: str | None = None
    """A frontend route, e.g. "/matches/1082591" -- set when the item has one."""
    pattern_strength: float | None = None
    """Set only when this item matched via a Detective `pattern` -- see
    `patterns.PatternMatch.strength`."""
    summary: str | None = None
    """One deterministic line describing the matched item (e.g. "RCB: 120/2 → 137/6
    (4 wickets for 17 runs, overs 13-16)")."""
    why_matched: list[str] = Field(default_factory=list)
    """Each rule this item satisfied, stated with its measured value(s)."""
    timeline: list[dict] = Field(default_factory=list)
    """Detective only: `patterns.TimelineStep` dicts -- the score states proving it."""
    result: str | None = None
    """Outcome for the relevant batting side ("won", "lost", ...), when known."""


class QueryInterpretation(BaseModel):
    """Brief section 10 -- structured, never prose-only, "I interpreted your question
    as..." -- rendered by the frontend, never exposing chain-of-thought."""

    target: SearchTarget
    conditions_described: list[str]
    """One human-readable line per condition/filter/pattern, e.g. "chase target >=
    180", "team = Royal Challengers Bangalore", "pattern: collapse and recovery"."""
    sort_described: str | None = None
    source: str
    """"deterministic" | "ai_assisted" -- which parser produced this AST."""


class SearchResponse(BaseModel):
    """The top-level Universal Search / Detective result contract (brief section 19)
    -- what `service.run_search`/`run_detective` return, and what `/api/search`/
    `/api/detective` serialize directly."""

    query: CricketQuery
    interpretation: QueryInterpretation
    result_count: int
    """How many items are returned (after `limit`)."""
    total_count: int = 0
    """How many items matched in total, before `limit` -- never hidden."""
    items: list[SearchResultItem] = Field(default_factory=list)
    evidence: dict[str, dict] = Field(default_factory=dict)
    """evidence_id -> `investigation.models.EvidenceItem` (as a plain dict)."""
    visualizations: dict[str, dict] = Field(default_factory=dict)
    """spec_type -> `visualization.spec.VisualizationSpec` (as a plain dict)."""
    warnings: list[SearchError] = Field(default_factory=list)
    errors: list[SearchError] = Field(default_factory=list)
