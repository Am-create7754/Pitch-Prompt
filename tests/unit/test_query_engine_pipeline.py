"""Unit tests for `ipl_intelligence.query_engine.pipeline.build_canonical_query` --
validation failures (missing required fields, incompatible search fields, invalid
qualification) and successful resolution/canonicalization, against the deliberately
crafted `resolution_db` fixture (no delivery-level data needed; validation never
touches `deliveries_resolved`).
"""

from ipl_intelligence.query_engine.model import (
    QueryErrorCode,
    QueryIntent,
    SearchTarget,
    SearchThresholds,
    StatType,
    StructuredQuery,
)
from ipl_intelligence.query_engine.pipeline import build_canonical_query


def test_player_stats_resolves_successfully(resolution_db):
    query = StructuredQuery(intent=QueryIntent.PLAYER_STATS, player="MS Dhoni", stat_type=StatType.BATTING)
    canonical, error = build_canonical_query(query, resolution_db)
    assert error is None
    assert canonical.player_id == "p3"


def test_player_stats_missing_required_field(resolution_db):
    query = StructuredQuery(intent=QueryIntent.PLAYER_STATS, stat_type=StatType.BATTING)
    canonical, error = build_canonical_query(query, resolution_db)
    assert canonical is None
    assert error.code == QueryErrorCode.MISSING_REQUIRED_FIELD
    assert error.field == "player"


def test_player_stats_ambiguous_player_reports_candidates(resolution_db):
    query = StructuredQuery(intent=QueryIntent.PLAYER_STATS, player="Kohli", stat_type=StatType.BATTING)
    canonical, error = build_canonical_query(query, resolution_db)
    assert canonical is None
    assert error.code == QueryErrorCode.AMBIGUOUS_PLAYER
    assert {c.id for c in error.candidates} == {"p1", "p2"}


def test_player_stats_player_not_found(resolution_db):
    query = StructuredQuery(intent=QueryIntent.PLAYER_STATS, player="xyzrandomplayer", stat_type=StatType.BATTING)
    canonical, error = build_canonical_query(query, resolution_db)
    assert canonical is None
    assert error.code == QueryErrorCode.PLAYER_NOT_FOUND


def test_player_vs_team_missing_opponent(resolution_db):
    query = StructuredQuery(intent=QueryIntent.PLAYER_VS_TEAM, player="MS Dhoni", stat_type=StatType.BATTING)
    canonical, error = build_canonical_query(query, resolution_db)
    assert canonical is None
    assert error.code == QueryErrorCode.MISSING_REQUIRED_FIELD
    assert error.field == "opponent_team"


def test_player_vs_team_ambiguous_team(resolution_db):
    query = StructuredQuery(
        intent=QueryIntent.PLAYER_VS_TEAM, player="MS Dhoni", opponent_team="RCB", stat_type=StatType.BATTING
    )
    canonical, error = build_canonical_query(query, resolution_db)
    assert canonical is None
    assert error.code == QueryErrorCode.AMBIGUOUS_TEAM


def test_invalid_season_reports_structured_error(resolution_db):
    query = StructuredQuery(intent=QueryIntent.PLAYER_STATS, player="MS Dhoni", stat_type=StatType.BATTING, season="1999")
    canonical, error = build_canonical_query(query, resolution_db)
    assert canonical is None
    assert error.code == QueryErrorCode.INVALID_SEASON
    assert error.field == "season"


def test_invalid_phase_reports_structured_error(resolution_db):
    query = StructuredQuery(intent=QueryIntent.PLAYER_STATS, player="MS Dhoni", stat_type=StatType.BATTING, phase="teatime")
    canonical, error = build_canonical_query(query, resolution_db)
    assert canonical is None
    assert error.code == QueryErrorCode.INVALID_PHASE


def test_leaderboard_unsupported_metric(resolution_db):
    query = StructuredQuery(intent=QueryIntent.LEADERBOARD, stat_type=StatType.BATTING, metric="nonsense_metric")
    canonical, error = build_canonical_query(query, resolution_db)
    assert canonical is None
    assert error.code == QueryErrorCode.UNSUPPORTED_METRIC


def test_compare_players_requires_at_least_two(resolution_db):
    query = StructuredQuery(intent=QueryIntent.COMPARE_PLAYERS, players=["MS Dhoni"], stat_type=StatType.BATTING)
    canonical, error = build_canonical_query(query, resolution_db)
    assert canonical is None
    assert error.code == QueryErrorCode.MISSING_REQUIRED_FIELD
    assert error.field == "players"


def test_compare_players_resolves_two(resolution_db):
    query = StructuredQuery(
        intent=QueryIntent.COMPARE_PLAYERS, players=["MS Dhoni", "SK Raina"], stat_type=StatType.BATTING
    )
    canonical, error = build_canonical_query(query, resolution_db)
    assert error is None
    assert canonical.player_ids == ["p3", "p6"]


def test_negative_min_sample_size_is_invalid_qualification(resolution_db):
    query = StructuredQuery(
        intent=QueryIntent.LEADERBOARD, stat_type=StatType.BATTING, metric="runs", min_sample_size=-1
    )
    canonical, error = build_canonical_query(query, resolution_db)
    assert canonical is None
    assert error.code == QueryErrorCode.INVALID_QUALIFICATION


def test_record_search_missing_target_and_thresholds(resolution_db):
    query = StructuredQuery(intent=QueryIntent.RECORD_SEARCH)
    canonical, error = build_canonical_query(query, resolution_db)
    assert canonical is None
    assert error.code == QueryErrorCode.MISSING_REQUIRED_FIELD


def test_record_search_bowling_threshold_on_batting_target_is_incompatible(resolution_db):
    query = StructuredQuery(
        intent=QueryIntent.RECORD_SEARCH,
        search_target=SearchTarget.BATTING_INNINGS,
        search_thresholds=SearchThresholds(min_wickets=5),
    )
    canonical, error = build_canonical_query(query, resolution_db)
    assert canonical is None
    assert error.code == QueryErrorCode.INCOMPATIBLE_FIELDS


def test_record_search_batting_threshold_on_bowling_target_is_incompatible(resolution_db):
    query = StructuredQuery(
        intent=QueryIntent.RECORD_SEARCH,
        search_target=SearchTarget.BOWLING_INNINGS,
        search_thresholds=SearchThresholds(min_runs=200),
    )
    canonical, error = build_canonical_query(query, resolution_db)
    assert canonical is None
    assert error.code == QueryErrorCode.INCOMPATIBLE_FIELDS


def test_record_search_valid_builds_canonical_query(resolution_db):
    query = StructuredQuery(
        intent=QueryIntent.RECORD_SEARCH,
        search_target=SearchTarget.BATTING_INNINGS,
        search_thresholds=SearchThresholds(min_runs=150),
    )
    canonical, error = build_canonical_query(query, resolution_db)
    assert error is None
    assert canonical.search_target == SearchTarget.BATTING_INNINGS
    assert canonical.search_thresholds.min_runs == 150


def test_matchup_resolves_batter_and_bowler(resolution_db):
    query = StructuredQuery(intent=QueryIntent.MATCHUP, batter="MS Dhoni", bowler="SK Raina")
    canonical, error = build_canonical_query(query, resolution_db)
    assert error is None
    assert canonical.batter_id == "p3"
    assert canonical.bowler_id == "p6"


def test_unsupported_operation_intent(resolution_db):
    query = StructuredQuery.model_construct(intent="not_a_real_intent")
    canonical, error = build_canonical_query(query, resolution_db)
    assert canonical is None
    assert error.code == QueryErrorCode.UNSUPPORTED_OPERATION
