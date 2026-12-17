"""Match lookup and dataset-wide records: highest individual scores, best bowling
figures, highest successful chases -- the primitives Phase 4 and the future Query
Engine compose ("Kohli's best innings", "matches where a player scored 100+",
"Bumrah's best spells" all reduce to a filtered/sorted view of these).

"Top run scorers" / "top wicket takers" are not separate functions here -- they are
exactly `ipl_intelligence.analytics.batting.batting_leaderboard("runs")` /
`ipl_intelligence.analytics.bowling.bowling_leaderboard("wickets")` (avoiding the API
explosion the task brief warns against).
"""

from __future__ import annotations

import duckdb

from ipl_intelligence.analytics.db import connect
from ipl_intelligence.analytics.filters import AnalyticsFilters, build_where
from ipl_intelligence.analytics.models import InningsTotalRecord, PlayerInningsBatting, PlayerInningsBowling
from ipl_intelligence.rules.overs import legal_balls_to_cricket_notation, legal_balls_to_numeric_overs


class MatchNotFoundError(ValueError):
    pass


_MATCH_SELECT = """
    SELECT m.match_id, m.season_raw, m.start_date, m.venue_id, v.display_name AS venue_display_name,
           m.teams, m.toss_winner, m.toss_decision, m.winner, m.win_by_runs, m.win_by_wickets,
           m.result_special, m.eliminator_winner, m.dls_applied, m.stage, m.player_of_match
    FROM matches m
    LEFT JOIN venues v ON v.venue_id = m.venue_id
"""
_MATCH_COLUMNS = (
    "match_id",
    "season_raw",
    "start_date",
    "venue_id",
    "venue_display_name",
    "teams",
    "toss_winner",
    "toss_decision",
    "winner",
    "win_by_runs",
    "win_by_wickets",
    "result_special",
    "eliminator_winner",
    "dls_applied",
    "stage",
    "player_of_match",
)


def get_match(match_id: str, connection: duckdb.DuckDBPyConnection | None = None) -> dict:
    """Raw match-level facts for one match (Phase 1's `Match` fields plus venue
    display name) -- a thin, direct lookup, not re-modeled beyond what `matches`
    already provides (task brief: "do not over-model every internal SQL row")."""

    def _query(con: duckdb.DuckDBPyConnection) -> dict:
        row = con.execute(_MATCH_SELECT + " WHERE m.match_id = ?", [match_id]).fetchone()
        if row is None:
            raise MatchNotFoundError(f"No match with match_id={match_id!r}")
        return dict(zip(_MATCH_COLUMNS, row, strict=True))

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)


def get_matches(match_ids: list[str], connection: duckdb.DuckDBPyConnection) -> dict[str, dict]:
    """Batched `get_match` -- one query, `match_id -> row` (same row shape). Unknown
    ids are simply absent; callers that need `MatchNotFoundError` semantics use
    `get_match`."""
    if not match_ids:
        return {}
    rows = connection.execute(_MATCH_SELECT + " WHERE m.match_id IN (SELECT unnest(?))", [list(match_ids)]).fetchall()
    return {r[0]: dict(zip(_MATCH_COLUMNS, r, strict=True)) for r in rows}


def get_match_innings(match_id: str, connection: duckdb.DuckDBPyConnection | None = None) -> list[dict]:
    """Every innings of a match (from `innings_state`), ordered by innings_number."""

    def _query(con: duckdb.DuckDBPyConnection) -> list[dict]:
        rows = con.execute(
            """
            SELECT innings_number, batting_team, is_super_over, rules_total_runs, rules_team_wickets,
                   legal_balls_bowled, overs_display, target_runs, target_overs
            FROM innings_state WHERE match_id = ? ORDER BY innings_number
            """,
            [match_id],
        ).fetchall()
        cols = [
            "innings_number",
            "batting_team",
            "is_super_over",
            "runs",
            "wickets",
            "legal_balls_bowled",
            "overs_display",
            "target_runs",
            "target_overs",
        ]
        return [dict(zip(cols, row, strict=True)) for row in rows]

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)


