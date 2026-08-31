"""The structured query representation from docs/QUERY_ENGINE_SPEC.md, finalized as
concrete Pydantic models.

Two distinct models, matching the pipeline docs/QUERY_ENGINE_SPEC.md and this phase's
brief both call for:

- `StructuredQuery` -- what was asked. Entity fields (`player`, `batter`, `bowler`,
  `team`, `opponent_team`, `venue`) are RAW TEXT, not yet resolved to any id. This is
  the shape a future Phase 6 NLP layer produces (or a CLI/API caller building one by
  hand today).
- `CanonicalQuery` -- what it resolved to. The same shape with every entity field
  replaced by a canonical id, ready for routing/execution. Only `pipeline.py` produces
  one of these (via `build_canonical_query`), and only after every entity resolved
  cleanly and validation passed.

Deliberately NOT included anywhere in this module: a free-form SQL/expression field,
or any way to name an arbitrary Python callable. The only executable surface is the
fixed `QueryIntent` enum dispatched through `registry.py` -- see docs/ANALYTICS_SPEC.md
and this phase's "safety boundary" requirement.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel


class QueryIntent(str, Enum):
    PLAYER_STATS = "player_stats"
    """One player's batting or bowling stats (career, or scoped by any filter below).
    `PLAYER_VS_TEAM`/`PLAYER_AT_VENUE` are the same underlying operation with a
    required opponent/venue -- see docs/ANALYTICS_SPEC.md "Phase 5: query operations"
    for why they're kept as distinct intents despite sharing a handler."""
    PLAYER_VS_TEAM = "player_vs_team"
    PLAYER_AT_VENUE = "player_at_venue"
    MATCHUP = "matchup"
    MATCHUP_DISCOVERY = "matchup_discovery"
    """Ranked opponents for ONE fixed player -- "which bowlers dismissed X most",
    "which batters scored most against Y" -- added in Phase 6 to route
    `analytics.matchups.batter_vs_bowlers`/`bowler_vs_batters`, which existed since
    Phase 4 but had no Phase 5 intent (see docs/DECISIONS.md "Phase 6: matchup
    discovery intent")."""
    LEADERBOARD = "leaderboard"
    COMPARE_PLAYERS = "compare_players"
    RECORD_SEARCH = "record_search"


class DiscoveryRole(str, Enum):
    """Which side of a `MATCHUP_DISCOVERY` query the resolved `player` fills -- the
    fixed player, ranked against every opponent on the other side."""

    BATTER = "batter"
    BOWLER = "bowler"


class StatType(str, Enum):
    BATTING = "batting"
    BOWLING = "bowling"


class RankingDirection(str, Enum):
    ASC = "asc"
    DESC = "desc"


class Ranking(BaseModel):
    """Sort/limit for a LEADERBOARD (or matchup-discovery) intent. `direction` is
    optional -- when unset, the underlying leaderboard/matchup function's own documented
    default applies (e.g. economy ranks ascending, runs ranks descending) rather than
    this layer guessing or hardcoding a direction per metric a second time."""

    metric: str
    direction: RankingDirection | None = None
    limit: int = 10


class SearchTarget(str, Enum):
    """Which Phase 4 search function a RECORD_SEARCH intent targets -- the various
    record-search questions ("innings with runs >= X", "team totals >= X", "successful
    chases >= X", ...) aren't interchangeable, so this says which one explicitly rather
    than trying to infer it from which `SearchThresholds` fields happen to be set."""

    BATTING_INNINGS = "batting_innings"
    BOWLING_INNINGS = "bowling_innings"
    TEAM_TOTALS = "team_totals"
    SUCCESSFUL_CHASES = "successful_chases"
    MATCH_AGGREGATE_RUNS = "match_aggregate_runs"


class SearchThresholds(BaseModel):
    """Conditions for a RECORD_SEARCH intent -- maps directly onto
    `ipl_intelligence.analytics.search`'s function parameters. At least one threshold
    must be set (an unconditional "search" isn't a meaningful search) -- enforced by
    validation, not here, so the reason is reported uniformly with every other
    validation failure."""

    min_runs: int | None = None
    min_strike_rate: float | None = None
    min_balls_faced: int | None = None
    min_wickets: int | None = None
    max_runs_conceded: int | None = None
    min_total_runs: int | None = None


