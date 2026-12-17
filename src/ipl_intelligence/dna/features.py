"""Player DNA features -- every dimension is a function of the existing, rules-correct
`BattingStats` / `BowlingStats` rows that `batting_leaderboard` / `bowling_leaderboard`
already compute for every player in one grouped query (overall and per phase). No new
cricket aggregation is written here (CLAUDE.md rules 1, 14, 15); this module only
derives ratios from those rows, standardizes them across the qualified population and
caches the result per connection.

Definitions, minimum samples and rationale: docs/ANALYTICS_SPEC.md "Phase 15: Player DNA".
"""

from __future__ import annotations

import bisect
import statistics
from dataclasses import dataclass, field, replace
from typing import Callable

import duckdb

from ipl_intelligence.analytics.batting import batting_leaderboard
from ipl_intelligence.analytics.bowling import bowling_leaderboard
from ipl_intelligence.analytics.filters import AnalyticsFilters
from ipl_intelligence.analytics.models import BattingStats, BowlingStats
from ipl_intelligence.analytics.qualification import NO_QUALIFICATION

PHASES = ("powerplay", "middle", "death")

MIN_BALLS = {"batting": 500, "bowling": 500}
"""Overall sample a player needs for a DNA (balls faced / legal balls bowled, Super
Overs excluded). Below it the player gets no standardized profile and isn't in the
similarity population -- a style read off ~80 balls is noise, not DNA."""
MIN_PHASE_BALLS = 60
"""Minimum balls in a phase for that phase's rate dimension (10 overs' worth)."""
Z_CLIP = 3.0


@dataclass(frozen=True)
class DimensionSpec:
    key: str
    label: str
    group: str
    unit: str
    definition: str
    compute: Callable[[dict], float | None]
    """Takes {"all": row, "powerplay": row|None, "middle": row|None, "death": row|None}."""
    sample: Callable[[dict], int]
    minimum_sample: int = 0
    lower_word: str = "lower"
    higher_word: str = "higher"
    better: str | None = None
    """Phase 16: which direction is a strength -- "higher" / "lower" -- or None for a
    pure style dimension (six share, phase usage) that is neither. Set per role below."""


def _ratio(num: float, den: float, scale: float = 100.0) -> float | None:
    return (num / den) * scale if den else None


def _bat_balls(rows: dict, phase: str | None = None) -> int:
    row = rows["all"] if phase is None else rows.get(phase)
    return row.balls_faced if row is not None else 0


def _bowl_balls(rows: dict, phase: str | None = None) -> int:
    row = rows["all"] if phase is None else rows.get(phase)
    return row.legal_balls if row is not None else 0


def _phase_rate(phase: str, attr: str, balls: Callable[[dict, str | None], int]) -> Callable[[dict], float | None]:
    def compute(rows: dict) -> float | None:
        row = rows.get(phase)
        if row is None or balls(rows, phase) < MIN_PHASE_BALLS:
            return None
        return getattr(row, attr)

    return compute


def _share(phase: str, balls: Callable[[dict, str | None], int]) -> Callable[[dict], float | None]:
    return lambda rows: _ratio(balls(rows, phase), balls(rows, None))


PHASE_LABEL = {"powerplay": "Powerplay", "middle": "Middle-overs", "death": "Death-over"}
PHASE_OVERS = {"powerplay": "overs 1–6", "middle": "overs 7–15", "death": "overs 16–20"}

