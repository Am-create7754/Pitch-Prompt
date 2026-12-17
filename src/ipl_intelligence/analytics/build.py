"""Builds the Phase 3 analytics-ready fact tables: `deliveries_resolved` and
`dismissals_resolved`.

Every Phase 3 query needs `batter`/`bowler`/`player_out` name strings resolved to a
stable `player_id` (CLAUDE.md rule 13: never join by raw name alone) and needs the
batting/bowling team, venue, and season readily available without re-joining Phase 1's
`matches`/`innings_state`/`teams`/`player_registry` tables on every call. Rather than
repeat that join in every analytics function (or every query touching the ~295k-row
deliveries table), this module materializes it once, following the exact
Parquet-then-DuckDB pattern Phase 1/2 established (`docs/DECISIONS.md`): compute via
DuckDB SQL, write Parquet, reload the table from that Parquet file.

This never touches Phase 1's or Phase 2's tables/Parquet files — only adds two new
ones. Player identity is resolved via `player_registry` (Phase 1); no rule from
`ipl_intelligence.rules` is recomputed here (CLAUDE.md rule 14) — `is_legal_delivery`,
`bowler_runs_conceded`, `is_bowler_wicket`, etc. are carried through unchanged from
`deliveries_enriched`/`dismissals_enriched`.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

RESOLVED_TABLE_NAMES = ("deliveries_resolved", "dismissals_resolved")

_DELIVERIES_RESOLVED_SQL = """
SELECT
    d.*,
    pr_bat.player_id  AS batter_id,
    pr_bowl.player_id AS bowler_id,
    pr_ns.player_id   AS non_striker_id,
    ist.batting_team  AS batting_team,
    list_filter(m.teams, x -> x <> ist.batting_team)[1] AS bowling_team,
    t_bat.team_id     AS batting_team_id,
    t_bowl.team_id    AS bowling_team_id,
    m.venue_id        AS venue_id,
    m.season_raw      AS season_raw,
    m.season_start_year AS season_start_year,
    m.start_date      AS start_date
FROM deliveries_enriched d
JOIN matches m ON m.match_id = d.match_id
JOIN innings_state ist ON ist.match_id = d.match_id AND ist.innings_number = d.innings_number
LEFT JOIN player_registry pr_bat  ON pr_bat.match_id = d.match_id  AND pr_bat.raw_name = d.batter
LEFT JOIN player_registry pr_bowl ON pr_bowl.match_id = d.match_id AND pr_bowl.raw_name = d.bowler
LEFT JOIN player_registry pr_ns   ON pr_ns.match_id = d.match_id   AND pr_ns.raw_name = d.non_striker
LEFT JOIN teams t_bat  ON t_bat.raw_name = ist.batting_team
LEFT JOIN teams t_bowl ON t_bowl.raw_name = list_filter(m.teams, x -> x <> ist.batting_team)[1]
"""

_DISMISSALS_RESOLVED_SQL = """
SELECT
    dis.match_id, dis.innings_number, dis.delivery_id, dis.dismissal_index,
    dis.kind, dis.player_out, dis.fielders,
    dis.is_bowler_wicket, dis.is_team_wicket, dis.is_recognized_kind,
    pr_out.player_id AS player_out_id,
    dr.bowler, dr.bowler_id,
    dr.batting_team, dr.bowling_team, dr.batting_team_id, dr.bowling_team_id,
    dr.venue_id, dr.season_raw, dr.season_start_year, dr.start_date,
    dr.is_super_over, dr.over_number
FROM dismissals_enriched dis
JOIN deliveries_resolved dr ON dr.delivery_id = dis.delivery_id
LEFT JOIN player_registry pr_out ON pr_out.match_id = dis.match_id AND pr_out.raw_name = dis.player_out
"""

_REQUIRED_UPSTREAM_TABLES = (
    "matches",
    "teams",
    "player_registry",
    "deliveries_enriched",
    "dismissals_enriched",
    "innings_state",
)


class AnalyticsBuildError(RuntimeError):
    """Raised when the analytics fact tables can't be built -- required Phase 1/2
    tables are missing from the database. Never writes partial output."""


def build_resolved_tables(processed_dir: Path, db_filename: str = "ipl.duckdb") -> dict[str, Path]:
    db_path = processed_dir / db_filename
    if not db_path.exists():
        raise AnalyticsBuildError(
            f"{db_path} not found. Run `python -m ipl_intelligence.ingestion` and "
            "`python -m ipl_intelligence.rules` first."
        )

    connection = duckdb.connect(str(db_path))
    try:
        existing = {row[0] for row in connection.execute("SHOW TABLES").fetchall()}
        missing = [t for t in _REQUIRED_UPSTREAM_TABLES if t not in existing]
        if missing:
            raise AnalyticsBuildError(
                f"{db_path} is missing required table(s) {missing}. Run "
                "`python -m ipl_intelligence.ingestion` and `python -m ipl_intelligence.rules` first."
            )

        parquet_paths = {
            "deliveries_resolved": processed_dir / "deliveries_resolved.parquet",
            "dismissals_resolved": processed_dir / "dismissals_resolved.parquet",
        }

        connection.execute(
            f"COPY ({_DELIVERIES_RESOLVED_SQL}) TO '{parquet_paths['deliveries_resolved']}' (FORMAT PARQUET)"
        )
        connection.execute(
            "CREATE OR REPLACE TABLE deliveries_resolved AS SELECT * FROM read_parquet(?)",
            [str(parquet_paths["deliveries_resolved"])],
        )

        connection.execute(
            f"COPY ({_DISMISSALS_RESOLVED_SQL}) TO '{parquet_paths['dismissals_resolved']}' (FORMAT PARQUET)"
        )
        connection.execute(
            "CREATE OR REPLACE TABLE dismissals_resolved AS SELECT * FROM read_parquet(?)",
            [str(parquet_paths["dismissals_resolved"])],
        )

        return parquet_paths
    finally:
        connection.close()


def audit_resolved_tables(processed_dir: Path) -> dict[str, int]:
    """Sanity counts for the analytics build: total rows and any unresolved player
    identities (should be zero -- every batter/bowler/non_striker/player_out name is
    confirmed present in `player_registry` for its own match, per Phase 1 inspection)."""
    db_path = processed_dir / "ipl.duckdb"
    connection = duckdb.connect(str(db_path), read_only=True)
    try:
        return {
            "deliveries_resolved_rows": connection.execute("SELECT COUNT(*) FROM deliveries_resolved").fetchone()[0],
            "dismissals_resolved_rows": connection.execute("SELECT COUNT(*) FROM dismissals_resolved").fetchone()[0],
            "unresolved_batter_id": connection.execute(
                "SELECT COUNT(*) FROM deliveries_resolved WHERE batter_id IS NULL"
            ).fetchone()[0],
            "unresolved_bowler_id": connection.execute(
                "SELECT COUNT(*) FROM deliveries_resolved WHERE bowler_id IS NULL"
            ).fetchone()[0],
            "unresolved_batting_team_id": connection.execute(
                "SELECT COUNT(*) FROM deliveries_resolved WHERE batting_team_id IS NULL"
            ).fetchone()[0],
            "unresolved_bowling_team_id": connection.execute(
                "SELECT COUNT(*) FROM deliveries_resolved WHERE bowling_team_id IS NULL"
            ).fetchone()[0],
            "unresolved_player_out_id": connection.execute(
                "SELECT COUNT(*) FROM dismissals_resolved WHERE player_out_id IS NULL"
            ).fetchone()[0],
        }
    finally:
        connection.close()
