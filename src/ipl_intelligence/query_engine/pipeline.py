"""The deterministic resolution/execution pipeline:

    Raw StructuredQuery
      -> normalize controlled values (phase, season, metric)
      -> resolve entities (player/batter/bowler/team/opponent_team/venue)
      -> detect ambiguity/not-found
      -> validate operation (required fields, qualification, search thresholds)
      -> build CanonicalQuery
      -> execute registered operation (registry.py)
      -> QueryResult

Resolution/validation (`build_canonical_query`) is kept separate from execution
(`execute_query` calls it, then routes) so a future Phase 6 caller can resolve+validate
a query without necessarily executing it yet (e.g. to ask a clarifying question first).
"""

from __future__ import annotations

import duckdb

from ipl_intelligence.analytics.db import connect
from ipl_intelligence.query_engine.model import (
    CanonicalQuery,
    QueryError,
    QueryErrorCode,
    QueryIntent,
    QueryResult,
    QueryStatus,
    ResolutionStatus,
    SearchTarget,
    StructuredQuery,
)
from ipl_intelligence.query_engine.normalize import normalize_metric, normalize_phase, normalize_season
from ipl_intelligence.query_engine.registry import get_operation
from ipl_intelligence.query_engine.resolution import resolve_player, resolve_team, resolve_venue


def _resolve_or_error(
    text: str | None, field: str, resolver, connection: duckdb.DuckDBPyConnection, ambiguous_code, not_found_code
) -> tuple[str | None, QueryError | None]:
    if text is None:
        return None, None
    resolution = resolver(text, connection)
    if resolution.status == ResolutionStatus.RESOLVED:
        return resolution.resolved.id, None
    if resolution.status == ResolutionStatus.AMBIGUOUS:
        return None, QueryError(
            code=ambiguous_code,
            message=f"{field!r} reference {text!r} is ambiguous ({len(resolution.candidates)} candidates)",
            field=field,
            candidates=resolution.candidates,
        )
    return None, QueryError(
        code=not_found_code, message=f"No {field} found matching {text!r}", field=field
    )


