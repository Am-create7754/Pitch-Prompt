"""Deterministic record/performance search over existing innings/match data.

Every search function returns a plain list -- possibly empty. An empty list IS the
answer when no matching event exists (e.g. "find a match where player X scored 200"):
the underlying SQL scans the full matching population, so an empty result is proof of
absence within this dataset, never an invented/omitted answer. See
docs/ANALYTICS_SPEC.md "Phase 4: record/performance search".

Where an existing Phase 3 function already computes the right shape (dataset-wide
per-innings batting/bowling rows, or team innings totals), search functions here reuse
it rather than re-deriving the query -- see docs/DECISIONS.md.
"""

from __future__ import annotations

import duckdb

from ipl_intelligence.analytics.db import connect
from ipl_intelligence.analytics.filters import AnalyticsFilters
from ipl_intelligence.analytics.matches import (
    best_bowling_figures,
    highest_individual_scores,
    highest_successful_chases,
)
from ipl_intelligence.analytics.models import (
    InningsTotalRecord,
    MatchAggregateRunsRecord,
    PlayerInningsBatting,
    PlayerInningsBowling,
)
from ipl_intelligence.analytics.teams import highest_team_innings_totals

_FETCH_ALL = 1_000_000
"""Internal fetch size used to retrieve "every innings matching `filters`" before
applying a threshold condition Python-side. The real dataset has ~2,500 batting
innings and ~2,500 bowling spells total, so this is a cheap, single grouped SQL query
either way -- not a per-row loop over the ~295k-delivery table (see
docs/DECISIONS.md "Phase 3 leaderboard performance design", which this follows)."""


def search_batting_innings(
    *,
    min_runs: int | None = None,
    min_strike_rate: float | None = None,
    min_balls_faced: int | None = None,
    filters: AnalyticsFilters | None = None,
    limit: int = 50,
    connection: duckdb.DuckDBPyConnection | None = None,
) -> list[PlayerInningsBatting]:
    """Batting innings matching every given threshold (e.g. runs >= 200 -- see
    docs/ANALYTICS_SPEC.md for why an empty result here is a genuine proof of
    absence, not a missing answer)."""

    def _query(con: duckdb.DuckDBPyConnection) -> list[PlayerInningsBatting]:
        candidates = highest_individual_scores(filters=filters, limit=_FETCH_ALL, connection=con)
        matched = [
            r
            for r in candidates
            if (min_runs is None or r.runs >= min_runs)
            and (min_balls_faced is None or r.balls_faced >= min_balls_faced)
            and (min_strike_rate is None or (r.strike_rate is not None and r.strike_rate >= min_strike_rate))
        ]
        return matched[:limit]

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)


def search_bowling_innings(
    *,
    min_wickets: int | None = None,
    max_runs_conceded: int | None = None,
    filters: AnalyticsFilters | None = None,
    limit: int = 50,
    connection: duckdb.DuckDBPyConnection | None = None,
) -> list[PlayerInningsBowling]:
    """Bowling spells matching every given threshold (e.g. wickets >= 5)."""

    def _query(con: duckdb.DuckDBPyConnection) -> list[PlayerInningsBowling]:
        candidates = best_bowling_figures(filters=filters, limit=_FETCH_ALL, connection=con)
        matched = [
            r
            for r in candidates
            if (min_wickets is None or r.wickets >= min_wickets)
            and (max_runs_conceded is None or r.runs_conceded <= max_runs_conceded)
        ]
        return matched[:limit]

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)


def search_team_innings_totals(
    *,
    min_runs: int | None = None,
    max_runs: int | None = None,
    filters: AnalyticsFilters | None = None,
    limit: int = 50,
    connection: duckdb.DuckDBPyConnection | None = None,
) -> list[InningsTotalRecord]:
    """Team innings totals matching every given threshold (e.g. total >= 250)."""

    def _query(con: duckdb.DuckDBPyConnection) -> list[InningsTotalRecord]:
        candidates = highest_team_innings_totals(filters=filters, limit=_FETCH_ALL, connection=con)
        matched = [
            r for r in candidates if (min_runs is None or r.runs >= min_runs) and (max_runs is None or r.runs <= max_runs)
        ]
        return matched[:limit]

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)


def search_successful_chases(
    min_runs: int,
    filters: AnalyticsFilters | None = None,
    limit: int = 50,
    connection: duckdb.DuckDBPyConnection | None = None,
) -> list[InningsTotalRecord]:
    """Successful (target-reaching) chases of at least `min_runs` -- thin wrapper over
    `ipl_intelligence.analytics.matches.highest_successful_chases`'s `min_runs`
    parameter, which applies the threshold in SQL directly."""
    return highest_successful_chases(filters=filters, limit=limit, min_runs=min_runs, connection=connection)


def search_match_aggregate_runs(
    min_total_runs: int,
    filters: AnalyticsFilters | None = None,
    limit: int = 50,
    connection: duckdb.DuckDBPyConnection | None = None,
) -> list[MatchAggregateRunsRecord]:
    """Matches whose combined runs across both main innings (excludes Super Overs,
    which use `innings_number >= 3`) reach `min_total_runs`."""
    base_filters = filters or AnalyticsFilters()
    clauses = ["mt.total_runs >= ?"]
    params: list = [min_total_runs]
    if base_filters.venue_id is not None:
        clauses.append("m.venue_id = ?")
        params.append(base_filters.venue_id)
    if base_filters.season is not None:
        clauses.append("m.season_raw = ?")
        params.append(base_filters.season)
    if base_filters.date_from is not None:
        clauses.append("m.start_date >= ?")
        params.append(base_filters.date_from)
    if base_filters.date_to is not None:
        clauses.append("m.start_date <= ?")
        params.append(base_filters.date_to)
    if base_filters.team_id is not None or base_filters.opponent_team_id is not None:
        clauses.append("EXISTS (SELECT 1 FROM teams t WHERE t.team_id IN (?, ?) AND list_contains(m.teams, t.raw_name))")
        params.extend(
            [
                base_filters.team_id or base_filters.opponent_team_id,
                base_filters.opponent_team_id or base_filters.team_id,
            ]
        )

    sql = f"""
    WITH match_totals AS (
        SELECT match_id,
               SUM(CASE WHEN innings_number = 1 THEN rules_total_runs ELSE 0 END) AS first_innings_runs,
               SUM(CASE WHEN innings_number = 2 THEN rules_total_runs ELSE 0 END) AS second_innings_runs,
               SUM(rules_total_runs) AS total_runs
        FROM innings_state
        WHERE innings_number IN (1, 2)
        GROUP BY match_id
    )
    SELECT mt.match_id, m.season_raw, m.start_date, m.venue_id, m.teams,
           mt.total_runs, mt.first_innings_runs, mt.second_innings_runs
    FROM match_totals mt
    JOIN matches m ON m.match_id = mt.match_id
    WHERE {" AND ".join(clauses)}
    ORDER BY mt.total_runs DESC
    LIMIT {int(limit)}
    """

    def _query(con: duckdb.DuckDBPyConnection) -> list[MatchAggregateRunsRecord]:
        rows = con.execute(sql, params).fetchall()
        cols = [
            "match_id",
            "season_raw",
            "start_date",
            "venue_id",
            "teams",
            "total_runs",
            "first_innings_runs",
            "second_innings_runs",
        ]
        return [MatchAggregateRunsRecord(**dict(zip(cols, row, strict=True))) for row in rows]

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)