BATTING_DIMENSIONS: list[DimensionSpec] = [
    DimensionSpec("strike_rate", "Strike rate", "Scoring", "runs per 100 balls",
                  "Runs per 100 balls faced.", lambda r: r["all"].strike_rate, _bat_balls, 0, "slower", "faster"),
    DimensionSpec("average", "Batting average", "Scoring", "runs per dismissal",
                  "Runs per dismissal (undefined with no dismissals).", lambda r: r["all"].average, _bat_balls),
    DimensionSpec("boundary_percentage", "Boundary frequency", "Scoring", "% of balls faced",
                  "Fours and sixes hit per 100 balls faced.",
                  lambda r: _ratio(r["all"].fours + r["all"].sixes, r["all"].balls_faced), _bat_balls, 0, "less often", "more often"),
    DimensionSpec("six_share", "Six share of boundaries", "Scoring", "% of boundaries",
                  "Sixes as a share of all boundaries hit -- power versus placement.",
                  lambda r: _ratio(r["all"].sixes, r["all"].fours + r["all"].sixes), _bat_balls),
    DimensionSpec("dot_ball_percentage", "Dot-ball rate", "Scoring", "% of balls faced",
                  "Balls faced that produced no run for the batter, per 100.", lambda r: r["all"].dot_ball_percentage, _bat_balls),
    DimensionSpec("thirty_plus_rate", "30+ score rate", "Consistency", "% of innings",
                  "Innings of 30 or more per 100 innings.",
                  lambda r: _ratio(r["all"].thirties_plus, r["all"].innings), _bat_balls),
    # Conversion, not a raw 50+ rate: average, 30+ rate and 50+ rate move together and
    # would triple-weight one idea; the share of starts turned into fifties is distinct.
    DimensionSpec("conversion_rate", "Conversion of starts", "Consistency", "% of 30+ innings",
                  "Share of the player's 30+ innings that became 50+ (fifties + hundreds); undefined with no 30+ innings.",
                  lambda r: _ratio(r["all"].fifties + r["all"].hundreds, r["all"].thirties_plus), _bat_balls),
    *(
        DimensionSpec(f"{p}_strike_rate", f"{PHASE_LABEL[p]} strike rate", "Phase profile", "runs per 100 balls",
                      f"Strike rate in the {p} ({PHASE_OVERS[p]}); needs {MIN_PHASE_BALLS}+ balls in that phase.",
                      _phase_rate(p, "strike_rate", _bat_balls), lambda r, p=p: _bat_balls(r, p), MIN_PHASE_BALLS, "slower", "faster")
        for p in PHASES
    ),
    DimensionSpec("powerplay_share", "Powerplay usage", "Usage", "% of balls faced",
                  "Share of the player's balls faced in the powerplay (an opener's signature).",
                  _share("powerplay", _bat_balls), _bat_balls),
    DimensionSpec("death_share", "Death-over usage", "Usage", "% of balls faced",
                  "Share of the player's balls faced in the death overs (a finisher's signature).",
                  _share("death", _bat_balls), _bat_balls),
]

BOWLING_DIMENSIONS: list[DimensionSpec] = [
    DimensionSpec("economy", "Economy", "Control", "runs per over",
                  "Runs conceded (bowler-charged) per six legal balls.", lambda r: r["all"].economy, _bowl_balls, 0, "cheaper", "more expensive"),
    DimensionSpec("dot_ball_percentage", "Dot-ball rate", "Control", "% of legal balls",
                  "Legal balls that conceded no run, per 100.", lambda r: r["all"].dot_ball_percentage, _bowl_balls),
    DimensionSpec("boundary_percentage", "Boundaries conceded", "Control", "% of legal balls",
                  "Fours and sixes conceded per 100 legal balls.",
                  lambda r: _ratio(r["all"].fours_conceded + r["all"].sixes_conceded, r["all"].legal_balls), _bowl_balls, 0, "fewer", "more"),
    DimensionSpec("strike_rate", "Bowling strike rate", "Wicket-taking", "balls per wicket",
                  "Legal balls per bowler-credited wicket (lower = strikes more often).", lambda r: r["all"].strike_rate, _bowl_balls, 0, "strikes more often", "strikes less often"),
    DimensionSpec("average", "Bowling average", "Wicket-taking", "runs per wicket",
                  "Runs conceded per bowler-credited wicket.", lambda r: r["all"].average, _bowl_balls),
    *(
        DimensionSpec(f"{p}_economy", f"{PHASE_LABEL[p]} economy", "Phase profile", "runs per over",
                      f"Economy in the {p} ({PHASE_OVERS[p]}); needs {MIN_PHASE_BALLS}+ legal balls in that phase.",
                      _phase_rate(p, "economy", _bowl_balls), lambda r, p=p: _bowl_balls(r, p), MIN_PHASE_BALLS, "cheaper", "more expensive")
        for p in PHASES
    ),
    DimensionSpec("powerplay_share", "Powerplay usage", "Usage", "% of legal balls",
                  "Share of the bowler's legal balls bowled in the powerplay.", _share("powerplay", _bowl_balls), _bowl_balls),
    DimensionSpec("death_share", "Death-over usage", "Usage", "% of legal balls",
                  "Share of the bowler's legal balls bowled in the death overs.", _share("death", _bowl_balls), _bowl_balls),
]

DIMENSIONS = {"batting": BATTING_DIMENSIONS, "bowling": BOWLING_DIMENSIONS}

