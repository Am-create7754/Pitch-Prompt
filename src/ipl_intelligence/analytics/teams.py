"""Team-level analytics: match results (wins/losses/ties/no-results), win percentage,
and innings-total records, scoped by season/venue/opponent/date.

Operates on `matches` (Phase 1) and `innings_state` (Phase 2) directly -- team
identity is Phase 1's `teams` table (docs/DECISIONS.md "Team identity policy":
historically renamed franchises are NOT merged here, matching that established
policy).
"""

from __future__ import annotations

import duckdb

from ipl_intelligence.analytics.db import connect
from ipl_intelligence.analytics.filters import AnalyticsFilters
from ipl_intelligence.analytics.models import InningsTotalRecord, TeamRecord


class TeamNotFoundError(ValueError):
    pass


def _resolve_team(con: duckdb.DuckDBPyConnection, team_id: str) -> tuple[str, str]:
    row = con.execute("SELECT team_id, raw_name FROM teams WHERE team_id = ?", [team_id]).fetchone()
    if row is None:
        raise TeamNotFoundError(f"No team with team_id={team_id!r}")
    return row


WIN_PERCENTAGE_DENOMINATOR_NOTE = (
    "wins / (matches - no_results) * 100, where `wins` already includes matches tied "
    "in regulation but resolved by a Super Over (see docs/ANALYTICS_SPEC.md 'Phase 3: "
    "team match-result policy'). No-result matches are excluded since nothing was "
    "decided. A tie left unresolved (no recorded Super-Over winner) counts in the "
    "denominator as a non-win -- 0 such cases exist in the real dataset as of this "
    "policy's introduction, but the case is handled rather than assumed impossible."
)


def _match_result_rows(
    con: duckdb.DuckDBPyConnection, team_id: str, filters: AnalyticsFilters
) -> tuple[str, list[tuple[str | None, str | None, str | None]]]:
    """Returns (raw_name, rows) where each row is (winner, result_special,
    eliminator_winner) for every match `team_id` played matching `filters`."""
    clauses = ["list_contains(m.teams, t.raw_name)"]
    params: list = [team_id]
    if filters.opponent_team_id is not None:
        clauses.append(
            "EXISTS (SELECT 1 FROM teams ot WHERE ot.team_id = ? AND list_contains(m.teams, ot.raw_name) "
            "AND ot.raw_name <> t.raw_name)"
        )
        params.append(filters.opponent_team_id)
    if filters.venue_id is not None:
        clauses.append("m.venue_id = ?")
        params.append(filters.venue_id)
    if filters.match_id is not None:
        clauses.append("m.match_id = ?")
        params.append(filters.match_id)
    if filters.season is not None:
        clauses.append("m.season_raw = ?")
        params.append(filters.season)
    if filters.date_from is not None:
        clauses.append("m.start_date >= ?")
        params.append(filters.date_from)
    if filters.date_to is not None:
        clauses.append("m.start_date <= ?")
        params.append(filters.date_to)

    sql = f"""
    SELECT m.winner, m.result_special, m.eliminator_winner
    FROM matches m
    JOIN teams t ON t.team_id = ?
    WHERE {" AND ".join(clauses)}
    """
    _, raw_name = _resolve_team(con, team_id)
    rows = con.execute(sql, params).fetchall()
    return raw_name, rows


