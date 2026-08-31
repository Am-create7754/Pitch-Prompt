"""Integration test for the full Phase 2 rules pipeline, run against Phase 1's own
canonical output (built here from the same small synthetic fixtures used by Phase 1's
integration tests -- see tests/fixtures/synthetic_matches/), so this suite never
depends on downloading the full Cricsheet dataset.
"""

from pathlib import Path

import duckdb
import pandas as pd
import pytest

from ipl_intelligence.ingestion.pipeline import run_pipeline as run_ingestion_pipeline
from ipl_intelligence.rules.pipeline import ENRICHED_TABLE_NAMES, RulesPipelineError, run_rules_pipeline

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic_matches"


@pytest.fixture
def processed_dir(tmp_path):
    run_ingestion_pipeline(FIXTURES_DIR, tmp_path)
    return tmp_path


def test_rules_pipeline_runs_end_to_end_against_fixtures(processed_dir):
    result = run_rules_pipeline(processed_dir)

    assert result.validation_report.is_valid
    assert set(result.parquet_paths) == set(ENRICHED_TABLE_NAMES)
    for path in result.parquet_paths.values():
        assert path.exists()

    # normal_match.json has: 1 bowled, 1 run out, 1 caught, 1 lbw dismissal
    assert result.profile.wicket_events == 4
    assert result.profile.team_wickets == 4  # none of these are retired hurt
    assert result.profile.bowler_wickets == 3  # run out is excluded


def test_phase1_canonical_datasets_remain_unchanged(processed_dir):
    matches_before = pd.read_parquet(processed_dir / "matches.parquet")
    deliveries_before = pd.read_parquet(processed_dir / "deliveries.parquet")

    run_rules_pipeline(processed_dir)

    matches_after = pd.read_parquet(processed_dir / "matches.parquet")
    deliveries_after = pd.read_parquet(processed_dir / "deliveries.parquet")
    pd.testing.assert_frame_equal(matches_before, matches_after)
    pd.testing.assert_frame_equal(deliveries_before, deliveries_after)


def test_duckdb_gains_enriched_tables_without_losing_phase1_tables(processed_dir):
    run_rules_pipeline(processed_dir)

    con = duckdb.connect(str(processed_dir / "ipl.duckdb"), read_only=True)
    try:
        tables = {row[0] for row in con.execute("SHOW TABLES").fetchall()}
        phase1_tables = {
            "matches",
            "innings",
            "deliveries",
            "dismissals",
            "players",
            "teams",
            "venues",
            "player_registry",
        }
        assert phase1_tables <= tables
        assert set(ENRICHED_TABLE_NAMES) <= tables

        # Phase 1 table row counts must be untouched
        assert con.execute("SELECT COUNT(*) FROM matches").fetchone()[0] == 3
        assert con.execute("SELECT COUNT(*) FROM deliveries").fetchone()[0] == 26
    finally:
        con.close()


def test_super_over_deliveries_are_flagged_and_counted(processed_dir):
    result = run_rules_pipeline(processed_dir)
    deliveries_enriched = pd.read_parquet(result.parquet_paths["deliveries_enriched"])

    so_rows = deliveries_enriched[deliveries_enriched["match_id"] == "super_over_match"]
    assert so_rows[so_rows["innings_number"].isin([3, 4])]["is_super_over"].all()
    assert not so_rows[so_rows["innings_number"].isin([1, 2])]["is_super_over"].any()
    assert result.profile.super_over_deliveries == 2  # the two SO deliveries in the fixture


def test_dls_shortened_innings_legal_balls_reflect_actual_deliveries_bowled(processed_dir):
    result = run_rules_pipeline(processed_dir)
    innings_state = pd.read_parquet(result.parquet_paths["innings_state"])

    dls_innings = innings_state[
        (innings_state["match_id"] == "dls_match") & (innings_state["innings_number"] == 2)
    ].iloc[0]
    # The fixture's second (D/L) innings has exactly 1 legal delivery -- must NOT be
    # inferred as a standard 20-over innings.
    assert dls_innings["legal_balls_bowled"] == 1
    assert dls_innings["overs_display"] == "0.1"


def test_pipeline_fails_clearly_when_phase1_output_is_missing(tmp_path):
    empty_dir = tmp_path / "no_phase1_output"
    empty_dir.mkdir()
    with pytest.raises(RulesPipelineError, match="not found"):
        run_rules_pipeline(empty_dir)


def test_economy_rate_computable_from_enriched_data_without_reimplementing_rules(processed_dir):
    # A forward-looking sanity check for Phase 3: economy rate must be computable
    # purely from deliveries_enriched's own columns, with no need to re-derive
    # legality or bowler-runs-conceded.
    result = run_rules_pipeline(processed_dir)
    deliveries_enriched = pd.read_parquet(result.parquet_paths["deliveries_enriched"])

    bowler_rows = deliveries_enriched[
        (deliveries_enriched["match_id"] == "normal_match") & (deliveries_enriched["bowler"] == "C Bowler")
    ]
    legal_balls = int(bowler_rows["is_legal_delivery"].sum())
    runs_conceded = int(bowler_rows["bowler_runs_conceded"].sum())
    # Over 0 of the fixture's first innings, bowled entirely by C Bowler: deliveries
    # score 0, 4, [wide=1], 1, [legbye=1, excluded], 0 (wicket), 6 -- 6 legal balls
    # (the wide doesn't count), runs conceded = 0+4+1+1+0+0+6 = 12 (legbye excluded).
    assert legal_balls == 6
    assert runs_conceded == 12
