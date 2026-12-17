"""Bowling analytics: per-innings spells and career/scoped aggregate stats.

Built on `deliveries_resolved`/`dismissals_resolved`, reusing Phase 2's over-notation
utilities (`ipl_intelligence.rules.overs`) rather than recomputing them (CLAUDE.md
rule 14). See docs/ANALYTICS_SPEC.md "Phase 3: bowling statistics".
"""

from __future__ import annotations

import duckdb

from ipl_intelligence.analytics.db import PlayerNotFoundError, connect, resolve_display_name
from ipl_intelligence.analytics.filters import AnalyticsFilters, build_where
from ipl_intelligence.analytics.models import BowlingStats, PlayerInningsBowling
from ipl_intelligence.analytics.qualification import NO_QUALIFICATION, Qualification

BOWLING_LEADERBOARD_METRICS = frozenset({"wickets", "economy", "average", "strike_rate", "runs_conceded"})
"""The exact metrics `bowling_leaderboard` supports -- see
`ipl_intelligence.analytics.batting.BATTING_LEADERBOARD_METRICS` for why this is a
module-level constant rather than a local variable."""
from ipl_intelligence.rules.overs import legal_balls_to_cricket_notation, legal_balls_to_numeric_overs

__all__ = [
    "PlayerNotFoundError",
    "list_bowling_innings",
    "get_bowling_stats",
    "bowling_leaderboard",
]


def list_bowling_innings(
    filters: AnalyticsFilters, connection: duckdb.DuckDBPyConnection | None = None
) -> list[PlayerInningsBowling]:
    """Every bowling spell matching `filters` (requires `filters.player_id`)."""
    if filters.player_id is None:
        raise ValueError("filters.player_id is required for list_bowling_innings")

    where_sql, params = build_where(
        filters, player_col="bowler_id", own_team_col="bowling_team_id", opponent_team_col="batting_team_id"
    )

    sql = f"""
    WITH spells AS (
        SELECT match_id, innings_number,
               any_value(bowling_team_id) AS team_id,
               any_value(batting_team_id) AS opponent_team_id,
               any_value(venue_id) AS venue_id,
               any_value(season_raw) AS season_raw,
               any_value(start_date) AS start_date,
               SUM(CASE WHEN is_legal_delivery THEN 1 ELSE 0 END) AS legal_balls,
               SUM(bowler_runs_conceded) AS runs_conceded
        FROM deliveries_resolved
        {where_sql}
        GROUP BY match_id, innings_number
    ),
    wickets_agg AS (
        SELECT match_id, innings_number, COUNT(*) AS wickets
        FROM dismissals_resolved
        WHERE bowler_id = ? AND is_bowler_wicket
        GROUP BY match_id, innings_number
    )
    SELECT
        s.match_id, s.innings_number, s.season_raw, s.start_date,
        s.team_id, s.opponent_team_id, s.venue_id,
        s.legal_balls, s.runs_conceded, COALESCE(w.wickets, 0) AS wickets
    FROM spells s
    LEFT JOIN wickets_agg w ON w.match_id = s.match_id AND w.innings_number = s.innings_number
    ORDER BY s.start_date, s.match_id, s.innings_number
    """
    all_params = [*params, filters.player_id]

    def _query(con: duckdb.DuckDBPyConnection) -> list[PlayerInningsBowling]:
        display_name = resolve_display_name(con, filters.player_id)
        rows = con.execute(sql, all_params).fetchall()
        results = []
        for (
            match_id,
            innings_number,
            season_raw,
            start_date,
            team_id,
            opponent_team_id,
            venue_id,
            legal_balls,
            runs_conceded,
            wickets,
        ) in rows:
            economy = (runs_conceded / legal_balls_to_numeric_overs(legal_balls)) if legal_balls > 0 else None
            economy_reason = None if legal_balls > 0 else "no_legal_balls_bowled"
            results.append(
                PlayerInningsBowling(
                    player_id=filters.player_id,
                    display_name=display_name,
                    match_id=match_id,
                    innings_number=innings_number,
                    season_raw=season_raw,
                    start_date=start_date,
                    team_id=team_id,
                    opponent_team_id=opponent_team_id,
                    venue_id=venue_id,
                    legal_balls=legal_balls,
                    overs_display=legal_balls_to_cricket_notation(legal_balls),
                    runs_conceded=runs_conceded,
                    wickets=wickets,
                    economy=economy,
                    economy_undefined_reason=economy_reason,
                    figures_display=f"{wickets}/{runs_conceded}",
                )
            )
        return results

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)