def build_canonical_query(
    query: StructuredQuery, connection: duckdb.DuckDBPyConnection
) -> tuple[CanonicalQuery | None, QueryError | None]:
    """Normalize, resolve, and validate `query`. Returns `(CanonicalQuery, None)` on
    success or `(None, QueryError)` on the first blocking issue found."""
    try:
        operation = get_operation(query.intent)
    except KeyError:
        return None, QueryError(
            code=QueryErrorCode.UNSUPPORTED_OPERATION, message=f"Unsupported operation {query.intent!r}"
        )

    # --- normalize controlled values -------------------------------------------------
    try:
        phase = normalize_phase(query.phase)
    except ValueError as exc:
        return None, QueryError(code=QueryErrorCode.INVALID_PHASE, message=str(exc), field="phase")

    try:
        season = normalize_season(query.season, connection)
    except ValueError as exc:
        return None, QueryError(code=QueryErrorCode.INVALID_SEASON, message=str(exc), field="season")

    try:
        metric = normalize_metric(
            query.metric,
            query.stat_type,
            allow_matchup=(query.intent in (QueryIntent.MATCHUP, QueryIntent.MATCHUP_DISCOVERY)),
        )
    except ValueError as exc:
        return None, QueryError(code=QueryErrorCode.UNSUPPORTED_METRIC, message=str(exc), field="metric")

    ranking = query.ranking
    if ranking is not None and operation.supports_metric:
        try:
            ranking = ranking.model_copy(
                update={
                    "metric": normalize_metric(
                        ranking.metric,
                        query.stat_type,
                        allow_matchup=(query.intent in (QueryIntent.MATCHUP, QueryIntent.MATCHUP_DISCOVERY)),
                    )
                }
            )
        except ValueError as exc:
            return None, QueryError(code=QueryErrorCode.UNSUPPORTED_METRIC, message=str(exc), field="ranking.metric")

    # --- resolve entities --------------------------------------------------------------
    player_id, err = _resolve_or_error(
        query.player, "player", resolve_player, connection, QueryErrorCode.AMBIGUOUS_PLAYER, QueryErrorCode.PLAYER_NOT_FOUND
    )
    if err:
        return None, err

    batter_id, err = _resolve_or_error(
        query.batter, "batter", resolve_player, connection, QueryErrorCode.AMBIGUOUS_PLAYER, QueryErrorCode.PLAYER_NOT_FOUND
    )
    if err:
        return None, err

    bowler_id, err = _resolve_or_error(
        query.bowler, "bowler", resolve_player, connection, QueryErrorCode.AMBIGUOUS_PLAYER, QueryErrorCode.PLAYER_NOT_FOUND
    )
    if err:
        return None, err

    team_id, err = _resolve_or_error(
        query.team, "team", resolve_team, connection, QueryErrorCode.AMBIGUOUS_TEAM, QueryErrorCode.TEAM_NOT_FOUND
    )
    if err:
        return None, err

    opponent_team_id, err = _resolve_or_error(
        query.opponent_team, "opponent_team", resolve_team, connection,
        QueryErrorCode.AMBIGUOUS_TEAM, QueryErrorCode.TEAM_NOT_FOUND,
    )
    if err:
        return None, err

    venue_id, err = _resolve_or_error(
        query.venue, "venue", resolve_venue, connection, QueryErrorCode.AMBIGUOUS_VENUE, QueryErrorCode.VENUE_NOT_FOUND
    )
    if err:
        return None, err

    player_ids: list[str] | None = None
    if query.players is not None:
        player_ids = []
        for text in query.players:
            pid, err = _resolve_or_error(
                text, "players", resolve_player, connection, QueryErrorCode.AMBIGUOUS_PLAYER, QueryErrorCode.PLAYER_NOT_FOUND
            )
            if err:
                return None, err
            player_ids.append(pid)

    # --- validate operation-specific requirements --------------------------------------
    provided = {
        "player": player_id is not None,
        "players": player_ids is not None and len(player_ids) >= 2,
        "batter": batter_id is not None,
        "bowler": bowler_id is not None,
        "team": team_id is not None,
        "opponent_team": opponent_team_id is not None,
        "venue": venue_id is not None,
        "stat_type": query.stat_type is not None,
        "metric": metric is not None,
        "discovery_role": query.discovery_role is not None,
        "season": True,  # never required
        "search_target": query.search_target is not None,
        "search_thresholds": query.search_thresholds is not None and any(
            v is not None for v in query.search_thresholds.model_dump().values()
        ),
    }
    for field_name in operation.required_fields:
        if not provided.get(field_name, False):
            return None, QueryError(
                code=QueryErrorCode.MISSING_REQUIRED_FIELD,
                message=f"{query.intent.value!r} requires {field_name!r} to be set",
                field=field_name,
            )

    if query.intent == QueryIntent.COMPARE_PLAYERS and query.players is not None and len(query.players) < 2:
        return None, QueryError(
            code=QueryErrorCode.MISSING_REQUIRED_FIELD,
            message="compare_players requires at least 2 players",
            field="players",
        )

    if query.min_sample_size is not None and query.min_sample_size < 0:
        return None, QueryError(
            code=QueryErrorCode.INVALID_QUALIFICATION,
            message=f"min_sample_size must be >= 0, got {query.min_sample_size}",
            field="min_sample_size",
        )

    if query.intent == QueryIntent.RECORD_SEARCH and query.search_target is not None:
        expects_batting = query.search_target == SearchTarget.BATTING_INNINGS
        expects_bowling = query.search_target == SearchTarget.BOWLING_INNINGS
        thresholds = query.search_thresholds.model_dump() if query.search_thresholds else {}
        if expects_batting and thresholds.get("min_wickets") is not None:
            return None, QueryError(
                code=QueryErrorCode.INCOMPATIBLE_FIELDS,
                message="min_wickets is a bowling threshold, not valid for a batting_innings search",
                field="search_thresholds",
            )
        if expects_bowling and (thresholds.get("min_runs") is not None or thresholds.get("min_strike_rate") is not None):
            return None, QueryError(
                code=QueryErrorCode.INCOMPATIBLE_FIELDS,
                message="min_runs/min_strike_rate are batting thresholds, not valid for a bowling_innings search",
                field="search_thresholds",
            )

    canonical = CanonicalQuery(
        intent=query.intent,
        stat_type=query.stat_type,
        player_id=player_id,
        player_ids=player_ids,
        batter_id=batter_id,
        bowler_id=bowler_id,
        discovery_role=query.discovery_role,
        team_id=team_id,
        opponent_team_id=opponent_team_id,
        venue_id=venue_id,
        season=season,
        phase=phase,
        date_from=query.date_from,
        date_to=query.date_to,
        include_super_overs=query.include_super_overs,
        metric=metric,
        ranking=ranking,
        min_sample_size=query.min_sample_size,
        search_target=query.search_target,
        search_thresholds=query.search_thresholds,
    )
    return canonical, None


def execute_query(query: StructuredQuery, connection: duckdb.DuckDBPyConnection | None = None) -> QueryResult:
    """The full pipeline: resolve + validate `query`, then route it to the registered
    operation and return a `QueryResult`. Never executes anything but a registered
    `QueryIntent`'s handler -- see registry.py."""

    def _run(con: duckdb.DuckDBPyConnection) -> QueryResult:
        canonical, error = build_canonical_query(query, con)
        if error is not None:
            return QueryResult(status=QueryStatus.ERROR, error=error)
        operation = get_operation(canonical.intent)
        data = operation.handler(canonical, con)
        return QueryResult(status=QueryStatus.SUCCESS, data=data, canonical_query=canonical)

    if connection is not None:
        return _run(connection)
    with connect() as con:
        return _run(con)