def get_match_batting_performances(
    match_id: str, connection: duckdb.DuckDBPyConnection | None = None
) -> list[PlayerInningsBatting]:
    """Every player's batting performance in one match."""

    sql = """
    WITH batting_rows AS (
        SELECT batter_id AS player_id, match_id, innings_number,
               any_value(batting_team_id) AS team_id, any_value(bowling_team_id) AS opponent_team_id,
               any_value(venue_id) AS venue_id, any_value(season_raw) AS season_raw,
               any_value(start_date) AS start_date,
               SUM(batter_runs) AS runs,
               SUM(CASE WHEN counts_as_batter_ball THEN 1 ELSE 0 END) AS balls_faced,
               SUM(CASE WHEN batter_runs = 4 AND NOT non_boundary THEN 1 ELSE 0 END) AS fours,
               SUM(CASE WHEN batter_runs = 6 AND NOT non_boundary THEN 1 ELSE 0 END) AS sixes
        FROM deliveries_resolved
        WHERE match_id = ? AND batter_id IS NOT NULL
        GROUP BY batter_id, match_id, innings_number
    ),
    dismissed AS (
        SELECT DISTINCT player_out_id AS player_id, match_id, innings_number, kind
        FROM dismissals_resolved WHERE match_id = ? AND is_team_wicket
    )
    SELECT br.player_id, pl.display_name, br.match_id, br.innings_number, br.season_raw, br.start_date,
           br.team_id, br.opponent_team_id, br.venue_id, br.runs, br.balls_faced, br.fours, br.sixes,
           d.kind AS dismissal_kind
    FROM batting_rows br
    JOIN players pl ON pl.player_id = br.player_id
    LEFT JOIN dismissed d ON d.player_id = br.player_id AND d.match_id = br.match_id AND d.innings_number = br.innings_number
    ORDER BY br.innings_number, br.runs DESC
    """

    def _query(con: duckdb.DuckDBPyConnection) -> list[PlayerInningsBatting]:
        rows = con.execute(sql, [match_id, match_id]).fetchall()
        results = []
        for (
            player_id,
            display_name,
            m_id,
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
            results.append(
                PlayerInningsBatting(
                    player_id=player_id,
                    display_name=display_name,
                    match_id=m_id,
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
                    strike_rate_undefined_reason=None if balls_faced > 0 else "no_balls_faced",
                    is_out=dismissal_kind is not None,
                    dismissal_kind=dismissal_kind,
                )
            )
        return results

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)


def get_match_bowling_performances(
    match_id: str, connection: duckdb.DuckDBPyConnection | None = None
) -> list[PlayerInningsBowling]:
    """Every player's bowling performance in one match."""

    sql = """
    WITH spells AS (
        SELECT bowler_id AS player_id, match_id, innings_number,
               any_value(bowling_team_id) AS team_id, any_value(batting_team_id) AS opponent_team_id,
               any_value(venue_id) AS venue_id, any_value(season_raw) AS season_raw,
               any_value(start_date) AS start_date,
               SUM(CASE WHEN is_legal_delivery THEN 1 ELSE 0 END) AS legal_balls,
               SUM(bowler_runs_conceded) AS runs_conceded
        FROM deliveries_resolved
        WHERE match_id = ? AND bowler_id IS NOT NULL
        GROUP BY bowler_id, match_id, innings_number
    ),
    wickets_agg AS (
        SELECT bowler_id AS player_id, match_id, innings_number, COUNT(*) AS wickets
        FROM dismissals_resolved WHERE match_id = ? AND is_bowler_wicket
        GROUP BY bowler_id, match_id, innings_number
    )
    SELECT s.player_id, pl.display_name, s.match_id, s.innings_number, s.season_raw, s.start_date,
           s.team_id, s.opponent_team_id, s.venue_id, s.legal_balls, s.runs_conceded, COALESCE(w.wickets, 0)
    FROM spells s
    JOIN players pl ON pl.player_id = s.player_id
    LEFT JOIN wickets_agg w ON w.player_id = s.player_id AND w.match_id = s.match_id AND w.innings_number = s.innings_number
    ORDER BY s.innings_number, wickets DESC, s.runs_conceded ASC
    """

    def _query(con: duckdb.DuckDBPyConnection) -> list[PlayerInningsBowling]:
        rows = con.execute(sql, [match_id, match_id]).fetchall()
        results = []
        for (
            player_id,
            display_name,
            m_id,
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
            results.append(
                PlayerInningsBowling(
                    player_id=player_id,
                    display_name=display_name,
                    match_id=m_id,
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
                    economy_undefined_reason=None if legal_balls > 0 else "no_legal_balls_bowled",
                    figures_display=f"{wickets}/{runs_conceded}",
                )
            )
        return results

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)