def get_team_record(
    team_id: str, filters: AnalyticsFilters | None = None, connection: duckdb.DuckDBPyConnection | None = None
) -> TeamRecord:
    """Aggregate match results for one team.

    **Team match-result policy** (see docs/ANALYTICS_SPEC.md "Phase 3: team
    match-result policy" and docs/DECISIONS.md for the full rationale): a match tied
    in regulation (`Match.result_special == "tie"`) but decided by a Super Over
    (`Match.eliminator_winner` set) counts as a **win/loss**, not a tie, for
    `wins`/`losses`/`win_percentage` -- confirmed against the real dataset that all 16
    real tie matches have a recorded `eliminator_winner`. `ties` counts only
    *unresolved* ties (a tie with no recorded Super-Over winner) -- 0 in the real
    dataset today, but handled rather than assumed impossible for future data.
    `regulation_ties` separately preserves the raw source count of every regulation
    tie regardless of resolution, and `wins_via_super_over`/`losses_via_super_over`
    show how many of `wins`/`losses` came from a Super-Over-decided tie specifically,
    so the regulation-only view remains fully recoverable from this result.
    """
    filters = filters or AnalyticsFilters()
    if filters.team_id is not None and filters.team_id != team_id:
        raise ValueError("filters.team_id, if set, must match team_id")

    def _query(con: duckdb.DuckDBPyConnection) -> TeamRecord:
        raw_name, rows = _match_result_rows(con, team_id, filters)

        matches = len(rows)
        wins = 0
        wins_via_super_over = 0
        no_results = 0
        regulation_ties = 0
        unresolved_ties = 0

        for winner, result_special, eliminator_winner in rows:
            if result_special == "no result":
                no_results += 1
                continue
            if result_special == "tie":
                regulation_ties += 1
                if eliminator_winner is None:
                    unresolved_ties += 1
                    continue
                standings_winner = eliminator_winner
                via_super_over = True
            else:
                standings_winner = winner
                via_super_over = False
            if standings_winner == raw_name:
                wins += 1
                if via_super_over:
                    wins_via_super_over += 1

        ties = unresolved_ties
        losses = matches - wins - ties - no_results
        losses_via_super_over = (regulation_ties - unresolved_ties) - wins_via_super_over

        decisive = matches - no_results
        win_pct = (wins / decisive * 100) if decisive > 0 else None
        win_pct_reason = None if decisive > 0 else "no_decisive_matches"

        return TeamRecord(
            team_id=team_id,
            display_name=raw_name,
            matches=matches,
            wins=wins,
            losses=losses,
            ties=ties,
            no_results=no_results,
            regulation_ties=regulation_ties,
            wins_via_super_over=wins_via_super_over,
            losses_via_super_over=losses_via_super_over,
            win_percentage=win_pct,
            win_percentage_undefined_reason=win_pct_reason,
            win_percentage_denominator_note=WIN_PERCENTAGE_DENOMINATOR_NOTE,
        )

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)


def highest_team_innings_totals(
    filters: AnalyticsFilters | None = None, limit: int = 10, connection: duckdb.DuckDBPyConnection | None = None
) -> list[InningsTotalRecord]:
    """Highest innings totals (excludes Super Overs by default -- a Super Over score
    is not comparable to a full innings; pass `filters.include_super_overs=True` to
    include them explicitly)."""
    return _team_totals_query(filters, limit, ascending=False, completed_only=False, connection=connection)


def lowest_completed_team_innings_totals(
    filters: AnalyticsFilters | None = None, limit: int = 10, connection: duckdb.DuckDBPyConnection | None = None
) -> list[InningsTotalRecord]:
    """Lowest innings totals among *completed* innings only -- see
    docs/ANALYTICS_SPEC.md "Phase 3: completed innings definition" for exactly what
    counts as completed (all out, full quota bowled, or a successful chase)."""
    return _team_totals_query(filters, limit, ascending=True, completed_only=True, connection=connection)


def _team_totals_query(
    filters: AnalyticsFilters | None,
    limit: int,
    *,
    ascending: bool,
    completed_only: bool,
    connection: duckdb.DuckDBPyConnection | None,
) -> list[InningsTotalRecord]:
    filters = filters or AnalyticsFilters()
    clauses = []
    params: list = []
    if not filters.include_super_overs:
        clauses.append("NOT ist.is_super_over")
    if filters.team_id is not None:
        clauses.append("t_bat.team_id = ?")
        params.append(filters.team_id)
    if filters.opponent_team_id is not None:
        clauses.append("t_bowl.team_id = ?")
        params.append(filters.opponent_team_id)
    if filters.venue_id is not None:
        clauses.append("m.venue_id = ?")
        params.append(filters.venue_id)
    if filters.season is not None:
        clauses.append("m.season_raw = ?")
        params.append(filters.season)
    if filters.date_from is not None:
        clauses.append("m.start_date >= ?")
        params.append(filters.date_from)
    if filters.date_to is not None:
        clauses.append("m.start_date <= ?")
        params.append(filters.date_to)
    if completed_only:
        clauses.append(
            "(ist.rules_team_wickets = 10 "
            "OR ist.legal_balls_bowled >= m.overs_scheduled * m.balls_per_over "
            "OR (ist.target_runs IS NOT NULL AND ist.rules_total_runs >= ist.target_runs))"
        )
    where_sql = (" WHERE " + " AND ".join(clauses)) if clauses else ""

    sql = f"""
    SELECT ist.match_id, ist.innings_number, ist.rules_total_runs, ist.rules_team_wickets,
           ist.overs_display, t_bat.team_id AS batting_team_id, ist.batting_team,
           t_bowl.team_id AS bowling_team_id, m.season_raw, m.start_date, m.venue_id
    FROM innings_state ist
    JOIN matches m ON m.match_id = ist.match_id
    LEFT JOIN teams t_bat ON t_bat.raw_name = ist.batting_team
    LEFT JOIN teams t_bowl ON t_bowl.raw_name = list_filter(m.teams, x -> x <> ist.batting_team)[1]
    {where_sql}
    ORDER BY ist.rules_total_runs {"ASC" if ascending else "DESC"}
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
