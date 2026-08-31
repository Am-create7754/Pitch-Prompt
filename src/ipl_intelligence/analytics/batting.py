"""Batting analytics: per-innings performances and career/scoped aggregate stats.

Built entirely on `deliveries_resolved`/`dismissals_resolved`
(`ipl_intelligence.analytics.build`), which already carry Phase 2's rule-derived
fields (`counts_as_batter_ball`, etc.) -- no cricket rule is recomputed here
(CLAUDE.md rule 14). See docs/ANALYTICS_SPEC.md "Phase 3: batting statistics" for the
exact formula for every field below.
"""

from __future__ import annotations

import duckdb

from ipl_intelligence.analytics.db import PlayerNotFoundError, connect, resolve_display_name
from ipl_intelligence.analytics.filters import AnalyticsFilters, build_where
from ipl_intelligence.analytics.models import BattingStats, PlayerInningsBatting
from ipl_intelligence.analytics.qualification import NO_QUALIFICATION, Qualification

BATTING_LEADERBOARD_METRICS = frozenset(
    {"runs", "average", "strike_rate", "fours", "sixes", "hundreds", "fifties", "highest_score"}
)
"""The exact metrics `batting_leaderboard` supports -- the single source of truth,
importable by other modules (e.g. `ipl_intelligence.query_engine`) instead of
duplicating this list (CLAUDE.md rule 14's "don't reimplement" spirit applied to
capability metadata, not just cricket rules)."""

__all__ = [
    "PlayerNotFoundError",
    "list_batting_innings",
    "get_batting_stats",
    "batting_leaderboard",
]


def list_batting_innings(
    filters: AnalyticsFilters, connection: duckdb.DuckDBPyConnection | None = None
) -> list[PlayerInningsBatting]:
    """Every batting innings performance matching `filters` (requires `filters.player_id`).

    Includes an innings where the player was present only as non-striker (0 runs, 0
    balls faced, not out) -- they were still "at the crease" for that innings, which
    matters for an accurate `matches`/`innings` count even though it never affects any
    sum-based figure.
    """
    if filters.player_id is None:
        raise ValueError("filters.player_id is required for list_batting_innings")

    involved_where, involved_params = build_where(
        filters,
        player_col=("batter_id", "non_striker_id"),
        own_team_col="batting_team_id",
        opponent_team_col="bowling_team_id",
    )
    batting_where, batting_params = build_where(
        filters,
        player_col="batter_id",
        own_team_col="batting_team_id",
        opponent_team_col="bowling_team_id",
    )

    sql = f"""
    WITH involved AS (
        SELECT match_id, innings_number,
               any_value(batting_team_id) AS team_id,
               any_value(bowling_team_id) AS opponent_team_id,
               any_value(venue_id) AS venue_id,
               any_value(season_raw) AS season_raw,
               any_value(start_date) AS start_date
        FROM deliveries_resolved
        {involved_where}
        GROUP BY match_id, innings_number
    ),
    batting_rows AS (
        SELECT match_id, innings_number,
               SUM(batter_runs) AS runs,
               SUM(CASE WHEN counts_as_batter_ball THEN 1 ELSE 0 END) AS balls_faced,
               SUM(CASE WHEN batter_runs = 4 AND NOT non_boundary THEN 1 ELSE 0 END) AS fours,
               SUM(CASE WHEN batter_runs = 6 AND NOT non_boundary THEN 1 ELSE 0 END) AS sixes
        FROM deliveries_resolved
        {batting_where}
        GROUP BY match_id, innings_number
    ),
    dismissal_info AS (
        SELECT match_id, innings_number, kind
        FROM dismissals_resolved
        WHERE player_out_id = ? AND is_team_wicket
    )
    SELECT
        inv.match_id, inv.innings_number, inv.season_raw, inv.start_date,
        inv.team_id, inv.opponent_team_id, inv.venue_id,
        COALESCE(br.runs, 0) AS runs,
        COALESCE(br.balls_faced, 0) AS balls_faced,
        COALESCE(br.fours, 0) AS fours,
        COALESCE(br.sixes, 0) AS sixes,
        d.kind AS dismissal_kind
    FROM involved inv
    LEFT JOIN batting_rows br ON br.match_id = inv.match_id AND br.innings_number = inv.innings_number
    LEFT JOIN dismissal_info d ON d.match_id = inv.match_id AND d.innings_number = inv.innings_number
    ORDER BY inv.start_date, inv.match_id, inv.innings_number
    """
    params = [*involved_params, *batting_params, filters.player_id]

    def _query(con: duckdb.DuckDBPyConnection) -> list[PlayerInningsBatting]:
        display_name = resolve_display_name(con, filters.player_id)
        rows = con.execute(sql, params).fetchall()
        results = []
        for (
            match_id,
            innings_number,
            season_raw,
            start_date,
            team_id,
            opponent_team_id,
            venue_id,
            runs,
            balls_faced,
            fours,
            sixes,
            dismissal_kind,
        ) in rows:
            strike_rate = (runs / balls_faced * 100) if balls_faced > 0 else None
            sr_reason = None if balls_faced > 0 else "no_balls_faced"
            results.append(
                PlayerInningsBatting(
                    player_id=filters.player_id,
                    display_name=display_name,
                    match_id=match_id,
                    innings_number=innings_number,
                    season_raw=season_raw,
                    start_date=start_date,
                    team_id=team_id,
                    opponent_team_id=opponent_team_id,
                    venue_id=venue_id,
                    runs=runs,
                    balls_faced=balls_faced,
                    fours=fours,
                    sixes=sixes,
                    strike_rate=strike_rate,
                    strike_rate_undefined_reason=sr_reason,
                    is_out=dismissal_kind is not None,
                    dismissal_kind=dismissal_kind,
                )
            )
        return results

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)


