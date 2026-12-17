"""Structured player comparisons -- pure composition of Phase 3's
`get_batting_stats`/`get_bowling_stats`, never a separate formula. Returns comparable
facts side by side; never a verdict ("Player A is better than Player B") -- see
docs/ANALYTICS_SPEC.md "Phase 4: comparison engine".

Comparing a small, explicitly-named set of players/seasons (2-10, not "every player")
is not the N+1 leaderboard problem Phase 3 hit -- looping `get_batting_stats` here is
correct and fast enough; see docs/DECISIONS.md.
"""

from __future__ import annotations

from dataclasses import replace

import duckdb

from ipl_intelligence.analytics.batting import get_batting_stats
from ipl_intelligence.analytics.bowling import get_bowling_stats
from ipl_intelligence.analytics.db import connect
from ipl_intelligence.analytics.filters import AnalyticsFilters
from ipl_intelligence.analytics.models import BattingStats, BowlingStats


def compare_batting(
    player_ids: list[str],
    filters: AnalyticsFilters | None = None,
    connection: duckdb.DuckDBPyConnection | None = None,
) -> list[BattingStats]:
    """One `BattingStats` per player in `player_ids`, all under the SAME `filters`
    (e.g. the same season/venue/phase/opponent) so the comparison is apples-to-apples.
    Order of the input list is preserved in the result."""
    base_filters = filters or AnalyticsFilters()
    if base_filters.player_id is not None:
        raise ValueError("filters.player_id must be unset; pass player_ids instead")

    def _query(con: duckdb.DuckDBPyConnection) -> list[BattingStats]:
        return [get_batting_stats(replace(base_filters, player_id=pid), connection=con) for pid in player_ids]

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)


def compare_bowling(
    player_ids: list[str],
    filters: AnalyticsFilters | None = None,
    connection: duckdb.DuckDBPyConnection | None = None,
) -> list[BowlingStats]:
    """Bowling equivalent of `compare_batting`."""
    base_filters = filters or AnalyticsFilters()
    if base_filters.player_id is not None:
        raise ValueError("filters.player_id must be unset; pass player_ids instead")

    def _query(con: duckdb.DuckDBPyConnection) -> list[BowlingStats]:
        return [get_bowling_stats(replace(base_filters, player_id=pid), connection=con) for pid in player_ids]

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)


def _discover_seasons(con: duckdb.DuckDBPyConnection, player_id: str, player_col_options: tuple[str, ...]) -> list[str]:
    """The player's seasons in true chronological order: by the date of the season's
    first match, then by the raw key. `season_start_year` alone TIES for "2009" and
    "2009/10" (both 2009), which made their order -- and so which seasons a career
    trend's "first third" contained -- vary between runs (docs/DECISIONS.md "season
    ordering was non-deterministic")."""
    or_clause = " OR ".join(f"{c} = ?" for c in player_col_options)
    rows = con.execute(
        f"SELECT season_raw, MIN(CAST(start_date AS DATE)) AS first_played FROM deliveries_resolved "
        f"WHERE ({or_clause}) AND NOT is_super_over GROUP BY season_raw ORDER BY first_played, season_raw",
        [player_id] * len(player_col_options),
    ).fetchall()
    return [r[0] for r in rows]


def batting_by_season(
    player_id: str,
    seasons: list[str] | None = None,
    filters: AnalyticsFilters | None = None,
    connection: duckdb.DuckDBPyConnection | None = None,
) -> dict[str, BattingStats]:
    """One `BattingStats` per season for `player_id` -- season-by-season progression.
    `seasons` defaults to every season the player has a non-Super-Over batting
    involvement in, discovered from the data (never hardcoded)."""
    base_filters = filters or AnalyticsFilters()
    if base_filters.player_id is not None:
        raise ValueError("filters.player_id must be unset; use the player_id argument")
    if base_filters.season is not None:
        raise ValueError("filters.season must be unset; use the seasons argument")

    def _query(con: duckdb.DuckDBPyConnection) -> dict[str, BattingStats]:
        season_list = seasons if seasons is not None else _discover_seasons(con, player_id, ("batter_id", "non_striker_id"))
        return {
            season: get_batting_stats(replace(base_filters, player_id=player_id, season=season), connection=con)
            for season in season_list
        }

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)


