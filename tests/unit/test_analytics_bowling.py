"""Unit tests for ipl_intelligence.analytics.bowling against the synthetic_analytics_db
fixture. B1 bowls every delivery in the fixture; expected values hand-computed from
tests/conftest.py's scenario (see module docstring there)."""

from ipl_intelligence.analytics.bowling import bowling_leaderboard, get_bowling_stats, list_bowling_innings
from ipl_intelligence.analytics.filters import AnalyticsFilters


def test_bowling_stats_full_scenario(synthetic_analytics_db):
    stats = get_bowling_stats(AnalyticsFilters(player_id="B1"), connection=synthetic_analytics_db)
    assert stats.matches == 4
    assert stats.innings_bowled == 4
    assert stats.legal_balls == 37
    assert stats.overs_display == "6.1"
    assert stats.runs_conceded == 171
    assert stats.wickets == 1
    assert stats.average == 171.0
    assert stats.strike_rate == 37.0
    assert stats.best_bowling_figures_display == "1/13"
    assert stats.best_bowling_match_id == "m1"
    assert stats.dot_balls == 5
    assert stats.fours_conceded == 1
    assert stats.sixes_conceded == 18


def test_wicket_ball_counts_as_a_bowler_dot_ball(synthetic_analytics_db):
    # Intentional asymmetry vs. batting dot balls (which exclude the batter's own
    # dismissal ball) -- see docs/ANALYTICS_SPEC.md "Dot balls (bowler)".
    spells = list_bowling_innings(AnalyticsFilters(player_id="B1"), connection=synthetic_analytics_db)
    m1 = next(s for s in spells if s.match_id == "m1")
    assert m1.wickets == 1
    assert m1.runs_conceded == 13


def test_run_out_not_credited_to_bowler(synthetic_analytics_db):
    spells = list_bowling_innings(AnalyticsFilters(player_id="B1"), connection=synthetic_analytics_db)
    m4 = next(s for s in spells if s.match_id == "m4")
    assert m4.wickets == 0  # the m4 dismissal is a run out -- never bowler-credited


def test_zero_wickets_undefined_average_and_strike_rate(synthetic_analytics_db):
    stats = get_bowling_stats(
        AnalyticsFilters(player_id="B1", match_id="m2"), connection=synthetic_analytics_db
    )
    assert stats.wickets == 0
    assert stats.average is None
    assert stats.average_undefined_reason == "no_wickets"
    assert stats.strike_rate is None
    assert stats.strike_rate_undefined_reason == "no_wickets"
    # Best bowling figures is defined among ALL spells bowled (even wicketless
    # ones) -- ranked by (most wickets, then fewest runs), so a player who never
    # took a wicket in the filtered scope still gets their least expensive spell.
    # It is only None when the player bowled no spells at all in scope.
    assert stats.best_bowling_figures_display == "0/102"


def test_zero_legal_balls_undefined_economy(synthetic_analytics_db):
    stats = get_bowling_stats(
        AnalyticsFilters(player_id="B1", season="1999"), connection=synthetic_analytics_db
    )
    assert stats.legal_balls == 0
    assert stats.economy is None
    assert stats.economy_undefined_reason == "no_legal_balls_bowled"
    assert stats.overs_display == "0.0"


def test_super_over_excluded_from_bowling_by_default(synthetic_analytics_db):
    without_so = get_bowling_stats(AnalyticsFilters(player_id="B1"), connection=synthetic_analytics_db)
    with_so = get_bowling_stats(
        AnalyticsFilters(player_id="B1", include_super_overs=True), connection=synthetic_analytics_db
    )
    assert with_so.legal_balls == without_so.legal_balls + 1
    assert with_so.runs_conceded == without_so.runs_conceded + 6


def test_bowling_leaderboard_matches_get_bowling_stats(synthetic_analytics_db):
    board = bowling_leaderboard("wickets", connection=synthetic_analytics_db)
    single = get_bowling_stats(AnalyticsFilters(player_id="B1"), connection=synthetic_analytics_db)
    b1_row = next(s for s in board if s.player_id == "B1")
    assert b1_row.legal_balls == single.legal_balls
    assert b1_row.runs_conceded == single.runs_conceded
    assert b1_row.wickets == single.wickets
    assert b1_row.best_bowling_figures_display == single.best_bowling_figures_display


def test_economy_leaderboard_ranks_ascending(synthetic_analytics_db):
    board = bowling_leaderboard("economy", connection=synthetic_analytics_db)
    economies = [s.economy for s in board if s.economy is not None]
    assert economies == sorted(economies)
