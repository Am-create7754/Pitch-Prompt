"""Shared DuckDB connection helper for analytics queries.

Analytics functions query `data/processed/ipl.duckdb` directly with DuckDB SQL
(never loading the full deliveries table into pandas — see CLAUDE.md "Prefer DuckDB
SQL for aggregation-heavy analytics"). This module centralizes the connection so
every analytics function doesn't hand-roll its own path/connect/close logic.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import duckdb

DEFAULT_PROCESSED_DIR = Path("data/processed")


class AnalyticsDataNotReadyError(RuntimeError):
    """Raised when a required table (Phase 1/2/3) is missing from the database."""


class PlayerNotFoundError(ValueError):
    """Raised when a `player_id` doesn't exist in the canonical `players` table --
    distinct from "player exists but has no data matching these filters"."""


def resolve_display_name(connection: duckdb.DuckDBPyConnection, player_id: str) -> str:
    row = connection.execute("SELECT display_name FROM players WHERE player_id = ?", [player_id]).fetchone()
    if row is None:
        raise PlayerNotFoundError(f"No player with player_id={player_id!r}")
    return row[0]


@contextmanager
def connect(processed_dir: Path = DEFAULT_PROCESSED_DIR) -> Iterator[duckdb.DuckDBPyConnection]:
    db_path = processed_dir / "ipl.duckdb"
    if not db_path.exists():
        raise AnalyticsDataNotReadyError(
            f"{db_path} not found. Run `python -m ipl_intelligence.ingestion`, "
            "`python -m ipl_intelligence.rules`, then `python -m ipl_intelligence.analytics` first."
        )
    connection = duckdb.connect(str(db_path), read_only=True)
    try:
        _require_tables(connection, db_path, ("deliveries_resolved", "dismissals_resolved"))
        yield connection
    finally:
        connection.close()


def _require_tables(connection: duckdb.DuckDBPyConnection, db_path: Path, names: tuple[str, ...]) -> None:
    existing = {row[0] for row in connection.execute("SHOW TABLES").fetchall()}
    missing = [n for n in names if n not in existing]
    if missing:
        raise AnalyticsDataNotReadyError(
            f"{db_path} is missing table(s) {missing}. Run "
            "`python -m ipl_intelligence.analytics` to build the Phase 3 fact tables."
        )
