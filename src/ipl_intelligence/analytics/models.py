"""Structured Phase 3 analytics result models.

Every public analytics function returns one of these (never a formatted string, never
a bare dict/DataFrame) -- CLAUDE.md rule 5. Only stable, cross-cutting result shapes
are modeled here; internal SQL rows stay as tuples/DuckDB results inside the query
functions that produce them (task brief: "do not over-model every internal SQL row").
"""

from __future__ import annotations

from pydantic import BaseModel


class BattingStats(BaseModel):
    """Aggregate batting figures over whatever `AnalyticsFilters` scoped the query
    (career, a season, a venue, vs. an opponent, ...) -- see docs/ANALYTICS_SPEC.md
    "Phase 3: batting statistics" for the exact formulas."""

    player_id: str
    display_name: str

    matches: int
    innings: int
    not_outs: int
    runs: int
    balls_faced: int

    highest_score: int | None
    highest_score_is_not_out: bool | None

    average: float | None
    average_undefined_reason: str | None
    strike_rate: float | None
    strike_rate_undefined_reason: str | None

    fours: int
    sixes: int
    dot_balls: int
    dot_ball_percentage: float | None

    thirties_plus: int
    """Innings with score >= 30 (inclusive threshold count -- overlaps with fifties
    and hundreds; NOT a mutually-exclusive bucket). See docs/ANALYTICS_SPEC.md."""
    fifties: int
    """Innings with score in [50, 99] (standard scorecard convention: a century is
    reported under `hundreds`, not double-counted here). See docs/ANALYTICS_SPEC.md."""
    hundreds: int
    """Innings with score >= 100."""

    meets_qualification: bool = True
    """True unless returned from a leaderboard query with an unmet qualification
    threshold applied (docs/ANALYTICS_SPEC.md "Minimum sample size policy")."""


class BowlingStats(BaseModel):
    """Aggregate bowling figures over whatever `AnalyticsFilters` scoped the query --
    see docs/ANALYTICS_SPEC.md "Phase 3: bowling statistics"."""

    player_id: str
    display_name: str

    matches: int
    innings_bowled: int
    legal_balls: int
    overs_display: str
    runs_conceded: int
    wickets: int

    economy: float | None
    economy_undefined_reason: str | None
    average: float | None
    average_undefined_reason: str | None
    strike_rate: float | None
    strike_rate_undefined_reason: str | None

    dot_balls: int
    dot_ball_percentage: float | None
    fours_conceded: int
    sixes_conceded: int

    best_bowling_wickets: int | None
    best_bowling_runs_conceded: int | None
    best_bowling_match_id: str | None
    best_bowling_innings_number: int | None
    best_bowling_figures_display: str | None
    """e.g. "5/23" -- see docs/ANALYTICS_SPEC.md "Best bowling figures ranking" for
    the documented tie-break convention (most wickets, then fewest runs conceded)."""

    meets_qualification: bool = True


class PlayerInningsBatting(BaseModel):
    """One batting innings performance -- the building block for "best innings",
    "matches where a player scored 100+", etc. (Phase 4+ consumes this directly)."""

    player_id: str
    display_name: str
    match_id: str
    innings_number: int
    season_raw: str
    start_date: str
    team_id: str | None
    opponent_team_id: str | None
    venue_id: str

    runs: int
    balls_faced: int
    fours: int
    sixes: int
    strike_rate: float | None
    strike_rate_undefined_reason: str | None

    is_out: bool
    dismissal_kind: str | None


class PlayerInningsBowling(BaseModel):
    """One bowling innings (spell) performance -- the building block for "best
    spells", etc."""

    player_id: str
    display_name: str
    match_id: str
    innings_number: int
    season_raw: str
    start_date: str
    team_id: str | None
    opponent_team_id: str | None
    venue_id: str

    legal_balls: int
    overs_display: str
    runs_conceded: int
    wickets: int
    economy: float | None
    economy_undefined_reason: str | None
    figures_display: str
    """e.g. "3/24"."""


