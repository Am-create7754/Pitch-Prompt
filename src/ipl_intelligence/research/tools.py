"""The research agent's tool layer: a fixed allowlist of thin adapters over EXISTING
capabilities (Phases 3-16). Each tool validates its arguments with a Pydantic model
before running, and none takes SQL, a table or a column name -- the database is only
reached through the functions named in `source`. No cricket statistic is computed here.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Literal

import duckdb
from pydantic import BaseModel, Field, ValidationError

from ipl_intelligence.analytics.batting import batting_leaderboard, list_batting_innings
from ipl_intelligence.analytics.comparisons import batting_by_season
from ipl_intelligence.analytics.filters import AnalyticsFilters
from ipl_intelligence.analytics.qualification import NO_QUALIFICATION

_DATE = r"^\d{4}-\d{2}-\d{2}$"
Phase = Literal["powerplay", "middle", "death"]


class ToolError(Exception):
    pass


@dataclass
class ToolOutput:
    data: object
    summary: str
    matches_rebuilt: int = 0


# ---------------------------------------------------------------------------
# Argument schemas
# ---------------------------------------------------------------------------


class InningsScanArgs(BaseModel):
    team_ids: list[str] = Field(default_factory=list, max_length=4)
    """Empty = every team (the league baseline)."""
    date_from: str | None = Field(default=None, pattern=_DATE)
    date_to: str | None = Field(default=None, pattern=_DATE)
    chases_only: bool = False


class MatchIdsArgs(BaseModel):
    match_ids: list[str] = Field(max_length=1500)


class DetectiveArgs(BaseModel):
    pattern: Literal["collapse", "late_collapse", "partnership_rescue", "recovery", "chase_pressure_spike", "successful_comeback"]
    match_ids: list[str] = Field(max_length=1500)


class PlayerPhaseArgs(BaseModel):
    player_id: str = Field(max_length=20)
    phase: Phase | None = None
    date_from: str | None = Field(default=None, pattern=_DATE)
    date_to: str | None = Field(default=None, pattern=_DATE)


class PlayerTrendArgs(BaseModel):
    player_id: str = Field(max_length=20)
    phase: Phase | None = None


class LeaguePhaseArgs(BaseModel):
    phase: Phase | None = None
    date_from: str | None = Field(default=None, pattern=_DATE)
    date_to: str | None = Field(default=None, pattern=_DATE)


class TeamBattersArgs(BaseModel):
    team_ids: list[str] = Field(min_length=1, max_length=4)
    phase: Phase | None = None
    date_from: str | None = Field(default=None, pattern=_DATE)
    date_to: str | None = Field(default=None, pattern=_DATE)


class StrongerArgs(BaseModel):
    player_id: str = Field(max_length=20)
    role: Literal["batting", "bowling"] = "batting"
    dimension: str | None = Field(default=None, max_length=40)


class InvestigateArgs(BaseModel):
    match_id: str = Field(max_length=20)
    team: str = Field(max_length=60)


# ---------------------------------------------------------------------------
# Implementations (each a call into an existing module)
# ---------------------------------------------------------------------------


def _innings_scan(a: InningsScanArgs, con) -> ToolOutput:
    from ipl_intelligence.search.executor import Scope, candidate_innings_rows
    from ipl_intelligence.search.model import CricketQuery, SearchTarget

    query = CricketQuery(target=SearchTarget.INNINGS, date_from=a.date_from, date_to=a.date_to)
    rows = candidate_innings_rows(query, con, Scope(team_ids=a.team_ids or None))
    # Full 20-over matches with a result only: a rain-reduced chase (target set for
    # fewer overs) or a no-result has no comparable phase shape.
    reduced = {r["match_id"] for r in rows if r["target_overs"] is not None and float(r["target_overs"]) < 20}
    rows = [r for r in rows if r["match_id"] not in reduced and r["result"] in ("win", "loss", "tie")]
    if a.team_ids:
        rows = [r for r in rows if r["batting_team_id"] in a.team_ids]
    if a.chases_only:
        rows = [r for r in rows if r["innings_number"] == 2]
    return ToolOutput(rows, f"{len(rows)} innings" + (" (chases)" if a.chases_only else ""))


def _phase_profiles(a: MatchIdsArgs, con) -> ToolOutput:
    from ipl_intelligence.search.patterns import get_match_facts, uncached_match_count

    rebuilt = uncached_match_count(a.match_ids, con)
    facts = get_match_facts(a.match_ids, con)
    return ToolOutput({m: f.innings for m, f in facts.items()}, f"phase profiles for {len(facts)} matches", matches_rebuilt=rebuilt)


def _detective(a: DetectiveArgs, con) -> ToolOutput:
    from ipl_intelligence.search.patterns import PatternType, scan_patterns, uncached_match_count

    rebuilt = uncached_match_count(a.match_ids, con)
    found = scan_patterns(PatternType(a.pattern), a.match_ids, con)
    return ToolOutput(found, f"{len(found)} {a.pattern.replace('_', ' ')} matches", matches_rebuilt=rebuilt)


def _player_phase_innings(a: PlayerPhaseArgs, con) -> ToolOutput:
    rows = list_batting_innings(AnalyticsFilters(player_id=a.player_id, phase=a.phase, date_from=a.date_from, date_to=a.date_to), connection=con)
    return ToolOutput(rows, f"{len(rows)} innings")


def _player_trend(a: PlayerTrendArgs, con) -> ToolOutput:
    by_season = batting_by_season(a.player_id, filters=AnalyticsFilters(phase=a.phase), connection=con)
    return ToolOutput(by_season, f"{len(by_season)} seasons")


def _league_phase(a: LeaguePhaseArgs, con) -> ToolOutput:
    rows = batting_leaderboard("runs", filters=AnalyticsFilters(phase=a.phase, date_from=a.date_from, date_to=a.date_to),
                               qualification=NO_QUALIFICATION, limit=1_000_000, connection=con)
    runs, balls = sum(r.runs for r in rows), sum(r.balls_faced for r in rows)
    return ToolOutput({"runs": runs, "balls": balls, "players": len(rows)}, f"league: {runs:,} runs off {balls:,} balls")


def _team_batters(a: TeamBattersArgs, con) -> ToolOutput:
    merged: dict[str, object] = {}
    for tid in a.team_ids:
        for r in batting_leaderboard("runs", filters=AnalyticsFilters(team_id=tid, phase=a.phase, date_from=a.date_from, date_to=a.date_to),
                                     qualification=NO_QUALIFICATION, limit=1_000_000, connection=con):
            prev = merged.get(r.player_id)
            if prev is None or r.balls_faced > prev.balls_faced:
                merged[r.player_id] = r
    rows = sorted(merged.values(), key=lambda r: -r.balls_faced)
    return ToolOutput(rows, f"{len(rows)} batters")


def _stronger(a: StrongerArgs, con) -> ToolOutput:
    from ipl_intelligence.dna.crossquery import stronger_search

    result = stronger_search(a.player_id, a.role, con, a.dimension)
    if result is None:
        raise ToolError(f"No {a.role} record for {a.player_id}.")
    return ToolOutput(result, f"{len(result.candidates)} candidates")


def _investigate(a: InvestigateArgs, con) -> ToolOutput:
    from ipl_intelligence.investigation.models import InvestigationType
    from ipl_intelligence.investigation.planner import investigate

    result = investigate(a.match_id, InvestigationType.LOSS_ANALYSIS, con, team_focus_text=a.team)
    return ToolOutput(result, f"investigation of match {a.match_id}")


@dataclass(frozen=True)
class Tool:
    name: str
    args: type[BaseModel]
    run: Callable[[BaseModel, duckdb.DuckDBPyConnection], ToolOutput]
    source: str
    description: str
    expensive: bool = False


TOOLS: dict[str, Tool] = {t.name: t for t in [
    Tool("innings_scan", InningsScanArgs, _innings_scan, "search.executor.candidate_innings_rows (Universal Search)",
         "Every regular innings of full 20-over matches with a result, by team / date range."),
    Tool("phase_profiles", MatchIdsArgs, _phase_profiles, "search.patterns.get_match_facts (Match Intelligence over states, cached)",
         "Per-innings phase runs / wickets / balls, chase target and required rates, batters' runs.", expensive=True),
    Tool("detective_scan", DetectiveArgs, _detective, "search.patterns.scan_patterns (Cricket Detective, cached)",
         "Detective pattern matches (collapses, late collapses, rescues, ...) across matches.", expensive=True),
    Tool("player_phase_innings", PlayerPhaseArgs, _player_phase_innings, "analytics.batting.list_batting_innings",
         "A player's batting innings (runs, balls, out) in a phase and date range."),
    Tool("player_season_trend", PlayerTrendArgs, _player_trend, "analytics.comparisons.batting_by_season",
         "A player's batting record season by season, optionally in one phase."),
    Tool("league_phase_rate", LeaguePhaseArgs, _league_phase, "analytics.batting.batting_leaderboard",
         "All batters' runs and balls in a phase and date range (the league baseline)."),
    Tool("team_phase_batters", TeamBattersArgs, _team_batters, "analytics.batting.batting_leaderboard (team filter)",
         "Who batted for a team in a phase and date range, with their records."),
    Tool("similar_stronger", StrongerArgs, _stronger, "dna.crossquery.stronger_search (Player DNA + similarity)",
         "Players similar to a player but stronger on one DNA dimension."),
    Tool("match_investigation", InvestigateArgs, _investigate, "investigation.planner.investigate (Phase 9)",
         "An evidence-backed loss analysis of one match (for worked examples)."),
]}


def run_tool(name: str, arguments: dict, connection: duckdb.DuckDBPyConnection) -> tuple[ToolOutput, float]:
    """Validate and run one allowlisted tool. Raises ToolError for an unknown tool,
    invalid arguments or a tool failure -- never a raw exception from the analytics."""
    tool = TOOLS.get(name)
    if tool is None:
        raise ToolError(f"Unknown tool {name!r}.")
    try:
        args = tool.args.model_validate(arguments)
    except ValidationError as exc:
        raise ToolError(f"Invalid arguments for {name}: {exc.errors()[0]['msg']}") from None
    start = time.perf_counter()
    try:
        out = tool.run(args, connection)
    except ToolError:
        raise
    except Exception as exc:  # an analytics failure becomes a failed step, never a crash
        raise ToolError(f"{name} failed: {type(exc).__name__}") from None
    return out, (time.perf_counter() - start) * 1000
