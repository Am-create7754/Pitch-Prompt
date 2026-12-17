"""Batter-vs-bowler matchup engine and matchup discovery/ranking.

Built entirely on `deliveries_resolved`/`dismissals_resolved`'s already-computed
Phase 2 rule fields (`counts_as_batter_ball`, `bowler_runs_conceded`,
`is_bowler_wicket`, ...) -- no cricket rule is reimplemented here (CLAUDE.md rule 14).
Composes with `AnalyticsFilters` (season/venue/phase/date-range/Super-Over policy)
exactly like every other Phase 3/4 query. See docs/ANALYTICS_SPEC.md "Phase 4:
batter-vs-bowler matchups".
"""

from __future__ import annotations

import re

import duckdb

from ipl_intelligence.analytics.db import connect, resolve_display_name
from ipl_intelligence.analytics.filters import AnalyticsFilters, build_where
from ipl_intelligence.analytics.models import Matchup
from ipl_intelligence.analytics.qualification import NO_QUALIFICATION, Qualification

MATCHUP_METRICS = {"balls", "runs", "dismissals", "strike_rate", "dot_ball_percentage", "fours", "sixes"}

_KNOWN_COLUMNS = (
    "batter_id",
    "bowler_id",
    "non_striker_id",
    "batting_team_id",
    "bowling_team_id",
    "venue_id",
    "match_id",
    "season_raw",
    "start_date",
    "over_number",
    "is_super_over",
    "player_out_id",
)
_COLUMN_PATTERN = re.compile(r"\b(" + "|".join(_KNOWN_COLUMNS) + r")\b")


def _dismissals_col(col: str) -> str:
    """`dismissals_resolved` has no `batter_id` column -- the dismissed batter is
    `player_out_id`. `bowler_id` is present directly on both tables."""
    return "player_out_id" if col == "batter_id" else col


def _scope_to_alias(where_sql: str, alias: str) -> str:
    """Rewrites an unqualified WHERE clause (built for a bare `deliveries_resolved`
    FROM) to reference a table alias instead, so it can be reused in a query that
    aliases the table -- avoids hand-duplicating the clause-building logic."""
    if not where_sql:
        return ""
    return _COLUMN_PATTERN.sub(lambda m: f"{alias}.{m.group(0)}", where_sql)


def _matchup_agg_sql(where_sql: str, group_cols: str) -> str:
    """Grouped SQL computing raw matchup figures (before dot-ball/dismissal
    adjustment) per `group_cols` (e.g. "bowler_id" or "batter_id, bowler_id")."""
    return f"""
    SELECT {group_cols},
           COUNT(DISTINCT match_id) AS matches,
           COUNT(DISTINCT match_id || '_' || innings_number) AS innings,
           COALESCE(SUM(batter_runs), 0) AS runs,
           COALESCE(SUM(CASE WHEN counts_as_batter_ball THEN 1 ELSE 0 END), 0) AS balls,
           COALESCE(SUM(CASE WHEN is_legal_delivery AND batter_runs = 0 THEN 1 ELSE 0 END), 0) AS dot_balls_raw,
           COALESCE(SUM(CASE WHEN batter_runs = 4 AND NOT non_boundary THEN 1 ELSE 0 END), 0) AS fours,
           COALESCE(SUM(CASE WHEN batter_runs = 6 AND NOT non_boundary THEN 1 ELSE 0 END), 0) AS sixes
    FROM deliveries_resolved
    {where_sql}
    GROUP BY {group_cols}
    """


def _own_dismissal_dot_exclusion_sql(where_sql: str, group_cols_aliased: str) -> str:
    # Dot balls exclude the specific delivery on which the batter was themselves
    # dismissed, matching the Phase 3 batting dot-ball refinement
    # (docs/ANALYTICS_SPEC.md "Dot balls (batter, refined)") -- a wicket for the
    # *other* batter (e.g. non-striker run out) must still count as a dot for this one.
    aliased_where = _scope_to_alias(where_sql, "dr")
    return f"""
    SELECT {group_cols_aliased}, COUNT(*) AS excluded_dots
    FROM deliveries_resolved dr
    {aliased_where}
    AND dr.is_legal_delivery AND dr.batter_runs = 0
    AND EXISTS (
        SELECT 1 FROM dismissals_resolved x
        WHERE x.delivery_id = dr.delivery_id AND x.player_out_id = dr.batter_id AND x.is_team_wicket
    )
    GROUP BY {group_cols_aliased}
    """


