"""Integration tests for the full Phase 1 ingestion pipeline (parse -> validate ->
Parquet -> DuckDB -> profile), run against the small synthetic fixture set so the
suite doesn't depend on downloading the full Cricsheet dataset (docs/TESTING_STRATEGY.md).
"""

from pathlib import Path

import duckdb
import pandas as pd
import pytest

from ipl_intelligence.ingestion.pipeline import PipelineError, run_pipeline

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic_matches"

EXPECTED_TABLES = {
    "matches",
    "innings",
    "deliveries",
    "dismissals",
    "players",
    "teams",
    "venues",
    "player_registry",
}


def test_pipeline_runs_end_to_end_against_fixtures(tmp_path):
    result = run_pipeline(FIXTURES_DIR, tmp_path)

    assert result.validation_report.is_valid
    assert result.profile.matches == 3
    assert result.profile.super_over_matches == 1
    assert result.profile.dls_affected_matches == 1
    assert result.profile.no_result_or_tie_matches == 1

    assert set(result.parquet_paths) == EXPECTED_TABLES
    for path in result.parquet_paths.values():
        assert path.exists()

    assert result.duckdb_path.exists()


def test_processed_parquet_files_are_readable_and_row_counts_match_profile(tmp_path):
    result = run_pipeline(FIXTURES_DIR, tmp_path)

    matches_df = pd.read_parquet(result.parquet_paths["matches"])
    deliveries_df = pd.read_parquet(result.parquet_paths["deliveries"])
    assert len(matches_df) == result.profile.matches
    assert len(deliveries_df) == result.profile.deliveries


def test_duckdb_exposes_all_canonical_tables_and_matches_parquet_row_counts(tmp_path):
    result = run_pipeline(FIXTURES_DIR, tmp_path)

    con = duckdb.connect(str(result.duckdb_path))
    try:
        tables = {row[0] for row in con.execute("SHOW TABLES").fetchall()}
        assert tables == EXPECTED_TABLES

        for table_name, parquet_path in result.parquet_paths.items():
            duckdb_count = con.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]  # noqa: S608
            parquet_count = len(pd.read_parquet(parquet_path))
            assert duckdb_count == parquet_count, table_name
    finally:
        con.close()


def test_duckdb_foreign_key_consistency_across_tables(tmp_path):
    result = run_pipeline(FIXTURES_DIR, tmp_path)

    con = duckdb.connect(str(result.duckdb_path))
    try:
        orphan_innings = con.execute(
            "SELECT COUNT(*) FROM innings i "
            "LEFT JOIN matches m USING (match_id) WHERE m.match_id IS NULL"
        ).fetchone()[0]
        assert orphan_innings == 0

        orphan_deliveries = con.execute(
            "SELECT COUNT(*) FROM deliveries d "
            "LEFT JOIN innings i ON d.match_id = i.match_id AND d.innings_number = i.innings_number "
            "WHERE i.match_id IS NULL"
        ).fetchone()[0]
        assert orphan_deliveries == 0

        orphan_dismissals = con.execute(
            "SELECT COUNT(*) FROM dismissals dm "
            "LEFT JOIN deliveries d ON dm.delivery_id = d.delivery_id "
            "WHERE d.delivery_id IS NULL"
        ).fetchone()[0]
        assert orphan_dismissals == 0
    finally:
        con.close()


def test_raw_source_files_are_never_modified(tmp_path):
    original_bytes = {p: p.read_bytes() for p in FIXTURES_DIR.glob("*.json")}
    run_pipeline(FIXTURES_DIR, tmp_path)
    for path, original in original_bytes.items():
        assert path.read_bytes() == original


def test_pipeline_fails_clearly_when_raw_dir_is_empty(tmp_path):
    empty_raw_dir = tmp_path / "empty_raw"
    empty_raw_dir.mkdir()
    with pytest.raises(PipelineError, match="No raw Cricsheet match files found"):
        run_pipeline(empty_raw_dir, tmp_path / "out")


def test_pipeline_fails_clearly_on_malformed_source_file(tmp_path):
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    (raw_dir / "bad.json").write_text("{ not valid json", encoding="utf-8")
    with pytest.raises(PipelineError, match="failed to parse"):
        run_pipeline(raw_dir, tmp_path / "out")


def test_player_identity_resolves_via_per_match_registry_not_global_name(tmp_path):
    result = run_pipeline(FIXTURES_DIR, tmp_path)
    players_df = pd.read_parquet(result.parquet_paths["players"])
    registry_df = pd.read_parquet(result.parquet_paths["player_registry"])

    # Every player_id referenced by the per-match registry must exist in the
    # canonical players table (no dangling identity).
    assert set(registry_df["player_id"]) <= set(players_df["player_id"])
