"""Unit tests for ipl_intelligence.analytics.search against synthetic_analytics_db.

Uses the same fixture scenario as the other Phase 4 tests: P1's four batted innings
(11, 102*, 55*, 0 [run out]) and B1's four bowled innings.
"""

from ipl_intelligence.analytics.search import (
    search_batting_innings,
    search_bowling_innings,
    search_match_aggregate_runs,
    search_successful_chases,
    search_team_innings_totals,
)


def test_search_batting_innings_threshold_match(synthetic_analytics_db):
    results = search_batting_innings(min_runs=100, connection=synthetic_analytics_db)
    assert len(results) == 1
    assert results[0].match_id == "m2"
    assert results[0].runs == 102


def test_search_batting_innings_multiple_results(synthetic_analytics_db):
    results = search_batting_innings(min_runs=30, connection=synthetic_analytics_db)
    assert {r.match_id for r in results} == {"m2", "m3"}


def test_search_batting_innings_impossible_threshold_proves_absence(synthetic_analytics_db):
    results = search_batting_innings(min_runs=1000, connection=synthetic_analytics_db)
    assert results == []


def test_search_batting_innings_combined_thresholds(synthetic_analytics_db):
    # m2 has SR 600 (102 runs / 17 balls), m3 has SR 500 (55/11) -- both very high;
    # m1 has SR ~137.5 (11/8). A high min_strike_rate should exclude m1.
    results = search_batting_innings(min_strike_rate=400, min_balls_faced=5, connection=synthetic_analytics_db)
    assert {r.match_id for r in results} == {"m2", "m3"}


def test_search_bowling_innings_threshold_match(synthetic_analytics_db):
    results = search_bowling_innings(min_wickets=1, connection=synthetic_analytics_db)
    assert len(results) == 1
    assert results[0].match_id == "m1"
    assert results[0].wickets == 1


def test_search_bowling_innings_impossible_threshold_proves_absence(synthetic_analytics_db):
    results = search_bowling_innings(min_wickets=5, connection=synthetic_analytics_db)
    assert results == []


def test_search_team_innings_totals(synthetic_analytics_db):
    results = search_team_innings_totals(min_runs=100, connection=synthetic_analytics_db)
    assert len(results) == 1
    assert results[0].runs == 102


def test_search_successful_chases_none_in_fixture(synthetic_analytics_db):
    # No innings in the fixture has a target_runs set, so no chase can ever be
    # "successful" -- this must return [], not error.
    results = search_successful_chases(min_runs=1, connection=synthetic_analytics_db)
    assert results == []


def test_search_match_aggregate_runs(synthetic_analytics_db):
    # m1: 15 combined (innings 1 only, single-innings match in the fixture).
    results = search_match_aggregate_runs(min_total_runs=100, connection=synthetic_analytics_db)
    match_ids = {r.match_id for r in results}
    assert "m2" in match_ids  # m2's single innings alone is 102
    for r in results:
        assert r.total_runs >= 100


def test_search_match_aggregate_runs_impossible_threshold(synthetic_analytics_db):
    results = search_match_aggregate_runs(min_total_runs=100000, connection=synthetic_analytics_db)
    assert results == []