def _row_to_matchup(
    batter_id: str,
    batter_name: str,
    bowler_id: str,
    bowler_name: str,
    matches: int,
    innings: int,
    runs: int,
    balls: int,
    dot_balls: int,
    fours: int,
    sixes: int,
    dismissals: int,
) -> Matchup:
    strike_rate = (runs / balls * 100) if balls > 0 else None
    dot_pct = (dot_balls / balls * 100) if balls > 0 else None
    return Matchup(
        batter_id=batter_id,
        batter_display_name=batter_name,
        bowler_id=bowler_id,
        bowler_display_name=bowler_name,
        matches=matches,
        innings=innings,
        runs=runs,
        balls=balls,
        strike_rate=strike_rate,
        strike_rate_undefined_reason=None if balls > 0 else "no_balls",
        dismissals=dismissals,
        dot_balls=dot_balls,
        dot_ball_percentage=dot_pct,
        fours=fours,
        sixes=sixes,
        boundary_runs=fours * 4 + sixes * 6,
        sample_size=balls,
    )


def get_matchup(
    batter_id: str,
    bowler_id: str,
    filters: AnalyticsFilters | None = None,
    connection: duckdb.DuckDBPyConnection | None = None,
) -> Matchup:
    """The head-to-head record between one batter and one bowler. Returns a
    zero-valued `Matchup` (not an error) when the pair never faced each other under
    `filters` -- both player ids must exist, but a nonexistent *pairing* is a valid,
    provable empty result, not a failure."""
    base_filters = filters or AnalyticsFilters()
    if base_filters.player_id is not None:
        raise ValueError("get_matchup takes batter_id/bowler_id directly; filters.player_id must be unset")

    where_sql, params = build_where(
        base_filters, player_col=None, own_team_col="batting_team_id", opponent_team_col="bowling_team_id"
    )
    pair_where = f"{where_sql} AND batter_id = ? AND bowler_id = ?" if where_sql else "WHERE batter_id = ? AND bowler_id = ?"
    pair_params = [*params, batter_id, bowler_id]

    def _query(con: duckdb.DuckDBPyConnection) -> Matchup:
        batter_name = resolve_display_name(con, batter_id)
        bowler_name = resolve_display_name(con, bowler_id)

        row = con.execute(_matchup_agg_sql(pair_where, "batter_id, bowler_id"), pair_params).fetchone()
        if row is None:
            matches, innings, runs, balls, dot_raw, fours, sixes = 0, 0, 0, 0, 0, 0, 0
        else:
            _b, _bo, matches, innings, runs, balls, dot_raw, fours, sixes = row

        own_dismissal_dots = con.execute(
            _own_dismissal_dot_exclusion_sql(pair_where, "dr.batter_id, dr.bowler_id"), pair_params
        ).fetchone()
        dot_balls = dot_raw - (own_dismissal_dots[2] if own_dismissal_dots else 0)

        dismissal_where = pair_where.replace("batter_id = ?", "player_out_id = ?", 1)
        dismissals = con.execute(
            f"SELECT COUNT(*) FROM dismissals_resolved {dismissal_where} AND is_bowler_wicket", pair_params
        ).fetchone()[0]

        return _row_to_matchup(
            batter_id, batter_name, bowler_id, bowler_name, matches, innings, runs, balls, dot_balls, fours, sixes, dismissals
        )

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)


def batter_vs_bowlers(
    batter_id: str,
    *,
    filters: AnalyticsFilters | None = None,
    qualification: Qualification | None = None,
    metric: str = "balls",
    ascending: bool = False,
    limit: int = 10,
    connection: duckdb.DuckDBPyConnection | None = None,
) -> list[Matchup]:
    """Every bowler `batter_id` has faced, ranked by `metric` -- e.g. "which bowlers
    dismissed batter X most" (`metric="dismissals"`), "lowest/highest SR against
    batter X" (`metric="strike_rate"`, `ascending=True`/`False`)."""
    return _discover_matchups(
        fixed_player_id=batter_id,
        fixed_col="batter_id",
        other_col="bowler_id",
        filters=filters,
        qualification=qualification,
        metric=metric,
        ascending=ascending,
        limit=limit,
        connection=connection,
    )


