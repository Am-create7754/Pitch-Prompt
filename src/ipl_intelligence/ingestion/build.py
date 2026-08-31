"""Write the canonical dataset to Parquet, build the DuckDB database over it, and
produce a dataset profile summary.

Parquet is the source of truth for processed data (see docs/ARCHITECTURE.md /
DECISIONS.md "Parquet vs DuckDB source of truth"); the DuckDB database is a derived,
regenerable convenience artifact built by loading those same Parquet files as tables.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import duckdb
import pandas as pd
from pydantic import BaseModel

from ipl_intelligence.ingestion.validate import ValidationReport
from ipl_intelligence.models import Delivery, Dismissal, Innings, Match, Player, Team, Venue

DUCKDB_FILENAME = "ipl.duckdb"


def write_parquet(datasets: dict[str, list[BaseModel]], out_dir: Path) -> dict[str, Path]:
    """Write each named list of Pydantic records to `<out_dir>/<name>.parquet`.

    Never mutates `data/raw/` — this only ever writes under `out_dir` (expected to be
    `data/processed/`).
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    for name, records in datasets.items():
        df = pd.DataFrame([r.model_dump(mode="json") for r in records])
        path = out_dir / f"{name}.parquet"
        df.to_parquet(path, index=False)
        paths[name] = path
    return paths


def build_duckdb(parquet_paths: dict[str, Path], db_path: Path) -> None:
    """(Re)build a DuckDB database with one table per Parquet file, loaded directly
    from Parquet so the database always reflects the same normalized datasets rather
    than a separate duplicate transformation."""
    if db_path.exists():
        db_path.unlink()
    db_path.parent.mkdir(parents=True, exist_ok=True)

    connection = duckdb.connect(str(db_path))
    try:
        for table_name, parquet_path in parquet_paths.items():
            connection.execute(
                f"CREATE TABLE {table_name} AS SELECT * FROM read_parquet(?)",  # noqa: S608 - table_name is from our fixed internal dataset dict, not external input
                [str(parquet_path)],
            )
    finally:
        connection.close()


@dataclass
class DatasetProfile:
    source_file_count: int
    matches: int
    seasons: list[str]
    innings: int
    deliveries: int
    dismissals: int
    players: int
    teams: int
    venues: int
    date_range: tuple[str, str] | None
    super_over_matches: int
    dls_affected_matches: int
    no_result_or_tie_matches: int
    fatal_issue_count: int
    warning_count: int


def profile_dataset(
    matches: list[Match],
    innings: list[Innings],
    deliveries: list[Delivery],
    dismissals: list[Dismissal],
    players: list[Player],
    teams: list[Team],
    venues: list[Venue],
    validation_report: ValidationReport,
    source_file_count: int,
) -> DatasetProfile:
    seasons = sorted({m.season_raw for m in matches})
    dates = sorted(m.start_date for m in matches)
    date_range = (dates[0].isoformat(), dates[-1].isoformat()) if dates else None

    super_over_matches = len({i.match_id for i in innings if i.is_super_over})
    dls_affected = sum(1 for m in matches if m.dls_applied)
    no_result_or_tie = sum(1 for m in matches if m.result_special is not None)

    return DatasetProfile(
        source_file_count=source_file_count,
        matches=len(matches),
        seasons=seasons,
        innings=len(innings),
        deliveries=len(deliveries),
        dismissals=len(dismissals),
        players=len(players),
        teams=len(teams),
        venues=len(venues),
        date_range=date_range,
        super_over_matches=super_over_matches,
        dls_affected_matches=dls_affected,
        no_result_or_tie_matches=no_result_or_tie,
        fatal_issue_count=len(validation_report.fatal_issues),
        warning_count=len(validation_report.warnings),
    )


def format_summary(profile: DatasetProfile) -> str:
    lines = [
        "IPL Intelligence Engine — ingestion summary",
        "=" * 44,
        f"Source files parsed:      {profile.source_file_count}",
        f"Matches:                  {profile.matches}",
        f"Seasons ({len(profile.seasons)}):            {', '.join(profile.seasons)}",
        f"Innings:                  {profile.innings}",
        f"Deliveries:                {profile.deliveries}",
        f"Dismissals:                {profile.dismissals}",
        f"Players:                   {profile.players}",
        f"Teams:                     {profile.teams}",
        f"Venues:                    {profile.venues}",
        f"Date range:                {profile.date_range[0]} to {profile.date_range[1]}"
        if profile.date_range
        else "Date range:                (no matches)",
        f"Super Over matches:        {profile.super_over_matches}",
        f"DLS-affected matches:      {profile.dls_affected_matches}",
        f"Tie / no-result matches:   {profile.no_result_or_tie_matches}",
        f"Validation fatal issues:   {profile.fatal_issue_count}",
        f"Validation warnings:       {profile.warning_count}",
    ]
    return "\n".join(lines)