def get_bowling_stats(
    filters: AnalyticsFilters, connection: duckdb.DuckDBPyConnection | None = None
) -> BowlingStats:
    """Aggregate bowling figures for `filters.player_id` over whatever scope `filters`
    describes. See docs/ANALYTICS_SPEC.md."""
    if filters.player_id is None:
        raise ValueError("filters.player_id is required for get_bowling_stats")

    def _query(con: duckdb.DuckDBPyConnection) -> BowlingStats:
        display_name = resolve_display_name(con, filters.player_id)
        spells = list_bowling_innings(filters, connection=con)

        matches = len({s.match_id for s in spells})
        innings_bowled = len(spells)
        legal_balls = sum(s.legal_balls for s in spells)
        runs_conceded = sum(s.runs_conceded for s in spells)
        wickets = sum(s.wickets for s in spells)

        economy = (runs_conceded / legal_balls_to_numeric_overs(legal_balls)) if legal_balls > 0 else None
        economy_reason = None if legal_balls > 0 else "no_legal_balls_bowled"
        average = (runs_conceded / wickets) if wickets > 0 else None
        average_reason = None if wickets > 0 else "no_wickets"
        strike_rate = (legal_balls / wickets) if wickets > 0 else None
        sr_reason = None if wickets > 0 else "no_wickets"

        best = None
        if spells:
            # Best bowling figures: most wickets first, then fewest runs conceded --
            # see docs/ANALYTICS_SPEC.md "Best bowling figures ranking".
            best = min(spells, key=lambda s: (-s.wickets, s.runs_conceded))

        where_sql, params = build_where(
            filters, player_col="bowler_id", own_team_col="bowling_team_id", opponent_team_col="batting_team_id"
        )
        extras_sql = f"""
        SELECT
            SUM(CASE WHEN is_legal_delivery AND total_runs = 0 THEN 1 ELSE 0 END) AS dot_balls,
            SUM(CASE WHEN batter_runs = 4 AND NOT non_boundary THEN 1 ELSE 0 END) AS fours_conceded,
            SUM(CASE WHEN batter_runs = 6 AND NOT non_boundary THEN 1 ELSE 0 END) AS sixes_conceded
        FROM deliveries_resolved
        {where_sql}
        """
        dot_balls, fours_conceded, sixes_conceded = con.execute(extras_sql, params).fetchone()
        dot_balls = dot_balls or 0
        fours_conceded = fours_conceded or 0
        sixes_conceded = sixes_conceded or 0
        dot_pct = (dot_balls / legal_balls * 100) if legal_balls > 0 else None

        return BowlingStats(
            player_id=filters.player_id,
            display_name=display_name,
            matches=matches,
            innings_bowled=innings_bowled,
            legal_balls=legal_balls,
            overs_display=legal_balls_to_cricket_notation(legal_balls),
            runs_conceded=runs_conceded,
            wickets=wickets,
            economy=economy,
            economy_undefined_reason=economy_reason,
            average=average,
            average_undefined_reason=average_reason,
            strike_rate=strike_rate,
            strike_rate_undefined_reason=sr_reason,
            dot_balls=dot_balls,
            dot_ball_percentage=dot_pct,
            fours_conceded=fours_conceded,
            sixes_conceded=sixes_conceded,
            best_bowling_wickets=best.wickets if best else None,
            best_bowling_runs_conceded=best.runs_conceded if best else None,
            best_bowling_match_id=best.match_id if best else None,
            best_bowling_innings_number=best.innings_number if best else None,
            best_bowling_figures_display=best.figures_display if best else None,
        )

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)