def bowler_vs_batters(
    bowler_id: str,
    *,
    filters: AnalyticsFilters | None = None,
    qualification: Qualification | None = None,
    metric: str = "runs",
    ascending: bool = False,
    limit: int = 10,
    connection: duckdb.DuckDBPyConnection | None = None,
) -> list[Matchup]:
    """Every batter `bowler_id` has bowled to, ranked by `metric` -- e.g. "batters who
    scored most runs against bowler Y" (`metric="runs"`)."""
    return _discover_matchups(
        fixed_player_id=bowler_id,
        fixed_col="bowler_id",
        other_col="batter_id",
        filters=filters,
        qualification=qualification,
        metric=metric,
        ascending=ascending,
        limit=limit,
        connection=connection,
    )


def _discover_matchups(
    *,
    fixed_player_id: str,
    fixed_col: str,
    other_col: str,
    filters: AnalyticsFilters | None,
    qualification: Qualification | None,
    metric: str,
    ascending: bool,
    limit: int,
    connection: duckdb.DuckDBPyConnection | None,
) -> list[Matchup]:
    if metric not in MATCHUP_METRICS:
        raise ValueError(f"Unknown matchup metric {metric!r}; expected one of {sorted(MATCHUP_METRICS)}")
    base_filters = filters or AnalyticsFilters()
    if base_filters.player_id is not None:
        raise ValueError("filters.player_id must be unset; pass the fixed player as the primary argument")
    qualification = qualification or NO_QUALIFICATION

    where_sql, params = build_where(
        base_filters, player_col=None, own_team_col="batting_team_id", opponent_team_col="bowling_team_id"
    )
    fixed_where = f"{where_sql} AND {fixed_col} = ?" if where_sql else f"WHERE {fixed_col} = ?"
    fixed_params = [*params, fixed_player_id]

    def _query(con: duckdb.DuckDBPyConnection) -> list[Matchup]:
        resolve_display_name(con, fixed_player_id)  # raises PlayerNotFoundError if unknown

        rows = con.execute(_matchup_agg_sql(fixed_where, other_col), fixed_params).fetchall()

        dismissal_fixed_col = _dismissals_col(fixed_col)
        dismissal_group_col = _dismissals_col(other_col)
        dismissal_where = f"{where_sql} AND {dismissal_fixed_col} = ?" if where_sql else f"WHERE {dismissal_fixed_col} = ?"
        dismissal_rows = dict(
            con.execute(
                f"SELECT {dismissal_group_col}, COUNT(*) FROM dismissals_resolved {dismissal_where} AND is_bowler_wicket "
                f"GROUP BY {dismissal_group_col}",
                fixed_params,
            ).fetchall()
        )
        own_dismissal_rows = dict(
            con.execute(
                _own_dismissal_dot_exclusion_sql(fixed_where, f"dr.{other_col}"), fixed_params
            ).fetchall()
        )

        name_cache: dict[str, str] = {fixed_player_id: resolve_display_name(con, fixed_player_id)}

        def _name(pid: str) -> str:
            if pid not in name_cache:
                name_cache[pid] = con.execute(
                    "SELECT display_name FROM players WHERE player_id = ?", [pid]
                ).fetchone()[0]
            return name_cache[pid]

        results = []
        for other_id, matches, innings, runs, balls, dot_raw, fours, sixes in rows:
            if other_id is None:
                continue
            dismissals = dismissal_rows.get(other_id, 0)
            dot_balls = dot_raw - own_dismissal_rows.get(other_id, 0)

            if fixed_col == "batter_id":
                matchup = _row_to_matchup(
                    fixed_player_id, name_cache[fixed_player_id], other_id, _name(other_id),
                    matches, innings, runs, balls, dot_balls, fours, sixes, dismissals,
                )
            else:
                matchup = _row_to_matchup(
                    other_id, _name(other_id), fixed_player_id, name_cache[fixed_player_id],
                    matches, innings, runs, balls, dot_balls, fours, sixes, dismissals,
                )

            if _meets_matchup_qualification(matchup, qualification):
                results.append(matchup)

        key_fn = {
            "balls": lambda m: m.balls,
            "runs": lambda m: m.runs,
            "dismissals": lambda m: m.dismissals,
            "strike_rate": lambda m: m.strike_rate if m.strike_rate is not None else -1,
            "dot_ball_percentage": lambda m: m.dot_ball_percentage if m.dot_ball_percentage is not None else -1,
            "fours": lambda m: m.fours,
            "sixes": lambda m: m.sixes,
        }[metric]
        other_id_key = (lambda m: m.bowler_id) if fixed_col == "batter_id" else (lambda m: m.batter_id)
        # Deterministic tie-break: secondary sort by the other player's id, ascending,
        # regardless of the primary metric's sort direction.
        if ascending:
            results.sort(key=lambda m: (key_fn(m), other_id_key(m)))
        else:
            results.sort(key=lambda m: (-key_fn(m), other_id_key(m)))
        return results[:limit]

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)