_BATTING_BETTER = {
    "strike_rate": "higher", "average": "higher", "boundary_percentage": "higher", "dot_ball_percentage": "lower",
    "thirty_plus_rate": "higher", "conversion_rate": "higher",
    "powerplay_strike_rate": "higher", "middle_strike_rate": "higher", "death_strike_rate": "higher",
}
_BOWLING_BETTER = {
    "economy": "lower", "dot_ball_percentage": "higher", "boundary_percentage": "lower", "strike_rate": "lower", "average": "lower",
    "powerplay_economy": "lower", "middle_economy": "lower", "death_economy": "lower",
}
# Per role: the two roles share dimension NAMES whose good direction differs
# (boundary_percentage, dot_ball_percentage, strike_rate, average).
BATTING_DIMENSIONS[:] = [replace(s, better=_BATTING_BETTER.get(s.key)) for s in BATTING_DIMENSIONS]
BOWLING_DIMENSIONS[:] = [replace(s, better=_BOWLING_BETTER.get(s.key)) for s in BOWLING_DIMENSIONS]



@dataclass
class DimensionStats:
    mean: float
    std: float
    median: float
    sorted_values: list[float]

    def percentile(self, value: float) -> float:
        """Share (0-100) of the population strictly below `value`, ties counted half."""
        lo = bisect.bisect_left(self.sorted_values, value)
        hi = bisect.bisect_right(self.sorted_values, value)
        return (lo + 0.5 * (hi - lo)) / len(self.sorted_values) * 100

    def z(self, value: float) -> float:
        if self.std == 0:
            return 0.0
        return max(-Z_CLIP, min(Z_CLIP, (value - self.mean) / self.std))


@dataclass
class Population:
    role: str
    rows: dict[str, dict]
    """player_id -> {"all": stats row, "powerplay": row|None, ...} for EVERY player
    with any record in this role."""
    values: dict[str, dict[str, float | None]] = field(default_factory=dict)
    """player_id -> dimension key -> value, for every player in `rows`."""
    eligible: set[str] = field(default_factory=set)
    stats: dict[str, DimensionStats] = field(default_factory=dict)
    """Per-dimension distribution over ELIGIBLE players only."""

    @property
    def dimensions(self) -> list[DimensionSpec]:
        return DIMENSIONS[self.role]

    def sample(self, player_id: str) -> int:
        rows = self.rows[player_id]
        return rows["all"].balls_faced if self.role == "batting" else rows["all"].legal_balls

    def z_vector(self, player_id: str) -> dict[str, float]:
        """Standard scores for the player's defined dimensions (eligible players only)."""
        out = {}
        for spec in self.dimensions:
            value = self.values[player_id].get(spec.key)
            if value is not None and spec.key in self.stats:
                out[spec.key] = self.stats[spec.key].z(value)
        return out


def _fetch(role: str, phase: str | None, connection) -> list[BattingStats] | list[BowlingStats]:
    filters = AnalyticsFilters(phase=phase)
    if role == "batting":
        return batting_leaderboard("runs", filters=filters, qualification=NO_QUALIFICATION, limit=1_000_000, connection=connection)
    return bowling_leaderboard("wickets", filters=filters, qualification=NO_QUALIFICATION, limit=1_000_000, connection=connection)


def build_population(role: str, connection: duckdb.DuckDBPyConnection) -> Population:
    rows: dict[str, dict] = {}
    for row in _fetch(role, None, connection):
        rows[row.player_id] = {"all": row, "powerplay": None, "middle": None, "death": None}
    for phase in PHASES:
        for row in _fetch(role, phase, connection):
            if row.player_id in rows:
                rows[row.player_id][phase] = row

    pop = Population(role=role, rows=rows)
    for pid, player_rows in rows.items():
        pop.values[pid] = {spec.key: spec.compute(player_rows) for spec in pop.dimensions}
        if pop.sample(pid) >= MIN_BALLS[role]:
            pop.eligible.add(pid)
    for spec in pop.dimensions:
        vals = sorted(v for pid in pop.eligible if (v := pop.values[pid][spec.key]) is not None)
        if len(vals) >= 2:
            pop.stats[spec.key] = DimensionStats(
                mean=statistics.fmean(vals), std=statistics.pstdev(vals), median=statistics.median(vals), sorted_values=vals,
            )
    return pop


_CACHE: dict[tuple[int, str], tuple[duckdb.DuckDBPyConnection, Population]] = {}


def population(role: str, connection: duckdb.DuckDBPyConnection) -> Population:
    """The role's population, built once per connection (8 grouped queries in total
    for both roles, ~1.5 s cold on the full dataset) and reused."""
    key = (id(connection), role)
    cached = _CACHE.get(key)
    if cached is not None and cached[0] is connection:
        return cached[1]
    pop = build_population(role, connection)
    if len(_CACHE) > 8:
        _CACHE.clear()
    _CACHE[key] = (connection, pop)
    return pop
