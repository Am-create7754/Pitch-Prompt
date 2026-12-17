"""Structured Match Centre results (CLAUDE.md rule 5): every number here is computed by
`matchcentre.analysis` from the rules-derived columns; nothing is formatted text except
the few scorecard strings cricket always shows as text (a dismissal like "c Nevill b
Siddle", over notation like "48.3")."""

from __future__ import annotations

from pydantic import BaseModel, Field


class PlayerRef(BaseModel):
    player_id: str | None
    name: str


class MatchHeader(BaseModel):
    match_id: str
    format: str
    """"Test" | "ODI" | "T20"."""
    gender: str
    event_name: str
    match_number: int | None = None
    match_type_number: int | None = None
    season: str
    dates: list[str]
    venue_id: str
    venue_name: str
    city: str | None = None
    teams: list[str]
    team_ids: list[str]
    toss_winner: str
    toss_decision: str
    result: str
    """Plain result line, e.g. "South Africa won by 177 runs"."""
    result_kind: str
    """"win" | "tie" | "draw" | "no result"."""
    winner: str | None = None
    outcome_method: str | None = None
    player_of_match: list[PlayerRef] = Field(default_factory=list)
    overs_scheduled: int | None = None


class BatterLine(BaseModel):
    player_id: str | None
    name: str
    order: int
    runs: int
    balls: int
    fours: int
    sixes: int
    strike_rate: float | None
    """None when no balls were faced (never 0 or infinity)."""
    dismissal: str
    """"c Nevill b Siddle", "not out", "retired hurt" ..."""
    not_out: bool


class BowlerLine(BaseModel):
    player_id: str | None
    name: str
    overs: str
    """Cricket notation from `rules.overs` ("18.4")."""
    legal_balls: int
    maidens: int
    runs: int
    wickets: int
    economy: float | None
    wides: int
    noballs: int
    dots: int


class FallOfWicket(BaseModel):
    wicket: int
    runs: int
    overs: str
    player_id: str | None
    name: str


class Partnership(BaseModel):
    wicket: int
    """The wicket this partnership was for (1 = opening stand)."""
    runs: int
    balls: int
    batter1: PlayerRef
    batter1_runs: int
    batter1_balls: int
    batter2: PlayerRef
    batter2_runs: int
    batter2_balls: int
    unbroken: bool


class PhaseLine(BaseModel):
    key: str
    label: str
    first_over: int
    """1-based, inclusive."""
    last_over: int | None
    """1-based, inclusive; None = to the end of the innings."""
    runs: int
    wickets: int
    legal_balls: int
    run_rate: float | None
    fours: int
    sixes: int
    dots: int


class OverLine(BaseModel):
    over: int
    """1-based."""
    runs: int
    wickets: int
    cumulative_runs: int
    cumulative_wickets: int
    bowlers: list[str]


class ScoringBreakdown(BaseModel):
    dots: int
    ones: int
    twos: int
    threes: int
    fours: int
    sixes: int
    other: int
    """Balls faced scoring 5 or 7+ off the bat (rare: overthrows, all-run fives)."""
    extras: int
    boundary_runs: int
    boundary_share: float | None
    """Share of the innings total scored in boundaries (0-1)."""


class Extras(BaseModel):
    byes: int = 0
    legbyes: int = 0
    wides: int = 0
    noballs: int = 0
    penalty: int = 0
    total: int = 0


class InningsAnalysis(BaseModel):
    innings_number: int
    batting_team: str
    batting_team_id: str
    bowling_team: str
    is_super_over: bool
    runs: int
    """Includes innings-level penalty runs."""
    wickets: int
    legal_balls: int
    overs: str
    run_rate: float | None
    declared: bool
    follow_on: bool
    target: int | None
    """Runs needed to win when this innings started (chases / a Test's 4th innings)."""
    target_balls: int | None
    """Limited-overs chase only: the (DLS-adjusted) balls available."""
    extras: Extras
    batting: list[BatterLine]
    bowling: list[BowlerLine]
    fall_of_wickets: list[FallOfWicket]
    partnerships: list[Partnership]
    phases: list[PhaseLine]
    overs_detail: list[OverLine]
    scoring: ScoringBreakdown