def bowling_by_season(
    player_id: str,
    seasons: list[str] | None = None,
    filters: AnalyticsFilters | None = None,
    connection: duckdb.DuckDBPyConnection | None = None,
) -> dict[str, BowlingStats]:
    """Bowling equivalent of `batting_by_season`."""
    base_filters = filters or AnalyticsFilters()
    if base_filters.player_id is not None:
        raise ValueError("filters.player_id must be unset; use the player_id argument")
    if base_filters.season is not None:
        raise ValueError("filters.season must be unset; use the seasons argument")

    def _query(con: duckdb.DuckDBPyConnection) -> dict[str, BowlingStats]:
        season_list = seasons if seasons is not None else _discover_seasons(con, player_id, ("bowler_id",))
        return {
            season: get_bowling_stats(replace(base_filters, player_id=player_id, season=season), connection=con)
            for season in season_list
        }

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)


def batting_career_vs_season(
    player_id: str,
    season: str,
    filters: AnalyticsFilters | None = None,
    connection: duckdb.DuckDBPyConnection | None = None,
) -> tuple[BattingStats, BattingStats]:
    """(career_stats, season_stats) for `player_id` -- career under `filters` as given
    (season unset), season under the same `filters` plus `season`."""
    base_filters = filters or AnalyticsFilters()
    if base_filters.season is not None:
        raise ValueError("filters.season must be unset; use the season argument")

    def _query(con: duckdb.DuckDBPyConnection) -> tuple[BattingStats, BattingStats]:
        career = get_batting_stats(replace(base_filters, player_id=player_id), connection=con)
        season_stats = get_batting_stats(replace(base_filters, player_id=player_id, season=season), connection=con)
        return career, season_stats

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)


def bowling_career_vs_season(
    player_id: str,
    season: str,
    filters: AnalyticsFilters | None = None,
    connection: duckdb.DuckDBPyConnection | None = None,
) -> tuple[BowlingStats, BowlingStats]:
    """Bowling equivalent of `batting_career_vs_season`."""
    base_filters = filters or AnalyticsFilters()
    if base_filters.season is not None:
        raise ValueError("filters.season must be unset; use the season argument")

    def _query(con: duckdb.DuckDBPyConnection) -> tuple[BowlingStats, BowlingStats]:
        career = get_bowling_stats(replace(base_filters, player_id=player_id), connection=con)
        season_stats = get_bowling_stats(replace(base_filters, player_id=player_id, season=season), connection=con)
        return career, season_stats

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)


_NON_COMPARABLE_FIELDS = frozenset({"best_bowling_match_id", "best_bowling_innings_number"})


def metric_differences(a: BattingStats | BowlingStats, b: BattingStats | BowlingStats) -> dict[str, float | int | None]:
    """`a - b` for every numeric statistic two same-type stat rows share -- a plain,
    directly-computed difference (CLAUDE.md rule 19: a metric difference may always be
    stated; a synthesized "X% better" may not). `None` when either side is undefined
    (e.g. an average with no dismissals). Identifiers and booleans are excluded."""
    if type(a) is not type(b):
        raise ValueError("metric_differences needs two rows of the same stat type")
    out: dict[str, float | int | None] = {}
    for name in type(a).model_fields:
        if name in _NON_COMPARABLE_FIELDS or name.endswith("_id"):
            continue
        va, vb = getattr(a, name), getattr(b, name)
        if isinstance(va, bool) or isinstance(vb, bool):
            continue
        if isinstance(va, (int, float)) or isinstance(vb, (int, float)):
            out[name] = (va - vb) if isinstance(va, (int, float)) and isinstance(vb, (int, float)) else None
    return out
