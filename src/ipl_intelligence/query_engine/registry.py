"""The capability registry: a simple, explicit, typed mapping from `QueryIntent` to
the existing Phase 3/4 analytics function that answers it.

This is deliberately NOT a plugin framework -- one dict, one small dataclass per
entry, no dynamic discovery/decorators. Handlers here are thin adapters (unpack a
`CanonicalQuery`, build `AnalyticsFilters`/`Qualification`, call the one existing
analytics function that computes the answer, return its result) -- no cricket
statistic or SQL is computed in this module (CLAUDE.md rule 14's "don't reimplement"
extended to the query layer, per this phase's explicit "safety boundary" requirement:
only registered operations may execute, and this file is the complete list of them).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import duckdb

from ipl_intelligence.analytics import batting, bowling, comparisons, matchups, search
from ipl_intelligence.analytics.filters import AnalyticsFilters
from ipl_intelligence.analytics.qualification import NO_QUALIFICATION, Qualification
from ipl_intelligence.query_engine.model import (
    CanonicalQuery,
    DiscoveryRole,
    QueryIntent,
    RankingDirection,
    SearchTarget,
    StatType,
)


def _to_filters(query: CanonicalQuery, *, player_id: str | None = None) -> AnalyticsFilters:
    return AnalyticsFilters(
        player_id=player_id,
        team_id=query.team_id,
        opponent_team_id=query.opponent_team_id,
        venue_id=query.venue_id,
        season=query.season,
        phase=query.phase,
        date_from=query.date_from,
        date_to=query.date_to,
        include_super_overs=query.include_super_overs,
    )


def _qualification_for(query: CanonicalQuery) -> Qualification | None:
    """`CanonicalQuery.min_sample_size` is a single override value; which
    `Qualification` dimension it applies to depends on `stat_type` -- batting cares
    about balls faced, bowling about legal balls bowled. Matchup discovery also uses
    balls faced (a matchup's qualifying dimension is always "balls between this pair").

    Returns `None` -- not `NO_QUALIFICATION` -- when no explicit override was given,
    so `batting_leaderboard`/`bowling_leaderboard`'s own `qualification is None ->
    DEFAULT_QUALIFICATIONS[metric]` fallback actually fires for every LEADERBOARD
    query reached through the query engine (CLI/API/agent -- i.e. every real caller).
    Passing `NO_QUALIFICATION` here instead (a concrete, all-`None`-fields
    `Qualification`, not `None` itself) previously defeated that fallback silently:
    a plain "highest strike rate" (no explicit "minimum N balls" phrase) returned
    completely unqualified results -- e.g. a bowler's 400.0 strike rate off 2 balls
    faced ranked #1 -- in direct violation of CLAUDE.md rule 12's sample-size-honesty
    requirement. Found and fixed in Phase 12; see `docs/DECISIONS.md`."""
    if query.min_sample_size is None:
        return None
    if query.stat_type == StatType.BOWLING:
        return Qualification(min_legal_balls_bowled=query.min_sample_size)
    return Qualification(min_balls_faced=query.min_sample_size)


def _ranking_ascending(query: CanonicalQuery) -> bool | None:
    if query.ranking is None or query.ranking.direction is None:
        return None
    return query.ranking.direction == RankingDirection.ASC


def _ranking_limit(query: CanonicalQuery) -> int:
    return query.ranking.limit if query.ranking is not None else 10


def _handle_player_stats(query: CanonicalQuery, connection: duckdb.DuckDBPyConnection) -> object:
    filters = _to_filters(query, player_id=query.player_id)
    if query.stat_type == StatType.BOWLING:
        return bowling.get_bowling_stats(filters, connection=connection)
    return batting.get_batting_stats(filters, connection=connection)


def _handle_matchup(query: CanonicalQuery, connection: duckdb.DuckDBPyConnection) -> object:
    filters = _to_filters(query)
    return matchups.get_matchup(query.batter_id, query.bowler_id, filters=filters, connection=connection)


def _handle_matchup_discovery(query: CanonicalQuery, connection: duckdb.DuckDBPyConnection) -> object:
    filters = _to_filters(query)
    qualification = (
        Qualification(min_balls_faced=query.min_sample_size) if query.min_sample_size is not None else NO_QUALIFICATION
    )
    ascending = _ranking_ascending(query) or False
    limit = _ranking_limit(query)
    if query.discovery_role == DiscoveryRole.BATTER:
        return matchups.batter_vs_bowlers(
            query.player_id, filters=filters, qualification=qualification, metric=query.metric,
            ascending=ascending, limit=limit, connection=connection,
        )
    return matchups.bowler_vs_batters(
        query.player_id, filters=filters, qualification=qualification, metric=query.metric,
        ascending=ascending, limit=limit, connection=connection,
    )


def _handle_leaderboard(query: CanonicalQuery, connection: duckdb.DuckDBPyConnection) -> object:
    filters = _to_filters(query)
    qualification = _qualification_for(query)
    ascending = _ranking_ascending(query)
    limit = _ranking_limit(query)
    if query.stat_type == StatType.BOWLING:
        return bowling.bowling_leaderboard(
            query.metric, filters=filters, qualification=qualification, ascending=ascending, limit=limit,
            connection=connection,
        )
    return batting.batting_leaderboard(
        query.metric, filters=filters, qualification=qualification, ascending=ascending, limit=limit,
        connection=connection,
    )


def _handle_compare_players(query: CanonicalQuery, connection: duckdb.DuckDBPyConnection) -> object:
    filters = _to_filters(query)
    if query.stat_type == StatType.BOWLING:
        return comparisons.compare_bowling(query.player_ids, filters=filters, connection=connection)
    return comparisons.compare_batting(query.player_ids, filters=filters, connection=connection)


_SEARCH_HANDLERS: dict[SearchTarget, Callable] = {
    SearchTarget.BATTING_INNINGS: lambda t, f, limit, con: search.search_batting_innings(
        min_runs=t.min_runs, min_strike_rate=t.min_strike_rate, min_balls_faced=t.min_balls_faced,
        filters=f, limit=limit, connection=con,
    ),
    SearchTarget.BOWLING_INNINGS: lambda t, f, limit, con: search.search_bowling_innings(
        min_wickets=t.min_wickets, max_runs_conceded=t.max_runs_conceded, filters=f, limit=limit, connection=con,
    ),
    SearchTarget.TEAM_TOTALS: lambda t, f, limit, con: search.search_team_innings_totals(
        min_runs=t.min_runs, filters=f, limit=limit, connection=con,
    ),
    SearchTarget.SUCCESSFUL_CHASES: lambda t, f, limit, con: search.search_successful_chases(
        t.min_runs, filters=f, limit=limit, connection=con,
    ),
    SearchTarget.MATCH_AGGREGATE_RUNS: lambda t, f, limit, con: search.search_match_aggregate_runs(
        t.min_total_runs, filters=f, limit=limit, connection=con,
    ),
}


_SEARCH_TARGETS_WITH_PLAYER_SCOPE = frozenset({SearchTarget.BATTING_INNINGS, SearchTarget.BOWLING_INNINGS})
"""Only per-innings player searches (batter_id/bowler_id present on
`deliveries_resolved`) support a `player_id` filter -- team/match-level search targets
(`TEAM_TOTALS`, `SUCCESSFUL_CHASES`, `MATCH_AGGREGATE_RUNS`) have no player_col, so
`build_where` raises if `filters.player_id` is set for them (see `analytics.filters.
build_where`). Added in Phase 6 alongside NLU support for player-scoped searches like
"Kohli innings above 100" -- see docs/DECISIONS.md "Phase 6: player-scoped record
search.\""""


def _handle_record_search(query: CanonicalQuery, connection: duckdb.DuckDBPyConnection) -> object:
    player_id = query.player_id if query.search_target in _SEARCH_TARGETS_WITH_PLAYER_SCOPE else None
    filters = _to_filters(query, player_id=player_id)
    limit = _ranking_limit(query)
    handler = _SEARCH_HANDLERS[query.search_target]
    return handler(query.search_thresholds, filters, limit, connection)


@dataclass(frozen=True)
class OperationSpec:
    """Metadata describing one supported operation -- what a future Phase 6/7 caller
    needs to know to build a valid query, without knowing anything about
    `ipl_intelligence.analytics`'s internal module layout."""

    intent: QueryIntent
    description: str
    required_fields: tuple[str, ...]
    """`StructuredQuery` field names that must be set (post-normalization) for this
    operation -- checked by `pipeline.validate_query`."""
    supports_stat_type: bool
    supports_metric: bool
    supports_qualification: bool
    handler: Callable[[CanonicalQuery, duckdb.DuckDBPyConnection], object]


OPERATIONS: dict[QueryIntent, OperationSpec] = {
    QueryIntent.PLAYER_STATS: OperationSpec(
        intent=QueryIntent.PLAYER_STATS,
        description="One player's batting or bowling stats, optionally scoped by season/phase/venue/opponent/date range.",
        required_fields=("player", "stat_type"),
        supports_stat_type=True,
        supports_metric=False,
        supports_qualification=False,
        handler=_handle_player_stats,
    ),
    QueryIntent.PLAYER_VS_TEAM: OperationSpec(
        intent=QueryIntent.PLAYER_VS_TEAM,
        description="One player's batting or bowling stats against a specific opponent team.",
        required_fields=("player", "opponent_team", "stat_type"),
        supports_stat_type=True,
        supports_metric=False,
        supports_qualification=False,
        handler=_handle_player_stats,
    ),
    QueryIntent.PLAYER_AT_VENUE: OperationSpec(
        intent=QueryIntent.PLAYER_AT_VENUE,
        description="One player's batting or bowling stats at a specific venue.",
        required_fields=("player", "venue", "stat_type"),
        supports_stat_type=True,
        supports_metric=False,
        supports_qualification=False,
        handler=_handle_player_stats,
    ),
    QueryIntent.MATCHUP: OperationSpec(
        intent=QueryIntent.MATCHUP,
        description="Head-to-head record between one batter and one bowler.",
        required_fields=("batter", "bowler"),
        supports_stat_type=False,
        supports_metric=False,
        supports_qualification=False,
        handler=_handle_matchup,
    ),
    QueryIntent.MATCHUP_DISCOVERY: OperationSpec(
        intent=QueryIntent.MATCHUP_DISCOVERY,
        description="Ranked opponents for one fixed player (e.g. which bowlers dismissed a batter most).",
        required_fields=("player", "discovery_role", "metric"),
        supports_stat_type=False,
        supports_metric=True,
        supports_qualification=True,
        handler=_handle_matchup_discovery,
    ),
    QueryIntent.LEADERBOARD: OperationSpec(
        intent=QueryIntent.LEADERBOARD,
        description="Qualified batting or bowling leaderboard by a supported metric.",
        required_fields=("stat_type", "metric"),
        supports_stat_type=True,
        supports_metric=True,
        supports_qualification=True,
        handler=_handle_leaderboard,
    ),
    QueryIntent.COMPARE_PLAYERS: OperationSpec(
        intent=QueryIntent.COMPARE_PLAYERS,
        description="Side-by-side batting or bowling stats for two or more players under identical filters.",
        required_fields=("players", "stat_type"),
        supports_stat_type=True,
        supports_metric=False,
        supports_qualification=False,
        handler=_handle_compare_players,
    ),
    QueryIntent.RECORD_SEARCH: OperationSpec(
        intent=QueryIntent.RECORD_SEARCH,
        description="Deterministic threshold search over innings/match records (e.g. innings with runs >= X).",
        required_fields=("search_target", "search_thresholds"),
        supports_stat_type=False,
        supports_metric=False,
        supports_qualification=False,
        handler=_handle_record_search,
    ),
}


def get_operation(intent: QueryIntent) -> OperationSpec:
    return OPERATIONS[intent]
