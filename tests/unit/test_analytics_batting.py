"""Unit tests for ipl_intelligence.analytics.batting against the synthetic_analytics_db
fixture (tests/conftest.py). Expected values are hand-computed in that fixture's
docstring/comments and cross-checked here field by field -- see the fixture for the
exact scenario (P1's four innings: 11 runs out, 102* [17 sixes], 55* [11 fives], and a
0-ball run-out at the non-striker's end; plus a Super Over innings excluded by
default).
"""

from ipl_intelligence.analytics.batting import (
    PlayerNotFoundError,
    batting_leaderboard,
    get_batting_stats,
    list_batting_innings,
)
from ipl_intelligence.analytics.filters import AnalyticsFilters


def test_batting_stats_full_scenario(synthetic_analytics_db):
    stats = get_batting_stats(AnalyticsFilters(player_id="P1"), connection=synthetic_analytics_db)
    assert stats.matches == 4
    assert stats.innings == 4
    assert stats.not_outs == 2
    assert stats.runs == 168
    assert stats.balls_faced == 36
    assert stats.highest_score == 102
    assert stats.highest_score_is_not_out is True
    assert stats.average == 84.0
    assert stats.strike_rate == 168 / 36 * 100
    assert stats.fours == 1
    assert stats.sixes == 18
    assert stats.dot_balls == 3
    assert stats.dot_ball_percentage == 3 / 36 * 100
    assert stats.thirties_plus == 2
    assert stats.fifties == 1
    assert stats.hundreds == 1


def test_super_over_excluded_by_default(synthetic_analytics_db):
    stats = get_batting_stats(AnalyticsFilters(player_id="P1"), connection=synthetic_analytics_db)
    assert stats.matches == 4  # m5 (Super Over) not counted

    with_so = get_batting_stats(
        AnalyticsFilters(player_id="P1", include_super_overs=True), connection=synthetic_analytics_db
    )
    assert with_so.matches == 5
    assert with_so.runs == 168 + 6


def test_run_out_at_non_strikers_end_with_zero_balls_faced(synthetic_analytics_db):
    innings = list_batting_innings(AnalyticsFilters(player_id="P1"), connection=synthetic_analytics_db)
    m4 = next(i for i in innings if i.match_id == "m4")
    assert m4.runs == 0
    assert m4.balls_faced == 0
    assert m4.is_out is True
    assert m4.dismissal_kind == "run out"
    assert m4.strike_rate is None
    assert m4.strike_rate_undefined_reason == "no_balls_faced"


def test_not_out_innings_have_no_dismissal_kind(synthetic_analytics_db):
    innings = list_batting_innings(AnalyticsFilters(player_id="P1"), connection=synthetic_analytics_db)
    m2 = next(i for i in innings if i.match_id == "m2")
    assert m2.is_out is False
    assert m2.dismissal_kind is None


def test_zero_matches_player_with_no_qualifying_data_returns_zeroed_stats(synthetic_analytics_db):
    stats = get_batting_stats(
        AnalyticsFilters(player_id="P1", season="1999"), connection=synthetic_analytics_db
    )
    assert stats.matches == 0
    assert stats.innings == 0
    assert stats.runs == 0
    assert stats.balls_faced == 0
    assert stats.average is None
    assert stats.average_undefined_reason == "no_dismissals"
    assert stats.strike_rate is None
    assert stats.strike_rate_undefined_reason == "no_balls_faced"
    assert stats.highest_score is None


def test_nonexistent_player_raises_clear_error(synthetic_analytics_db):
    try:
        get_batting_stats(AnalyticsFilters(player_id="does_not_exist"), connection=synthetic_analytics_db)
        raise AssertionError("expected PlayerNotFoundError")
    except PlayerNotFoundError:
        pass


def test_season_filter_scopes_correctly(synthetic_analytics_db):
    # All fixture matches are season "2023" -- filtering to it should be a no-op vs. career.
    scoped = get_batting_stats(AnalyticsFilters(player_id="P1", season="2023"), connection=synthetic_analytics_db)
    career = get_batting_stats(AnalyticsFilters(player_id="P1"), connection=synthetic_analytics_db)
    assert scoped == career


def test_batting_leaderboard_matches_get_batting_stats(synthetic_analytics_db):
    # Regression test for a real bug found during Phase 3 development: the grouped
    # leaderboard query originally only counted innings where the player was
    # `batter_id`, silently dropping non-striker-only dismissed innings (a real case:
    # RG Sharma, match 501269 innings 2 in the actual dataset). Both code paths must
    # agree exactly.
    board = batting_leaderboard("runs", connection=synthetic_analytics_db)
    single = get_batting_stats(AnalyticsFilters(player_id="P1"), connection=synthetic_analytics_db)
    p1_row = next(s for s in board if s.player_id == "P1")
    assert p1_row.matches == single.matches
    assert p1_row.innings == single.innings
    assert p1_row.not_outs == single.not_outs
    assert p1_row.runs == single.runs
    assert p1_row.balls_faced == single.balls_faced
    assert p1_row.highest_score == single.highest_score
    assert p1_row.highest_score_is_not_out == single.highest_score_is_not_out
    assert p1_row.fifties == single.fifties
    assert p1_row.hundreds == single.hundreds
    assert p1_row.thirties_plus == single.thirties_plus


def test_batting_leaderboard_ranks_descending_by_runs(synthetic_analytics_db):
    board = batting_leaderboard("runs", connection=synthetic_analytics_db)
    runs = [s.runs for s in board]
    assert runs == sorted(runs, reverse=True)


def test_batting_leaderboard_qualification_excludes_low_sample(synthetic_analytics_db):
    from ipl_intelligence.analytics.qualification import Qualification

    board = batting_leaderboard(
        "average", qualification=Qualification(min_innings=100), connection=synthetic_analytics_db
    )
    assert board == []  # nobody in the fixture has 100 qualifying innings


def test_leaderboard_rejects_player_id_filter(synthetic_analytics_db):
    try:
        batting_leaderboard("runs", filters=AnalyticsFilters(player_id="P1"), connection=synthetic_analytics_db)
        raise AssertionError("expected ValueError")
    except ValueError:
        pass