def highest_individual_scores(
    filters: AnalyticsFilters | None = None, limit: int = 10, connection: duckdb.DuckDBPyConnection | None = None
) -> list[PlayerInningsBatting]:
    """Dataset-wide highest individual innings, scoped by `filters` (e.g. a season,
    or `filters.player_id` for "show matches where this player scored 100+" style
    queries -- pass a high `limit` and filter client-side, or use
    `ipl_intelligence.analytics.batting.list_batting_innings` directly for that)."""
    base_filters = filters or AnalyticsFilters()
    where_sql, params = build_where(
        base_filters, player_col="batter_id", own_team_col="batting_team_id", opponent_team_col="bowling_team_id"
    )
    where_sql = f"{where_sql} AND batter_id IS NOT NULL" if where_sql else "WHERE batter_id IS NOT NULL"

    sql = f"""
    WITH batting_rows AS (
        SELECT batter_id AS player_id, match_id, innings_number,
               any_value(batting_team_id) AS team_id, any_value(bowling_team_id) AS opponent_team_id,
               any_value(venue_id) AS venue_id, any_value(season_raw) AS season_raw,
               any_value(start_date) AS start_date,
               SUM(batter_runs) AS runs,
               SUM(CASE WHEN counts_as_batter_ball THEN 1 ELSE 0 END) AS balls_faced,
               SUM(CASE WHEN batter_runs = 4 AND NOT non_boundary THEN 1 ELSE 0 END) AS fours,
               SUM(CASE WHEN batter_runs = 6 AND NOT non_boundary THEN 1 ELSE 0 END) AS sixes
        FROM deliveries_resolved
        {where_sql}
        GROUP BY batter_id, match_id, innings_number
    ),
    dismissed AS (
        SELECT DISTINCT player_out_id AS player_id, match_id, innings_number
        FROM dismissals_resolved WHERE is_team_wicket AND player_out_id IS NOT NULL
    )
    SELECT br.player_id, pl.display_name, br.match_id, br.innings_number, br.season_raw, br.start_date,
           br.team_id, br.opponent_team_id, br.venue_id, br.runs, br.balls_faced, br.fours, br.sixes,
           (ds.player_id IS NOT NULL) AS is_out
    FROM batting_rows br
    JOIN players pl ON pl.player_id = br.player_id
    LEFT JOIN dismissed ds ON ds.player_id = br.player_id AND ds.match_id = br.match_id AND ds.innings_number = br.innings_number
    ORDER BY br.runs DESC, br.balls_faced ASC
    LIMIT {int(limit)}
    """

    def _query(con: duckdb.DuckDBPyConnection) -> list[PlayerInningsBatting]:
        rows = con.execute(sql, params).fetchall()
        results = []
        for (
            player_id,
            display_name,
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
            is_out,
        ) in rows:
            strike_rate = (runs / balls_faced * 100) if balls_faced > 0 else None
            results.append(
                PlayerInningsBatting(
                    player_id=player_id,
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
                    strike_rate_undefined_reason=None if balls_faced > 0 else "no_balls_faced",
                    is_out=bool(is_out),
                    dismissal_kind=None,
                )
            )
        return results

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)