def most_frequent_matchups(
    filters: AnalyticsFilters | None = None,
    qualification: Qualification | None = None,
    limit: int = 10,
    connection: duckdb.DuckDBPyConnection | None = None,
) -> list[Matchup]:
    """The batter-bowler pairs with the largest sample size (most balls faced) across
    the whole dataset (or scoped by `filters`) -- a single grouped query over every
    pair, not a per-pair loop."""
    base_filters = filters or AnalyticsFilters()
    if base_filters.player_id is not None:
        raise ValueError("most_frequent_matchups ranks across all pairs; filters.player_id must be unset")
    qualification = qualification or NO_QUALIFICATION

    where_sql, params = build_where(
        base_filters, player_col=None, own_team_col="batting_team_id", opponent_team_col="bowling_team_id"
    )
    pair_where = f"{where_sql} AND batter_id IS NOT NULL AND bowler_id IS NOT NULL" if where_sql else (
        "WHERE batter_id IS NOT NULL AND bowler_id IS NOT NULL"
    )

    def _query(con: duckdb.DuckDBPyConnection) -> list[Matchup]:
        rows = con.execute(_matchup_agg_sql(pair_where, "batter_id, bowler_id"), params).fetchall()

        dismissal_pair_where = (
            f"{where_sql} AND player_out_id IS NOT NULL AND bowler_id IS NOT NULL"
            if where_sql
            else "WHERE player_out_id IS NOT NULL AND bowler_id IS NOT NULL"
        )
        dismissal_rows = dict(
            (f"{b}||{bo}", c)
            for b, bo, c in con.execute(
                f"SELECT player_out_id, bowler_id, COUNT(*) FROM dismissals_resolved "
                f"{dismissal_pair_where} AND is_bowler_wicket GROUP BY player_out_id, bowler_id",
                params,
            ).fetchall()
        )
        own_dismissal_rows = dict(
            (f"{b}||{bo}", c)
            for b, bo, c in con.execute(
                _own_dismissal_dot_exclusion_sql(pair_where, "dr.batter_id, dr.bowler_id"), params
            ).fetchall()
        )

        name_cache: dict[str, str] = {}

        def _name(pid: str) -> str:
            if pid not in name_cache:
                name_cache[pid] = con.execute(
                    "SELECT display_name FROM players WHERE player_id = ?", [pid]
                ).fetchone()[0]
            return name_cache[pid]

        results = []
        for batter_id, bowler_id, matches, innings, runs, balls, dot_raw, fours, sixes in rows:
            pair_key = f"{batter_id}||{bowler_id}"
            dismissals = dismissal_rows.get(pair_key, 0)
            dot_balls = dot_raw - own_dismissal_rows.get(pair_key, 0)
            matchup = _row_to_matchup(
                batter_id, _name(batter_id), bowler_id, _name(bowler_id),
                matches, innings, runs, balls, dot_balls, fours, sixes, dismissals,
            )
            if _meets_matchup_qualification(matchup, qualification):
                results.append(matchup)

        results.sort(key=lambda m: (-m.balls, m.batter_id, m.bowler_id))
        return results[:limit]

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)


def _meets_matchup_qualification(matchup: Matchup, qualification: Qualification) -> bool:
    if qualification.min_balls_faced is not None and matchup.balls < qualification.min_balls_faced:
        return False
    return True
