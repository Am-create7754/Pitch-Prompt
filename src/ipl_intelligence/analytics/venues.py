"""Venue-level analytics: match counts, first-innings scoring average, and innings-
total records at a venue.

Reuses Phase 1's venue normalization policy as-is (`docs/DECISIONS.md` "Venue identity
policy") -- no new alias mappings are introduced here.
"""

from __future__ import annotations

import duckdb

from ipl_intelligence.analytics.db import connect
from ipl_intelligence.analytics.filters import AnalyticsFilters
from ipl_intelligence.analytics.models import VenueRecord

# For dataset-wide or venue-scoped highest/lowest innings totals, reuse
# ipl_intelligence.analytics.teams.highest_team_innings_totals /
# lowest_completed_team_innings_totals directly with `AnalyticsFilters(venue_id=...)`
# -- both already accept a venue filter, so this module doesn't duplicate that query.


class VenueNotFoundError(ValueError):
    pass


def get_venue_record(
    venue_id: str, filters: AnalyticsFilters | None = None, connection: duckdb.DuckDBPyConnection | None = None
) -> VenueRecord:
    filters = filters or AnalyticsFilters()
    if filters.venue_id is not None and filters.venue_id != venue_id:
        raise ValueError("filters.venue_id, if set, must match venue_id")

    clauses = ["m.venue_id = ?"]
    params: list = [venue_id]
    if filters.season is not None:
        clauses.append("m.season_raw = ?")
        params.append(filters.season)
    if filters.date_from is not None:
        clauses.append("m.start_date >= ?")
        params.append(filters.date_from)
    if filters.date_to is not None:
        clauses.append("m.start_date <= ?")
        params.append(filters.date_to)
    where_sql = " AND ".join(clauses)

    matches_sql = f"SELECT COUNT(*) FROM matches m WHERE {where_sql}"

    first_innings_sql = f"""
    SELECT AVG(ist.rules_total_runs), COUNT(*)
    FROM innings_state ist
    JOIN matches m ON m.match_id = ist.match_id
    WHERE {where_sql} AND ist.innings_number = 1 AND NOT ist.is_super_over
    """

    extremes_sql = f"""
    SELECT ist.rules_total_runs, ist.match_id
    FROM innings_state ist
    JOIN matches m ON m.match_id = ist.match_id
    WHERE {where_sql} AND NOT ist.is_super_over
    """

    def _query(con: duckdb.DuckDBPyConnection) -> VenueRecord:
        venue_row = con.execute("SELECT venue_id, display_name FROM venues WHERE venue_id = ?", [venue_id]).fetchone()
        if venue_row is None:
            raise VenueNotFoundError(f"No venue with venue_id={venue_id!r}")
        _, display_name = venue_row

        matches = con.execute(matches_sql, params).fetchone()[0]
        avg_first_innings, first_innings_count = con.execute(first_innings_sql, params).fetchone()

        all_innings = con.execute(extremes_sql, params).fetchall()
        completed_where = (
            f"{where_sql} AND NOT ist.is_super_over AND "
            "(ist.rules_team_wickets = 10 OR ist.legal_balls_bowled >= m.overs_scheduled * m.balls_per_over "
            "OR (ist.target_runs IS NOT NULL AND ist.rules_total_runs >= ist.target_runs))"
        )
        completed_sql = f"""
        SELECT ist.rules_total_runs, ist.match_id
        FROM innings_state ist
        JOIN matches m ON m.match_id = ist.match_id
        WHERE {completed_where}
        """
        completed_innings_rows = con.execute(completed_sql, params).fetchall()

        highest = max(all_innings, key=lambda r: r[0]) if all_innings else None
        lowest = min(completed_innings_rows, key=lambda r: r[0]) if completed_innings_rows else None

        return VenueRecord(
            venue_id=venue_id,
            display_name=display_name,
            matches=matches,
            completed_innings=len(completed_innings_rows),
            average_first_innings_score=avg_first_innings,
            highest_innings_total=highest[0] if highest else None,
            highest_innings_total_match_id=highest[1] if highest else None,
            lowest_completed_innings_total=lowest[0] if lowest else None,
            lowest_completed_innings_total_match_id=lowest[1] if lowest else None,
        )

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)