def best_bowling_figures(
    filters: AnalyticsFilters | None = None, limit: int = 10, connection: duckdb.DuckDBPyConnection | None = None
) -> list[PlayerInningsBowling]:
    """Dataset-wide best bowling figures (most wickets, then fewest runs conceded --
    docs/ANALYTICS_SPEC.md "Best bowling figures ranking"), scoped by `filters`."""
    base_filters = filters or AnalyticsFilters()
    where_sql, params = build_where(
        base_filters, player_col="bowler_id", own_team_col="bowling_team_id", opponent_team_col="batting_team_id"
    )
    where_sql = f"{where_sql} AND bowler_id IS NOT NULL" if where_sql else "WHERE bowler_id IS NOT NULL"

    sql = f"""
    WITH spells AS (
        SELECT bowler_id AS player_id, match_id, innings_number,
               any_value(bowling_team_id) AS team_id, any_value(batting_team_id) AS opponent_team_id,
               any_value(venue_id) AS venue_id, any_value(season_raw) AS season_raw,
               any_value(start_date) AS start_date,
               SUM(CASE WHEN is_legal_delivery THEN 1 ELSE 0 END) AS legal_balls,
               SUM(bowler_runs_conceded) AS runs_conceded
        FROM deliveries_resolved
        {where_sql}
        GROUP BY bowler_id, match_id, innings_number
    ),
    wickets_agg AS (
        SELECT bowler_id AS player_id, match_id, innings_number, COUNT(*) AS wickets
        FROM dismissals_resolved WHERE is_bowler_wicket AND bowler_id IS NOT NULL
        GROUP BY bowler_id, match_id, innings_number
    )
    SELECT s.player_id, pl.display_name, s.match_id, s.innings_number, s.season_raw, s.start_date,
           s.team_id, s.opponent_team_id, s.venue_id, s.legal_balls, s.runs_conceded, COALESCE(w.wickets, 0) AS wickets
    FROM spells s
    JOIN players pl ON pl.player_id = s.player_id
    LEFT JOIN wickets_agg w ON w.player_id = s.player_id AND w.match_id = s.match_id AND w.innings_number = s.innings_number
    ORDER BY wickets DESC, s.runs_conceded ASC
    LIMIT {int(limit)}
    """

    def _query(con: duckdb.DuckDBPyConnection) -> list[PlayerInningsBowling]:
        rows = con.execute(sql, params).fetchall()
        results = []
        for (
            player_id,
            display_name,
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
            results.append(
                PlayerInningsBowling(
                    player_id=player_id,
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
                    economy_undefined_reason=None if legal_balls > 0 else "no_legal_balls_bowled",
                    figures_display=f"{wickets}/{runs_conceded}",
                )
            )
        return results

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)


def highest_successful_chases(
    filters: AnalyticsFilters | None = None,
    limit: int = 10,
    min_runs: int | None = None,
    connection: duckdb.DuckDBPyConnection | None = None,
) -> list[InningsTotalRecord]:
    """Highest totals successfully chased down (2nd/chasing innings where the batting
    team reached its target), scoped by `filters`. Excludes Super Overs by default.
    `min_runs`, if set, is an additional threshold (used by
    `ipl_intelligence.analytics.search.search_successful_chases`) -- with `limit` set
    high enough, this proves whether any qualifying chase exists at all, not just the
    top few."""
    base_filters = filters or AnalyticsFilters()
    clauses = ["ist.target_runs IS NOT NULL", "ist.rules_total_runs >= ist.target_runs"]
    params: list = []
    if min_runs is not None:
        clauses.append("ist.rules_total_runs >= ?")
        params.append(min_runs)
    if not base_filters.include_super_overs:
        clauses.append("NOT ist.is_super_over")
    if base_filters.team_id is not None:
        clauses.append("t_bat.team_id = ?")
        params.append(base_filters.team_id)
    if base_filters.opponent_team_id is not None:
        clauses.append("t_bowl.team_id = ?")
        params.append(base_filters.opponent_team_id)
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

    sql = f"""
    SELECT ist.match_id, ist.innings_number, ist.rules_total_runs, ist.rules_team_wickets,
           ist.overs_display, t_bat.team_id, ist.batting_team, t_bowl.team_id,
           m.season_raw, m.start_date, m.venue_id
    FROM innings_state ist
    JOIN matches m ON m.match_id = ist.match_id
    LEFT JOIN teams t_bat ON t_bat.raw_name = ist.batting_team
    LEFT JOIN teams t_bowl ON t_bowl.raw_name = list_filter(m.teams, x -> x <> ist.batting_team)[1]
    WHERE {" AND ".join(clauses)}
    ORDER BY ist.rules_total_runs DESC
    LIMIT {int(limit)}
    """

    def _query(con: duckdb.DuckDBPyConnection) -> list[InningsTotalRecord]:
        cols = [
            "match_id",
            "innings_number",
            "runs",
            "wickets",
            "overs_display",
            "batting_team_id",
            "batting_team",
            "bowling_team_id",
            "season_raw",
            "start_date",
            "venue_id",
        ]
        return [
            InningsTotalRecord(**dict(zip(cols, row, strict=True))) for row in con.execute(sql, params).fetchall()
        ]

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)