def get_batting_stats(
    filters: AnalyticsFilters, connection: duckdb.DuckDBPyConnection | None = None
) -> BattingStats:
    """Aggregate batting figures for `filters.player_id` over whatever scope `filters`
    describes (career if no other filter is set). See docs/ANALYTICS_SPEC.md."""
    if filters.player_id is None:
        raise ValueError("filters.player_id is required for get_batting_stats")

    def _query(con: duckdb.DuckDBPyConnection) -> BattingStats:
        display_name = resolve_display_name(con, filters.player_id)
        innings = list_batting_innings(filters, connection=con)

        matches = len({i.match_id for i in innings})
        innings_count = len(innings)
        not_outs = sum(1 for i in innings if not i.is_out)
        runs = sum(i.runs for i in innings)
        balls_faced = sum(i.balls_faced for i in innings)
        fours = sum(i.fours for i in innings)
        sixes = sum(i.sixes for i in innings)

        highest_score = None
        highest_score_not_out = None
        if innings:
            highest_score = max(i.runs for i in innings)
            top_innings = [i for i in innings if i.runs == highest_score]
            highest_score_not_out = any(not i.is_out for i in top_innings)

        times_out = innings_count - not_outs
        average = (runs / times_out) if times_out > 0 else None
        average_reason = None if times_out > 0 else "no_dismissals"
        strike_rate = (runs / balls_faced * 100) if balls_faced > 0 else None
        sr_reason = None if balls_faced > 0 else "no_balls_faced"

        thirties_plus = sum(1 for i in innings if i.runs >= 30)
        fifties = sum(1 for i in innings if 50 <= i.runs < 100)
        hundreds = sum(1 for i in innings if i.runs >= 100)

        dot_where, dot_params = build_where(
            filters,
            player_col="batter_id",
            own_team_col="batting_team_id",
            opponent_team_col="bowling_team_id",
        )
        dot_sql = f"""
        SELECT COUNT(*) FROM deliveries_resolved dr
        {dot_where}
        AND is_legal_delivery AND batter_runs = 0
        AND NOT EXISTS (
            SELECT 1 FROM dismissals_resolved x
            WHERE x.delivery_id = dr.delivery_id AND x.player_out_id = ? AND x.is_team_wicket
        )
        """
        dot_balls = con.execute(dot_sql, [*dot_params, filters.player_id]).fetchone()[0]
        dot_pct = (dot_balls / balls_faced * 100) if balls_faced > 0 else None

        return BattingStats(
            player_id=filters.player_id,
            display_name=display_name,
            matches=matches,
            innings=innings_count,
            not_outs=not_outs,
            runs=runs,
            balls_faced=balls_faced,
            highest_score=highest_score,
            highest_score_is_not_out=highest_score_not_out,
            average=average,
            average_undefined_reason=average_reason,
            strike_rate=strike_rate,
            strike_rate_undefined_reason=sr_reason,
            fours=fours,
            sixes=sixes,
            dot_balls=dot_balls,
            dot_ball_percentage=dot_pct,
            thirties_plus=thirties_plus,
            fifties=fifties,
            hundreds=hundreds,
        )

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)


