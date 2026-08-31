"""Integration test for the Phase 3 analytics fact-table build, run end to end from
Phase 1's synthetic fixtures (ingestion -> rules -> analytics), so this suite never
depends on downloading the full Cricsheet dataset.
"""

from pathlib import Path

import duckdb
import pytest

from ipl_intelligence.analytics.batting import get_batting_stats
from ipl_intelligence.analytics.build import AnalyticsBuildError, audit_resolved_tables, build_resolved_tables
from ipl_intelligence.analytics.filters import AnalyticsFilters
from ipl_intelligence.ingestion.pipeline import run_pipeline as run_ingestion_pipeline
from ipl_intelligence.rules.pipeline import run_rules_pipeline

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic_matches"


@pytest.fixture
def processed_dir(tmp_path):
    run_ingestion_pipeline(FIXTURES_DIR, tmp_path)
    run_rules_pipeline(tmp_path)
    return tmp_path


def test_analytics_build_end_to_end(processed_dir):
    parquet_paths = build_resolved_tables(processed_dir)
    assert set(parquet_paths) == {"deliveries_resolved", "dismissals_resolved"}
    for path in parquet_paths.values():
        assert path.exists()

    audit = audit_resolved_tables(processed_dir)
    assert audit["deliveries_resolved_rows"] == 26  # matches Phase 1/2's known fixture delivery count
    assert audit["unresolved_batter_id"] == 0
    assert audit["unresolved_bowler_id"] == 0
    assert audit["unresolved_batting_team_id"] == 0
    assert audit["unresolved_bowling_team_id"] == 0
    assert audit["unresolved_player_out_id"] == 0


def test_phase1_and_phase2_tables_remain_unchanged(processed_dir):
    con = duckdb.connect(str(processed_dir / "ipl.duckdb"), read_only=True)
    before = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ["matches", "deliveries", "deliveries_enriched"]}
    con.close()

    build_resolved_tables(processed_dir)

    con = duckdb.connect(str(processed_dir / "ipl.duckdb"), read_only=True)
    after = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ["matches", "deliveries", "deliveries_enriched"]}
    con.close()
    assert before == after


def test_get_batting_stats_against_fixture_player(processed_dir):
    build_resolved_tables(processed_dir)
    con = duckdb.connect(str(processed_dir / "ipl.duckdb"), read_only=True)
    try:
        # "A Player" appears in all 3 Phase 1 synthetic fixture files (normal_match,
        # super_over_match, dls_match all reuse the name) -- see
        # tests/fixtures/synthetic_matches/*.json.
        player_id = con.execute("SELECT player_id FROM players WHERE display_name = 'A Player'").fetchone()[0]
        stats = get_batting_stats(AnalyticsFilters(player_id=player_id), connection=con)
        assert stats.matches == 3
        assert stats.runs > 0
    finally:
        con.close()


def test_build_fails_clearly_without_rules_output(tmp_path):
    from ipl_intelligence.ingestion.pipeline import run_pipeline

    run_pipeline(FIXTURES_DIR, tmp_path)  # ingestion only, no rules step
    with pytest.raises(AnalyticsBuildError, match="missing required table"):
        build_resolved_tables(tmp_path)


def test_build_fails_clearly_without_any_processed_data(tmp_path):
    with pytest.raises(AnalyticsBuildError, match="not found"):
        build_resolved_tables(tmp_path)
