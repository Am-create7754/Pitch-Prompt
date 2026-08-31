"""Entity autocomplete (this phase's requirement 15) -- a NEW, small capability, not
a reimplementation of `query_engine.resolution`: resolution answers "which single
entity did this complete reference mean" (RESOLVED/AMBIGUOUS/NOT_FOUND); this answers
"what could the user be typing," a ranked multi-candidate prefix/substring search over
the same canonical identity tables. The backend (this file) remains the only source
of the player/team/venue list -- the frontend never maintains its own hardcoded copy.
"""

from __future__ import annotations

import duckdb

from ipl_intelligence.api.models import EntityHit

_MAX_RESULTS = 15


def _rank_and_limit(rows: list[tuple[str, str]], query_lower: str, limit: int) -> list[EntityHit]:
    """Prefix matches rank before substring matches; ties broken alphabetically --
    deterministic, no fuzzy/ML ranking."""

    def _rank(name: str) -> tuple[int, str]:
        lowered = name.lower()
        return (0 if lowered.startswith(query_lower) else 1, lowered)

    ordered = sorted(rows, key=lambda r: _rank(r[1]))
    return [EntityHit(id=r[0], display_name=r[1]) for r in ordered[:limit]]


def search_players(query: str, connection: duckdb.DuckDBPyConnection, limit: int = _MAX_RESULTS) -> list[EntityHit]:
    if not query.strip():
        return []
    rows = connection.execute(
        "SELECT player_id, display_name FROM players "
        "WHERE lower(display_name) LIKE '%' || lower(?) || '%' "
        "OR list_contains(list_transform(known_aliases, x -> lower(x)), lower(?))",
        [query, query],
    ).fetchall()
    return _rank_and_limit(rows, query.lower(), limit)


def search_teams(query: str, connection: duckdb.DuckDBPyConnection, limit: int = _MAX_RESULTS) -> list[EntityHit]:
    if not query.strip():
        return []
    rows = connection.execute(
        "SELECT team_id, raw_name FROM teams WHERE lower(raw_name) LIKE '%' || lower(?) || '%'", [query]
    ).fetchall()
    return _rank_and_limit(rows, query.lower(), limit)


def search_venues(query: str, connection: duckdb.DuckDBPyConnection, limit: int = _MAX_RESULTS) -> list[EntityHit]:
    if not query.strip():
        return []
    rows = connection.execute(
        "SELECT venue_id, display_name FROM venues WHERE lower(display_name) LIKE '%' || lower(?) || '%'", [query]
    ).fetchall()
    return _rank_and_limit(rows, query.lower(), limit)


def search_matches(query: str, connection: duckdb.DuckDBPyConnection, limit: int = _MAX_RESULTS) -> list[EntityHit]:
    """Matches search by team names, season, or a literal match_id -- there's no
    single "match name" field, so the label is composed here for display only (never
    used as an identity/matching key elsewhere)."""
    if not query.strip():
        return []
    rows = connection.execute(
        """
        SELECT match_id, list_aggregate(teams, 'string_agg', ' vs ') || ' (' || season_raw || ')' AS label
        FROM matches
        WHERE match_id = ?
           OR lower(list_aggregate(teams, 'string_agg', ' ')) LIKE '%' || lower(?) || '%'
           OR season_raw = ?
        ORDER BY start_date DESC
        """,
        [query, query, query],
    ).fetchall()
    return [EntityHit(id=r[0], display_name=r[1]) for r in rows[:limit]]
