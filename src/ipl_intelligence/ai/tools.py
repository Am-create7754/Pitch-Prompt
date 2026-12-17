"""The agent's curated tool set: one tool per Phase 5 `QueryIntent`, each with a
typed/validated Pydantic argument model. A tool call NEVER touches DuckDB, SQL, or an
`analytics` function directly -- every tool builds a `query_engine.StructuredQuery`
and hands it to `query_engine.pipeline.execute_query`, so every call passes through
the exact same entity resolution/normalization/validation Phase 5 and Phase 6 already
use (this phase's "every tool call must pass through existing entity
resolution/query validation before analytics execution" requirement). No SQL,
filesystem, or arbitrary-Python capability is exposed here or anywhere else in `ai/`.

One tool per registered `QueryIntent` (`query_engine.registry.OPERATIONS` is the
source of truth for which operations exist) rather than "several broad tools" of some
other shape -- these already ARE the small, well-defined, non-overlapping capability
set this phase asks for; inventing a different tool boundary on top would just
duplicate the registry. `match_lookup` (a Phase 3 capability) is deliberately not
exposed as a tool: Phase 5 never registered it as a `QueryIntent`, and adding one
would be a new capability, not "the smallest justified correction" this phase's brief
permits -- a future phase can add it the same way Phase 6 added `MATCHUP_DISCOVERY`,
if there's a demonstrated need.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Literal

from pydantic import BaseModel, Field

from ipl_intelligence.ai.provider import ToolSchema
from ipl_intelligence.query_engine.model import (
    DiscoveryRole,
    QueryIntent,
    Ranking,
    SearchTarget,
    SearchThresholds,
    StatType,
    StructuredQuery,
)


class PlayerStatsArgs(BaseModel):
    """Career or filtered batting/bowling stats for one player."""

    player: str = Field(description="Player name as written by the user, e.g. 'Virat Kohli'.")
    stat_type: Literal["batting", "bowling"]
    season: str | None = Field(default=None, description="e.g. '2016' or '2020/21'.")
    phase: Literal["powerplay", "middle", "death"] | None = None
    venue: str | None = None
    opponent_team: str | None = None
    date_from: str | None = Field(default=None, description="ISO date, inclusive.")
    date_to: str | None = Field(default=None, description="ISO date, inclusive.")


class PlayerVsTeamArgs(BaseModel):
    """One player's batting/bowling record against one specific opponent team."""

    player: str
    opponent_team: str = Field(description="Team name or common abbreviation, e.g. 'CSK'.")
    stat_type: Literal["batting", "bowling"]
    season: str | None = None
    phase: Literal["powerplay", "middle", "death"] | None = None


class PlayerAtVenueArgs(BaseModel):
    """One player's batting/bowling record at one specific venue."""

    player: str
    venue: str
    stat_type: Literal["batting", "bowling"]
    season: str | None = None
    phase: Literal["powerplay", "middle", "death"] | None = None


class MatchupArgs(BaseModel):
    """Head-to-head record between one specific batter and one specific bowler."""

    batter: str
    bowler: str
    season: str | None = None
    phase: Literal["powerplay", "middle", "death"] | None = None


class MatchupDiscoveryArgs(BaseModel):
    """Ranked opponents for ONE fixed player -- e.g. 'which bowlers dismissed this
    batter most' (discovery_role='batter') or 'which batters scored most against this
    bowler' (discovery_role='bowler')."""

    player: str
    discovery_role: Literal["batter", "bowler"] = Field(
        description="'batter' if `player` is the batter being ranked against bowlers they faced; "
        "'bowler' if `player` is the bowler being ranked against batters they bowled to."
    )
    metric: Literal["balls", "runs", "dismissals", "strike_rate", "dot_ball_percentage", "fours", "sixes"] = "dismissals"
    season: str | None = None
    phase: Literal["powerplay", "middle", "death"] | None = None
    min_sample_size: int | None = Field(default=None, description="Minimum balls between the pair to qualify.")
    limit: int = 10


class ComparePlayersArgs(BaseModel):
    """Side-by-side batting or bowling stats for two or more players under identical
    filters -- never a verdict on who is 'better'."""

    players: list[str] = Field(min_length=2)
    stat_type: Literal["batting", "bowling"]
    season: str | None = None
    phase: Literal["powerplay", "middle", "death"] | None = None


class LeaderboardArgs(BaseModel):
    """A qualified batting or bowling leaderboard by one supported metric."""

    stat_type: Literal["batting", "bowling"]
    metric: str = Field(description="e.g. 'runs', 'wickets', 'strike_rate', 'economy', 'average'.")
    season: str | None = None
    phase: Literal["powerplay", "middle", "death"] | None = None
    venue: str | None = None
    min_sample_size: int | None = Field(default=None, description="Minimum balls/innings/wickets to qualify.")
    limit: int = 10
    direction: Literal["asc", "desc"] | None = None