class BatterNow(BaseModel):
    player_id: str | None
    runs: int
    balls: int


class BowlerNow(BaseModel):
    player_id: str | None
    overs: str
    """Cricket notation from `rules.overs`."""
    legal_balls: int
    runs: int
    wickets: int


class ChaseNow(BaseModel):
    runs_needed: int
    balls_left: int | None
    """None in a Test (no over limit on the innings)."""
    required_rate: float | None


class TimelineBall(BaseModel):
    """One delivery of the replay, with the state AFTER it (all computed here)."""

    i: int
    innings: int
    over_label: str
    """Cricsheet's own `actual_delivery` label ("12.3")."""
    legal: bool
    batter_id: str | None
    non_striker_id: str | None
    bowler_id: str | None
    runs_batter: int
    extras: int
    total: int
    extra_type: str | None
    """"wd" | "nb" | "b" | "lb" | "pen" (first present), else None."""
    wicket: dict | None
    """{"player_id", "name", "kind", "text"} when a team wicket fell."""
    score: int
    wickets: int
    overs: str
    striker: BatterNow
    non_striker: BatterNow
    bowler: BowlerNow
    partnership_runs: int
    partnership_balls: int
    chase: ChaseNow | None
    events: list[str]
    """"four", "six", "wicket", "fifty", "hundred", "new_batter", "new_bowler",
    "partnership_50", "partnership_100", "team_<n>" ..."""


class CareerLine(BaseModel):
    matches: int
    innings: int
    runs: int | None = None
    average: float | None = None
    strike_rate: float | None = None
    highest: int | None = None
    hundreds: int | None = None
    fifties: int | None = None
    wickets: int | None = None
    economy: float | None = None
    bowling_average: float | None = None
    bowling_strike_rate: float | None = None
    """Balls per wicket (bowling) -- `strike_rate` above is the batting one."""
    best_bowling: str | None = None
    """"5/92" style, from `analytics.bowling` (best figures in one innings)."""


class PlayerCard(BaseModel):
    player_id: str
    name: str
    team: str
    format: str
    as_of: str
    """Career figures cover this format's international matches in Cricsheet's records
    BEFORE this date -- never including the match itself."""
    batting: CareerLine | None = None
    bowling: CareerLine | None = None
    first_match: bool = False
    """True when Cricsheet has no earlier match in this format for the player."""


class VenueProfile(BaseModel):
    venue_id: str
    name: str
    city: str | None
    format: str
    gender: str
    matches_before: int
    first_innings_average: float | None
    highest_total: int | None
    highest_total_team: str | None
    chasing_wins: int | None
    """Limited overs: matches won by the side batting second (decided matches only)."""
    decided_matches: int | None
    draws: int | None
    """Tests only."""


class Projection(BaseModel):
    """Historical comparables at one point of the match (Phase 18 projection model --
    docs/ANALYTICS_SPEC.md "Phase 18: comparables"): past innings of the same format and
    gender that reached a similar state, and what happened next. Never a model-invented
    probability: every number is a count of real past innings."""

    i: int
    """Timeline index this projection was taken at."""
    innings: int
    kind: str
    """"chase" (win/loss of the batting side) | "total" (final innings total) |
    "test_fourth" (win / draw / loss)."""
    comparables: int
    window: str
    """The similarity window used, in words."""
    won: int | None = None
    lost: int | None = None
    tied_or_drawn: int | None = None
    win_rate: float | None = None
    win_low: float | None = None
    win_high: float | None = None
    """Wilson 95% interval of the win rate."""
    total_p10: int | None = None
    total_p50: int | None = None
    total_p90: int | None = None
    current: str
    """The state it was taken at, in words."""


class MatchAnalysis(BaseModel):
    header: MatchHeader
    innings: list[InningsAnalysis]
    timeline: list[TimelineBall]
    players: dict[str, PlayerCard] = Field(default_factory=dict)
    venue: VenueProfile | None = None
    projections: list[Projection] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    """Plain-language data notes (coverage, rain-reduced, what isn't recorded)."""
    analysis_version: int = 1