def batting_leaderboard(
    metric: str,
    *,
    filters: AnalyticsFilters | None = None,
    qualification: Qualification | None = None,
    ascending: bool | None = None,
    limit: int = 10,
    connection: duckdb.DuckDBPyConnection | None = None,
) -> list[BattingStats]:
    """Top `limit` players by `metric` ("runs", "average", "strike_rate", "fours",
    "sixes", "hundreds", "fifties", "highest_score"), scoped by `filters` (no
    `filters.player_id` -- this ranks across players). Count-based metrics ("runs",
    "fours", ...) get no default qualification; rate-based metrics ("average",
    "strike_rate") default per `qualification.DEFAULT_QUALIFICATIONS`.

    `ascending` defaults to `None`, meaning descending (highest first) -- every
    supported metric is naturally "more is better". Pass `ascending=True` explicitly
    for a "lowest X, qualified" query (e.g. lowest strike rate); added for
    `ipl_intelligence.query_engine` (Phase 5), which represents ranking direction as a
    first-class, caller-controlled field rather than a fixed per-metric default -- see
    docs/DECISIONS.md.

    Computed as a single grouped DuckDB aggregate query (not a per-player loop over
    `get_batting_stats`) so it stays fast across the full ~900-player dataset -- see
    docs/DECISIONS.md "Phase 3 leaderboard performance design".
    """
    if filters is not None and filters.player_id is not None:
        raise ValueError("batting_leaderboard ranks across players; filters.player_id must be unset")
    base_filters = filters or AnalyticsFilters()

    if metric not in BATTING_LEADERBOARD_METRICS:
        raise ValueError(
            f"Unknown batting leaderboard metric {metric!r}; expected one of {sorted(BATTING_LEADERBOARD_METRICS)}"
        )

    if qualification is None:
        from ipl_intelligence.analytics.qualification import DEFAULT_QUALIFICATIONS

        qualification = DEFAULT_QUALIFICATIONS.get(metric, NO_QUALIFICATION)

    base_where, base_params = build_where(
        base_filters, player_col=None, own_team_col="batting_team_id", opponent_team_col="bowling_team_id"
    )

    def _and(extra: str) -> str:
        return f"{base_where} AND {extra}" if base_where else f"WHERE {extra}"

    batter_where = _and("batter_id IS NOT NULL")
    non_striker_where = _and("non_striker_id IS NOT NULL")

    # `involved` mirrors list_batting_innings' definition exactly: an innings counts
    # if the player was batter OR non-striker at any point -- confirmed necessary by
    # a real case (RG Sharma, match 501269 innings 2: run out at the non-striker's
    # end having never faced a ball -- a genuine dismissed innings with 0 balls
    # faced, which a batter_id-only grouping would silently drop). See
    # docs/DECISIONS.md.
    sql = f"""
    WITH involved AS (
        SELECT batter_id AS player_id, match_id, innings_number FROM deliveries_resolved {batter_where}
        UNION
        SELECT non_striker_id AS player_id, match_id, innings_number FROM deliveries_resolved {non_striker_where}
    ),
    batting_rows AS (
        SELECT batter_id AS player_id, match_id, innings_number,
               SUM(batter_runs) AS runs,
               SUM(CASE WHEN counts_as_batter_ball THEN 1 ELSE 0 END) AS balls_faced,
               SUM(CASE WHEN batter_runs = 4 AND NOT non_boundary THEN 1 ELSE 0 END) AS fours,
               SUM(CASE WHEN batter_runs = 6 AND NOT non_boundary THEN 1 ELSE 0 END) AS sixes
        FROM deliveries_resolved
        {batter_where}
        GROUP BY batter_id, match_id, innings_number
    ),
    dismissed AS (
        SELECT DISTINCT player_out_id AS player_id, match_id, innings_number
        FROM dismissals_resolved
        WHERE is_team_wicket AND player_out_id IS NOT NULL
    ),
    innings_outcome AS (
        SELECT
            inv.player_id, inv.match_id, inv.innings_number,
            COALESCE(br.runs, 0) AS runs,
            COALESCE(br.balls_faced, 0) AS balls_faced,
            COALESCE(br.fours, 0) AS fours,
            COALESCE(br.sixes, 0) AS sixes,
            (ds.player_id IS NOT NULL) AS is_out
        FROM involved inv
        LEFT JOIN batting_rows br
          ON br.player_id = inv.player_id AND br.match_id = inv.match_id AND br.innings_number = inv.innings_number
        LEFT JOIN dismissed ds
          ON ds.player_id = inv.player_id AND ds.match_id = inv.match_id AND ds.innings_number = inv.innings_number
    ),
    ranked AS (
        SELECT *, runs = MAX(runs) OVER (PARTITION BY player_id) AS is_top_score
        FROM innings_outcome
    ),
    top_score_status AS (
        SELECT player_id, bool_or(NOT is_out) AS highest_score_is_not_out
        FROM ranked WHERE is_top_score
        GROUP BY player_id
    ),
    dot_balls_agg AS (
        SELECT dr.batter_id AS player_id, COUNT(*) AS dot_balls
        FROM deliveries_resolved dr
        {batter_where}
        AND dr.is_legal_delivery AND dr.batter_runs = 0
        AND NOT EXISTS (
            SELECT 1 FROM dismissals_resolved x
            WHERE x.delivery_id = dr.delivery_id AND x.player_out_id = dr.batter_id AND x.is_team_wicket
        )
        GROUP BY dr.batter_id
    ),
    player_agg AS (
        SELECT
            player_id,
            COUNT(DISTINCT match_id) AS matches,
            COUNT(*) AS innings,
            SUM(CASE WHEN NOT is_out THEN 1 ELSE 0 END) AS not_outs,
            SUM(runs) AS runs,
            SUM(balls_faced) AS balls_faced,
            SUM(fours) AS fours,
            SUM(sixes) AS sixes,
            MAX(runs) AS highest_score,
            SUM(CASE WHEN runs >= 30 THEN 1 ELSE 0 END) AS thirties_plus,
            SUM(CASE WHEN runs >= 50 AND runs < 100 THEN 1 ELSE 0 END) AS fifties,
            SUM(CASE WHEN runs >= 100 THEN 1 ELSE 0 END) AS hundreds
        FROM innings_outcome
        GROUP BY player_id
    )
    SELECT
        p.player_id, pl.display_name, p.matches, p.innings, p.not_outs, p.runs, p.balls_faced,
        p.highest_score, ts.highest_score_is_not_out,
        p.fours, p.sixes, COALESCE(db.dot_balls, 0) AS dot_balls,
        p.thirties_plus, p.fifties, p.hundreds
    FROM player_agg p
    JOIN players pl ON pl.player_id = p.player_id
    LEFT JOIN top_score_status ts ON ts.player_id = p.player_id
    LEFT JOIN dot_balls_agg db ON db.player_id = p.player_id
    """

    def _query(con: duckdb.DuckDBPyConnection) -> list[BattingStats]:
        # base_where (and thus base_params) is repeated once per occurrence of
        # batter_where/non_striker_where in the SQL above: involved (x2), batting_rows
        # (x1), dot_balls_agg (x1) = 4 occurrences.
        rows = con.execute(sql, base_params * 4).fetchall()
        results = []
        for (
            player_id,
            display_name,
            matches,
            innings,
            not_outs,
            runs,
            balls_faced,
            highest_score,
            highest_score_not_out,
            fours,
            sixes,
            dot_balls,
            thirties_plus,
            fifties,
            hundreds,
        ) in rows:
            times_out = innings - not_outs
            average = (runs / times_out) if times_out > 0 else None
            strike_rate = (runs / balls_faced * 100) if balls_faced > 0 else None
            dot_pct = (dot_balls / balls_faced * 100) if balls_faced > 0 else None
            stats = BattingStats(
                player_id=player_id,
                display_name=display_name,
                matches=matches,
                innings=innings,
                not_outs=not_outs,
                runs=runs,
                balls_faced=balls_faced,
                highest_score=highest_score,
                highest_score_is_not_out=bool(highest_score_not_out) if highest_score_not_out is not None else None,
                average=average,
                average_undefined_reason=None if times_out > 0 else "no_dismissals",
                strike_rate=strike_rate,
                strike_rate_undefined_reason=None if balls_faced > 0 else "no_balls_faced",
                fours=fours,
                sixes=sixes,
                dot_balls=dot_balls,
                dot_ball_percentage=dot_pct,
                thirties_plus=thirties_plus,
                fifties=fifties,
                hundreds=hundreds,
            )
            if _meets_batting_qualification(stats, qualification):
                results.append(stats)

        key_fn = {
            "runs": lambda s: s.runs,
            "average": lambda s: s.average if s.average is not None else -1,
            "strike_rate": lambda s: s.strike_rate if s.strike_rate is not None else -1,
            "fours": lambda s: s.fours,
            "sixes": lambda s: s.sixes,
            "hundreds": lambda s: s.hundreds,
            "fifties": lambda s: s.fifties,
            "highest_score": lambda s: s.highest_score if s.highest_score is not None else -1,
        }[metric]
        results.sort(key=key_fn, reverse=not ascending if ascending is not None else True)
        return results[:limit]

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)


def _meets_batting_qualification(stats: BattingStats, qualification: Qualification) -> bool:
    if qualification.min_innings is not None and stats.innings < qualification.min_innings:
        return False
    if qualification.min_balls_faced is not None and stats.balls_faced < qualification.min_balls_faced:
        return False
    return True