class RecordSearchArgs(BaseModel):
    """Deterministic threshold search over innings/match records. An empty result IS
    the answer when nothing in the dataset matches -- never treat it as missing data."""

    search_target: Literal["batting_innings", "bowling_innings", "team_totals", "successful_chases", "match_aggregate_runs"]
    player: str | None = Field(default=None, description="Only applies to batting_innings/bowling_innings.")
    min_runs: int | None = None
    min_strike_rate: float | None = None
    min_balls_faced: int | None = None
    min_wickets: int | None = None
    max_runs_conceded: int | None = None
    min_total_runs: int | None = None
    season: str | None = None
    phase: Literal["powerplay", "middle", "death"] | None = None
    limit: int = 50


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    args_model: type[BaseModel]
    build_query: Callable[[BaseModel], StructuredQuery]

    def to_schema(self) -> ToolSchema:
        return ToolSchema(name=self.name, description=self.description, parameters=self.args_model.model_json_schema())


def _stat_type(value: str) -> StatType:
    return StatType.BATTING if value == "batting" else StatType.BOWLING


TOOLS: dict[str, ToolSpec] = {
    "player_stats": ToolSpec(
        name="player_stats",
        description="Career or filtered (season/phase/venue/opponent/date-range) batting or bowling stats for one player.",
        args_model=PlayerStatsArgs,
        build_query=lambda a: StructuredQuery(
            intent=QueryIntent.PLAYER_STATS, player=a.player, stat_type=_stat_type(a.stat_type),
            season=a.season, phase=a.phase, venue=a.venue, opponent_team=a.opponent_team,
            date_from=a.date_from, date_to=a.date_to,
        ),
    ),
    "player_vs_team": ToolSpec(
        name="player_vs_team",
        description="One player's batting or bowling record against one specific opponent team.",
        args_model=PlayerVsTeamArgs,
        build_query=lambda a: StructuredQuery(
            intent=QueryIntent.PLAYER_VS_TEAM, player=a.player, opponent_team=a.opponent_team,
            stat_type=_stat_type(a.stat_type), season=a.season, phase=a.phase,
        ),
    ),
    "player_at_venue": ToolSpec(
        name="player_at_venue",
        description="One player's batting or bowling record at one specific venue.",
        args_model=PlayerAtVenueArgs,
        build_query=lambda a: StructuredQuery(
            intent=QueryIntent.PLAYER_AT_VENUE, player=a.player, venue=a.venue,
            stat_type=_stat_type(a.stat_type), season=a.season, phase=a.phase,
        ),
    ),
    "matchup": ToolSpec(
        name="matchup",
        description="Head-to-head record between one specific batter and one specific bowler.",
        args_model=MatchupArgs,
        build_query=lambda a: StructuredQuery(
            intent=QueryIntent.MATCHUP, batter=a.batter, bowler=a.bowler, season=a.season, phase=a.phase,
        ),
    ),
    "matchup_discovery": ToolSpec(
        name="matchup_discovery",
        description="Ranked opponents for one fixed player, e.g. 'which bowlers dismissed this batter most'.",
        args_model=MatchupDiscoveryArgs,
        build_query=lambda a: StructuredQuery(
            intent=QueryIntent.MATCHUP_DISCOVERY, player=a.player,
            discovery_role=DiscoveryRole(a.discovery_role), metric=a.metric,
            season=a.season, phase=a.phase, min_sample_size=a.min_sample_size,
            ranking=Ranking(metric=a.metric, limit=a.limit),
        ),
    ),
    "compare_players": ToolSpec(
        name="compare_players",
        description="Side-by-side batting or bowling stats for two or more players under identical filters.",
        args_model=ComparePlayersArgs,
        build_query=lambda a: StructuredQuery(
            intent=QueryIntent.COMPARE_PLAYERS, players=list(a.players), stat_type=_stat_type(a.stat_type),
            season=a.season, phase=a.phase,
        ),
    ),
    "leaderboard": ToolSpec(
        name="leaderboard",
        description="A qualified batting or bowling leaderboard ranked by one supported metric.",
        args_model=LeaderboardArgs,
        build_query=lambda a: StructuredQuery(
            intent=QueryIntent.LEADERBOARD, stat_type=_stat_type(a.stat_type), metric=a.metric,
            season=a.season, phase=a.phase, venue=a.venue, min_sample_size=a.min_sample_size,
            ranking=Ranking(metric=a.metric, limit=a.limit, direction=a.direction),
        ),
    ),
    "record_search": ToolSpec(
        name="record_search",
        description="Deterministic threshold search over innings/match records (e.g. innings with runs >= 150).",
        args_model=RecordSearchArgs,
        build_query=lambda a: StructuredQuery(
            intent=QueryIntent.RECORD_SEARCH, player=a.player, search_target=SearchTarget(a.search_target),
            search_thresholds=SearchThresholds(
                min_runs=a.min_runs, min_strike_rate=a.min_strike_rate, min_balls_faced=a.min_balls_faced,
                min_wickets=a.min_wickets, max_runs_conceded=a.max_runs_conceded, min_total_runs=a.min_total_runs,
            ),
            season=a.season, phase=a.phase, ranking=Ranking(metric="runs", limit=a.limit),
        ),
    ),
}


def tool_schemas() -> list[ToolSchema]:
    return [spec.to_schema() for spec in TOOLS.values()]