def bowling_leaderboard(
    metric: str,
    *,
    filters: AnalyticsFilters | None = None,
    qualification: Qualification | None = None,
    ascending: bool | None = None,
    limit: int = 10,
    connection: duckdb.DuckDBPyConnection | None = None,
) -> list[BowlingStats]:
    """Top `limit` players by `metric` ("wickets", "economy", "average",
    "strike_rate", "runs_conceded"). "economy"/"average"/"strike_rate" rank *ascending*
    (lower is better); "wickets" ranks descending. Computed as a single grouped DuckDB
    query, not a per-player loop -- see docs/DECISIONS.md.

    `ascending`, if explicitly passed, overrides the metric's natural default
    direction above (added for `ipl_intelligence.query_engine` -- see
    `batting_leaderboard`'s docstring for why).
    """
    if filters is not None and filters.player_id is not None:
        raise ValueError("bowling_leaderboard ranks across players; filters.player_id must be unset")
    base_filters = filters or AnalyticsFilters()

    if metric not in BOWLING_LEADERBOARD_METRICS:
        raise ValueError(
            f"Unknown bowling leaderboard metric {metric!r}; expected one of {sorted(BOWLING_LEADERBOARD_METRICS)}"
        )

    if qualification is None:
        from ipl_intelligence.analytics.qualification import DEFAULT_QUALIFICATIONS

        qualification = DEFAULT_QUALIFICATIONS.get(metric, NO_QUALIFICATION)

    base_where, base_params = build_where(
        base_filters, player_col=None, own_team_col="bowling_team_id", opponent_team_col="batting_team_id"
    )
    bowler_where = f"{base_where} AND bowler_id IS NOT NULL" if base_where else "WHERE bowler_id IS NOT NULL"

    sql = f"""
    WITH spell_agg AS (
        SELECT bowler_id, match_id, innings_number,
               SUM(CASE WHEN is_legal_delivery THEN 1 ELSE 0 END) AS legal_balls,
               SUM(bowler_runs_conceded) AS runs_conceded,
               SUM(CASE WHEN is_legal_delivery AND total_runs = 0 THEN 1 ELSE 0 END) AS dot_balls,
               SUM(CASE WHEN batter_runs = 4 AND NOT non_boundary THEN 1 ELSE 0 END) AS fours_conceded,
               SUM(CASE WHEN batter_runs = 6 AND NOT non_boundary THEN 1 ELSE 0 END) AS sixes_conceded
        FROM deliveries_resolved
        {bowler_where}
        GROUP BY bowler_id, match_id, innings_number
    ),
    wickets_agg AS (
        SELECT bowler_id, match_id, innings_number, COUNT(*) AS wickets
        FROM dismissals_resolved
        WHERE is_bowler_wicket AND bowler_id IS NOT NULL
        GROUP BY bowler_id, match_id, innings_number
    ),
    spells AS (
        SELECT sa.bowler_id, sa.match_id, sa.innings_number,
               sa.legal_balls, sa.runs_conceded, sa.dot_balls, sa.fours_conceded, sa.sixes_conceded,
               COALESCE(wa.wickets, 0) AS wickets
        FROM spell_agg sa
        LEFT JOIN wickets_agg wa
          ON wa.bowler_id = sa.bowler_id AND wa.match_id = sa.match_id AND wa.innings_number = sa.innings_number
    ),
    player_agg AS (
        SELECT
            bowler_id AS player_id,
            COUNT(DISTINCT match_id) AS matches,
            COUNT(*) AS innings_bowled,
            SUM(legal_balls) AS legal_balls,
            SUM(runs_conceded) AS runs_conceded,
            SUM(wickets) AS wickets,
            SUM(dot_balls) AS dot_balls,
            SUM(fours_conceded) AS fours_conceded,
            SUM(sixes_conceded) AS sixes_conceded
        FROM spells
        GROUP BY bowler_id
    ),
    best_figures AS (
        SELECT DISTINCT ON (bowler_id) bowler_id, match_id, innings_number, wickets, runs_conceded
        FROM spells
        ORDER BY bowler_id, wickets DESC, runs_conceded ASC
    )
    SELECT
        p.player_id, pl.display_name, p.matches, p.innings_bowled, p.legal_balls, p.runs_conceded, p.wickets,
        p.dot_balls, p.fours_conceded, p.sixes_conceded,
        bf.wickets, bf.runs_conceded, bf.match_id, bf.innings_number
    FROM player_agg p
    JOIN players pl ON pl.player_id = p.player_id
    LEFT JOIN best_figures bf ON bf.bowler_id = p.player_id
    """

    def _query(con: duckdb.DuckDBPyConnection) -> list[BowlingStats]:
        rows = con.execute(sql, base_params).fetchall()
        results = []
        for (
            player_id,
            display_name,
            matches,
            innings_bowled,
            legal_balls,
            runs_conceded,
            wickets,
            dot_balls,
            fours_conceded,
            sixes_conceded,
            best_wickets,
            best_runs,
            best_match_id,
            best_innings_number,
        ) in rows:
            economy = (runs_conceded / legal_balls_to_numeric_overs(legal_balls)) if legal_balls > 0 else None
            average = (runs_conceded / wickets) if wickets > 0 else None
            strike_rate = (legal_balls / wickets) if wickets > 0 else None
            dot_pct = (dot_balls / legal_balls * 100) if legal_balls > 0 else None
            stats = BowlingStats(
                player_id=player_id,
                display_name=display_name,
                matches=matches,
                innings_bowled=innings_bowled,
                legal_balls=legal_balls,
                overs_display=legal_balls_to_cricket_notation(legal_balls),
                runs_conceded=runs_conceded,
                wickets=wickets,
                economy=economy,
                economy_undefined_reason=None if legal_balls > 0 else "no_legal_balls_bowled",
                average=average,
                average_undefined_reason=None if wickets > 0 else "no_wickets",
                strike_rate=strike_rate,
                strike_rate_undefined_reason=None if wickets > 0 else "no_wickets",
                dot_balls=dot_balls,
                dot_ball_percentage=dot_pct,
                fours_conceded=fours_conceded,
                sixes_conceded=sixes_conceded,
                best_bowling_wickets=best_wickets,
                best_bowling_runs_conceded=best_runs,
                best_bowling_match_id=best_match_id,
                best_bowling_innings_number=best_innings_number,
                best_bowling_figures_display=f"{best_wickets}/{best_runs}" if best_wickets is not None else None,
            )
            if _meets_bowling_qualification(stats, qualification):
                results.append(stats)

        effective_ascending = ascending if ascending is not None else (metric in {"economy", "average", "strike_rate"})
        key_fn = {
            "wickets": lambda s: s.wickets,
            "economy": lambda s: s.economy if s.economy is not None else float("inf"),
            "average": lambda s: s.average if s.average is not None else float("inf"),
            "strike_rate": lambda s: s.strike_rate if s.strike_rate is not None else float("inf"),
            "runs_conceded": lambda s: s.runs_conceded,
        }[metric]
        results.sort(key=key_fn, reverse=not effective_ascending)
        return results[:limit]

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)


def _meets_bowling_qualification(stats: BowlingStats, qualification: Qualification) -> bool:
    if qualification.min_legal_balls_bowled is not None and stats.legal_balls < qualification.min_legal_balls_bowled:
        return False
    if qualification.min_wickets is not None and stats.wickets < qualification.min_wickets:
        return False
    return True