class StructuredQuery(BaseModel):
    """What was asked -- entity fields are raw text, resolved later by
    `resolution.py`/`pipeline.py`. Never executed directly."""

    intent: QueryIntent
    stat_type: StatType | None = None

    player: str | None = None
    """Raw text player reference -- PLAYER_STATS/PLAYER_VS_TEAM/PLAYER_AT_VENUE."""
    players: list[str] | None = None
    """Raw text player references -- COMPARE_PLAYERS (2 or more)."""
    batter: str | None = None
    """Raw text batter reference -- MATCHUP."""
    bowler: str | None = None
    """Raw text bowler reference -- MATCHUP."""
    discovery_role: DiscoveryRole | None = None
    """MATCHUP_DISCOVERY only -- whether `player` is the fixed batter (ranking
    bowlers faced) or the fixed bowler (ranking batters bowled to)."""

    team: str | None = None
    opponent_team: str | None = None
    venue: str | None = None
    season: str | None = None
    phase: str | None = None
    date_from: str | None = None
    date_to: str | None = None
    include_super_overs: bool = False

    metric: str | None = None
    """Raw/aliased metric name (e.g. "SR") -- LEADERBOARD, and to pick a
    matchup-discovery ranking metric. Normalized by `normalize.py`."""
    ranking: Ranking | None = None
    min_sample_size: int | None = None
    """Overrides the operation's default qualification threshold for the primary
    sample-size dimension (balls faced for batting, legal balls/wickets for bowling --
    see `registry.py` for which dimension applies per operation)."""

    search_target: SearchTarget | None = None
    search_thresholds: SearchThresholds | None = None


class CanonicalQuery(BaseModel):
    """What it resolved to -- every entity is a canonical id, ready for
    `pipeline.execute_query` to route through `registry.py`. Only ever constructed by
    `pipeline.build_canonical_query` after successful resolution and validation."""

    intent: QueryIntent
    stat_type: StatType | None = None

    player_id: str | None = None
    player_ids: list[str] | None = None
    batter_id: str | None = None
    bowler_id: str | None = None
    discovery_role: DiscoveryRole | None = None

    team_id: str | None = None
    opponent_team_id: str | None = None
    venue_id: str | None = None
    season: str | None = None
    phase: str | None = None
    date_from: str | None = None
    date_to: str | None = None
    include_super_overs: bool = False

    metric: str | None = None
    ranking: Ranking | None = None
    min_sample_size: int | None = None
    search_target: SearchTarget | None = None
    search_thresholds: SearchThresholds | None = None


class EntityCandidate(BaseModel):
    """One possible match for an ambiguous entity reference -- see `resolution.py`."""

    id: str
    display_name: str
    context: str | None = None
    """Extra disambiguating detail, when available (e.g. a venue's city, or a season
    range distinguishing two same-abbreviation team eras)."""


class ResolutionStatus(str, Enum):
    """Entity resolution is first-class, not a boolean success/fail -- see
    `resolution.py`."""

    RESOLVED = "resolved"
    AMBIGUOUS = "ambiguous"
    NOT_FOUND = "not_found"


class EntityResolution(BaseModel):
    """The result of resolving one raw text reference (a player, team, or venue
    name) against a canonical identity table."""

    status: ResolutionStatus
    query_text: str
    resolved: EntityCandidate | None = None
    """Set only when `status == RESOLVED`."""
    candidates: list[EntityCandidate] = []
    """Set only when `status == AMBIGUOUS` -- every plausible match, so a caller can
    ask the user which one they meant."""


class QueryErrorCode(str, Enum):
    """Every reason a query can fail to reach execution -- the public, structured
    error contract (docs/QUERY_ENGINE_SPEC.md: "A structured intent that fails
    validation... returns a structured validation-error result"). A future CLI/API/AI
    layer branches on `code`, never on parsing a Python exception message."""

    AMBIGUOUS_PLAYER = "ambiguous_player"
    PLAYER_NOT_FOUND = "player_not_found"
    AMBIGUOUS_TEAM = "ambiguous_team"
    TEAM_NOT_FOUND = "team_not_found"
    AMBIGUOUS_VENUE = "ambiguous_venue"
    VENUE_NOT_FOUND = "venue_not_found"
    INVALID_SEASON = "invalid_season"
    INVALID_PHASE = "invalid_phase"
    UNSUPPORTED_METRIC = "unsupported_metric"
    MISSING_REQUIRED_FIELD = "missing_required_field"
    INCOMPATIBLE_FIELDS = "incompatible_fields"
    INVALID_QUALIFICATION = "invalid_qualification"
    UNSUPPORTED_OPERATION = "unsupported_operation"


class QueryError(BaseModel):
    code: QueryErrorCode
    message: str
    field: str | None = None
    """Which `StructuredQuery` field the error concerns, when applicable (e.g.
    "player", "batter", "season")."""
    candidates: list[EntityCandidate] | None = None
    """Populated for AMBIGUOUS_* codes."""


class QueryStatus(str, Enum):
    SUCCESS = "success"
    ERROR = "error"


class QueryResult(BaseModel):
    """The uniform envelope every `pipeline.execute_query` call returns. `data` holds
    whatever structured Phase 3/4 analytics model the routed operation produced
    (`BattingStats`, `list[Matchup]`, `TeamRecord`, ...) -- left untyped deliberately:
    modeling a discriminated union of every possible analytics result type here would
    duplicate types already defined in `ipl_intelligence.analytics.models` for no
    benefit (docs/DECISIONS.md)."""

    model_config = {"arbitrary_types_allowed": True}

    status: QueryStatus
    data: object | None = None
    error: QueryError | None = None
    canonical_query: CanonicalQuery | None = None
    """The resolved query that was actually executed, when successful -- lets a
    caller see exactly which ids/filters produced `data`."""
