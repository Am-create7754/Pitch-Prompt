"""Unit tests for ipl_intelligence.analytics.filters.build_where."""

import pytest

from ipl_intelligence.analytics.filters import AnalyticsFilters, build_where


def test_no_filters_excludes_super_overs_by_default():
    where_sql, params = build_where(AnalyticsFilters())
    assert where_sql == " WHERE NOT is_super_over"
    assert params == []


def test_include_super_overs_true_produces_empty_where():
    where_sql, params = build_where(AnalyticsFilters(include_super_overs=True))
    assert where_sql == ""
    assert params == []


def test_player_filter_requires_player_col():
    with pytest.raises(ValueError):
        build_where(AnalyticsFilters(player_id="p1"))


def test_player_filter_single_column():
    where_sql, params = build_where(AnalyticsFilters(player_id="p1"), player_col="batter_id")
    assert "batter_id = ?" in where_sql
    assert "p1" in params


def test_player_filter_or_tuple_of_columns():
    where_sql, params = build_where(AnalyticsFilters(player_id="p1"), player_col=("batter_id", "non_striker_id"))
    assert "(batter_id = ? OR non_striker_id = ?)" in where_sql
    assert params == ["p1", "p1"]


def test_team_filters_require_column_mapping():
    with pytest.raises(ValueError):
        build_where(AnalyticsFilters(team_id="t1"))
    with pytest.raises(ValueError):
        build_where(AnalyticsFilters(opponent_team_id="t2"))


def test_all_filters_combine_with_and():
    filters = AnalyticsFilters(
        player_id="p1",
        team_id="t1",
        opponent_team_id="t2",
        venue_id="v1",
        match_id="m1",
        season="2020",
        date_from="2020-01-01",
        date_to="2020-12-31",
    )
    where_sql, params = build_where(
        filters, player_col="batter_id", own_team_col="batting_team_id", opponent_team_col="bowling_team_id"
    )
    assert where_sql.count(" AND ") == 8  # 9 conditions total, including default super-over exclusion
    assert params == ["p1", "t1", "t2", "v1", "m1", "2020", "2020-01-01", "2020-12-31"]