class Matchup(BaseModel):
    """The head-to-head record between one batter and one bowler (or a row in a
    matchup-discovery ranking) -- see docs/ANALYTICS_SPEC.md "Phase 4: batter-vs-
    bowler matchups". A pair that never faced each other returns a valid, all-zero
    `Matchup` (`balls=0`, rates `None`), never an error -- only an unknown player_id
    raises."""

    batter_id: str
    batter_display_name: str
    bowler_id: str
    bowler_display_name: str

    matches: int
    innings: int

    runs: int
    balls: int
    strike_rate: float | None
    strike_rate_undefined_reason: str | None

    dismissals: int
    """Dismissals of this batter CREDITED to this bowler (`is_bowler_wicket`) -- never
    every dismissal that happened while facing them (e.g. a run out is excluded)."""

    dot_balls: int
    dot_ball_percentage: float | None
    fours: int
    sixes: int
    boundary_runs: int
    """`fours * 4 + sixes * 6`."""

    sample_size: int
    """Always equal to `balls` -- exposed under its own name so a consumer can apply
    a qualification threshold without re-deriving it (matches the Phase 0 matchup
    contract's `sample_size` field)."""


class TeamRecord(BaseModel):
    """Aggregate match results for one team over whatever filters scoped the query
    (career, a season, ...) -- see docs/ANALYTICS_SPEC.md "Phase 3: team analytics"."""

    team_id: str
    display_name: str

    matches: int
    wins: int
    """Regulation wins PLUS ties resolved in this team's favor by a Super Over --
    see docs/ANALYTICS_SPEC.md "Phase 3: team match-result policy"."""
    losses: int
    """Regulation losses PLUS ties resolved against this team by a Super Over."""
    ties: int
    """UNRESOLVED ties only (no recorded Super-Over winner) -- 0 in the real dataset
    as of this policy's introduction; see `regulation_ties` for the raw source count."""
    no_results: int

    regulation_ties: int
    """Every match with `Match.result_special == "tie"`, regardless of whether a
    Super Over later resolved it -- the pre-policy tie count, preserved for
    traceability."""
    wins_via_super_over: int
    """Subset of `wins` that came from a regulation tie resolved by `eliminator_winner`."""
    losses_via_super_over: int
    """Subset of `losses` that came from a regulation tie resolved against this team."""

    win_percentage: float | None
    win_percentage_undefined_reason: str | None
    win_percentage_denominator_note: str
    """Documents exactly what the win_percentage denominator excludes (no-results)
    and includes (Super-Over-resolved ties, as wins) -- see docs/ANALYTICS_SPEC.md."""


class InningsTotalRecord(BaseModel):
    """One innings' total, for "highest/lowest team total", "highest successful
    chase", and similar record-style results (docs/ANALYTICS_SPEC.md "Phase 3: match
    records")."""

    match_id: str
    innings_number: int
    runs: int
    wickets: int
    overs_display: str
    batting_team_id: str | None
    batting_team: str
    bowling_team_id: str | None
    season_raw: str
    start_date: str
    venue_id: str


class MatchAggregateRunsRecord(BaseModel):
    """Combined runs across both main innings of a match (excludes Super Overs) --
    for "matches with aggregate runs >= X" style searches
    (`ipl_intelligence.analytics.search`)."""

    match_id: str
    season_raw: str
    start_date: str
    venue_id: str
    teams: list[str]
    total_runs: int
    first_innings_runs: int
    second_innings_runs: int


class VenueRecord(BaseModel):
    """Aggregate figures for one venue -- see docs/ANALYTICS_SPEC.md "Phase 3: venue
    analytics"."""

    venue_id: str
    display_name: str

    matches: int
    completed_innings: int
    average_first_innings_score: float | None
    highest_innings_total: int | None
    highest_innings_total_match_id: str | None
    lowest_completed_innings_total: int | None
    lowest_completed_innings_total_match_id: str | None
