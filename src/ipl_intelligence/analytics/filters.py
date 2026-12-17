"""Composable analytics filters, shared by every Phase 3 query function.

One filter object + one WHERE-clause builder, instead of a combinatorial explosion of
functions like `get_player_stats_2016()` / `get_player_stats_at_venue()` (the
architecture task brief explicitly warns against this). Every field is optional and
independently combinable.

`deliveries_resolved`/`dismissals_resolved` (`ipl_intelligence.analytics.build`)
already carry `venue_id`, `season_raw`, `start_date`, `batting_team_id`,
`bowling_team_id`, and `is_super_over` directly (denormalized at build time), so no
further joins are needed here -- every filter below is a plain column comparison.
"""

from __future__ import annotations

from dataclasses import dataclass

from ipl_intelligence.analytics.phases import VALID_PHASES, phase_over_range


@dataclass(frozen=True)
class AnalyticsFilters:
    player_id: str | None = None
    team_id: str | None = None
    opponent_team_id: str | None = None
    venue_id: str | None = None
    match_id: str | None = None
    season: str | None = None
    """Exact match against `season_raw` (e.g. "2017" or "2007/08") -- see
    docs/DATA_MODEL.md for why both formats exist and aren't collapsed."""
    date_from: str | None = None
    """Inclusive ISO date string lower bound on `start_date`."""
    date_to: str | None = None
    """Inclusive ISO date string upper bound on `start_date`."""
    phase: str | None = None
    """"powerplay" | "middle" | "death" -- see ipl_intelligence.analytics.phases for
    the centralized 0-indexed over_number boundaries. Applies to any query built from
    deliveries_resolved/dismissals_resolved (both carry over_number); composes with
    every other filter, including Super Over policy and qualification thresholds."""
    match_format: str | None = None
    """Phase 18: "Test" | "ODI" | "T20" -- only meaningful on the all-format database
    (`matchcentre`, whose resolved tables carry a `format` column); leave None on the
    IPL database, which has no such column."""
    include_super_overs: bool = False
    """Default False -- see docs/ANALYTICS_SPEC.md "Super Over handling policy
    (Phase 3 default)". Pass True to include Super Over deliveries explicitly."""

    def __post_init__(self) -> None:
        if self.phase is not None and self.phase not in VALID_PHASES:
            raise ValueError(f"Unknown phase {self.phase!r}; expected one of {sorted(VALID_PHASES)}")


def build_where(
    filters: AnalyticsFilters,
    *,
    player_col: str | tuple[str, ...] | None = None,
    own_team_col: str | None = None,
    opponent_team_col: str | None = None,
) -> tuple[str, list]:
    """Build a parametrized SQL WHERE clause (DuckDB `?` placeholders) for a query
    against `deliveries_resolved` or `dismissals_resolved`.

    `player_col`/`own_team_col`/`opponent_team_col` let the caller say which resolved
    column means "the player/team this query is about" -- e.g. bowling queries pass
    `player_col="bowler_id"`, `own_team_col="bowling_team_id"`,
    `opponent_team_col="batting_team_id"`. `player_col` may be a tuple of columns
    (OR-ed together) for "was involved" checks that span more than one column -- e.g.
    batting-innings detection needs `("batter_id", "non_striker_id")` since a not-out
    batter who only ever stood at the non-striker's end still batted in that innings.
    """
    clauses: list[str] = []
    params: list = []

    if filters.player_id is not None:
        if player_col is None:
            raise ValueError("filters.player_id set but this query has no player_col")
        if isinstance(player_col, tuple):
            or_clause = " OR ".join(f"{c} = ?" for c in player_col)
            clauses.append(f"({or_clause})")
            params.extend([filters.player_id] * len(player_col))
        else:
            clauses.append(f"{player_col} = ?")
            params.append(filters.player_id)

    if filters.team_id is not None:
        if own_team_col is None:
            raise ValueError("filters.team_id set but this query has no own_team_col")
        clauses.append(f"{own_team_col} = ?")
        params.append(filters.team_id)

    if filters.opponent_team_id is not None:
        if opponent_team_col is None:
            raise ValueError("filters.opponent_team_id set but this query has no opponent_team_col")
        clauses.append(f"{opponent_team_col} = ?")
        params.append(filters.opponent_team_id)

    if filters.venue_id is not None:
        clauses.append("venue_id = ?")
        params.append(filters.venue_id)

    if filters.match_id is not None:
        clauses.append("match_id = ?")
        params.append(filters.match_id)

    if filters.season is not None:
        clauses.append("season_raw = ?")
        params.append(filters.season)

    if filters.date_from is not None:
        clauses.append("start_date >= ?")
        params.append(filters.date_from)

    if filters.date_to is not None:
        clauses.append("start_date <= ?")
        params.append(filters.date_to)

    if filters.match_format is not None:
        clauses.append("format = ?")
        params.append(filters.match_format)

    if filters.phase is not None:
        lo, hi = phase_over_range(filters.phase)
        clauses.append("over_number BETWEEN ? AND ?")
        params.extend([lo, hi])

    if not filters.include_super_overs:
        clauses.append("NOT is_super_over")

    where_sql = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    return where_sql, params
