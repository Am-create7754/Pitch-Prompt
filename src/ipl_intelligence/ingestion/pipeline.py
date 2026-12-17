"""Orchestrates the Phase 1 ingestion pipeline end to end:

discover raw files -> parse -> normalize -> validate -> write Parquet -> build DuckDB
-> profile.

This is the one documented, repeatable entry point for rebuilding the processed
dataset from raw data (see README.md and `python -m ipl_intelligence.ingestion`).
It fails loudly and refuses to write any output on parse or validation failure —
there is no silent partial success.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ipl_intelligence.ingestion.build import (
    DUCKDB_FILENAME,
    DatasetProfile,
    build_duckdb,
    profile_dataset,
    write_parquet,
)
from ipl_intelligence.ingestion.parse import (
    MatchParseError,
    ParsedMatch,
    build_players,
    build_teams,
    build_venues,
    parse_match_file,
)
from ipl_intelligence.ingestion.source import discover_raw_match_files
from ipl_intelligence.ingestion.validate import ValidationReport, validate_dataset


class PipelineError(RuntimeError):
    """Raised when the pipeline cannot produce a trustworthy dataset: no raw files
    found, one or more raw files fail to parse, or fatal validation issues are found.
    The pipeline never writes partial or unvalidated output when this is raised."""


@dataclass
class PipelineResult:
    profile: DatasetProfile
    validation_report: ValidationReport
    parquet_paths: dict[str, Path]
    duckdb_path: Path


def run_pipeline(raw_dir: Path, processed_dir: Path, db_filename: str = DUCKDB_FILENAME) -> PipelineResult:
    raw_files = discover_raw_match_files(raw_dir)
    if not raw_files:
        raise PipelineError(
            f"No raw Cricsheet match files found under {raw_dir}. Run with --download "
            "to fetch the official Cricsheet IPL dataset, or point --raw-dir at an "
            "existing directory of extracted Cricsheet IPL match JSON files."
        )

    parsed_matches: list[ParsedMatch] = []
    parse_errors: list[str] = []
    for path in raw_files:
        try:
            parsed_matches.append(parse_match_file(path))
        except MatchParseError as exc:
            parse_errors.append(str(exc))

    if parse_errors:
        joined = "\n  - ".join(parse_errors)
        raise PipelineError(
            f"{len(parse_errors)} of {len(raw_files)} raw file(s) failed to parse; "
            f"refusing to produce a partial dataset:\n  - {joined}"
        )

    matches = [pm.match for pm in parsed_matches]
    innings = [i for pm in parsed_matches for i in pm.innings]
    deliveries = [d for pm in parsed_matches for d in pm.deliveries]
    dismissals = [d for pm in parsed_matches for d in pm.dismissals]
    player_registry = [e for pm in parsed_matches for e in pm.player_registry_entries]
    players = build_players(parsed_matches)
    teams = build_teams(parsed_matches)
    venues = build_venues(parsed_matches)

    validation_report = validate_dataset(matches, innings, deliveries, dismissals)
    if not validation_report.is_valid:
        issues = "\n  - ".join(
            f"[{i.check}] {i.message}" for i in validation_report.fatal_issues
        )
        raise PipelineError(
            f"{len(validation_report.fatal_issues)} fatal validation issue(s) found; "
            f"refusing to write output:\n  - {issues}"
        )

    datasets = {
        "matches": matches,
        "innings": innings,
        "deliveries": deliveries,
        "dismissals": dismissals,
        "players": players,
        "teams": teams,
        "venues": venues,
        "player_registry": player_registry,
    }
    parquet_paths = write_parquet(datasets, processed_dir)

    duckdb_path = processed_dir / db_filename
    build_duckdb(parquet_paths, duckdb_path)

    profile = profile_dataset(
        matches,
        innings,
        deliveries,
        dismissals,
        players,
        teams,
        venues,
        validation_report,
        source_file_count=len(raw_files),
    )

    return PipelineResult(
        profile=profile,
        validation_report=validation_report,
        parquet_paths=parquet_paths,
        duckdb_path=duckdb_path,
    )
