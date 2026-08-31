"""Unit tests for ipl_intelligence.analytics.teams against synthetic_analytics_db.

Match m1: Home beat Away (winner="Home"). Matches m2-m5 also carry winner="Home" (see
conftest.py) -- the fixture doesn't vary results across matches, so these tests focus
on the win/loss/tie/no-result counting logic itself using directly-modified rows
where needed, plus the innings-total record queries already exercised in other tests.
"""

from ipl_intelligence.analytics.filters import AnalyticsFilters
from ipl_intelligence.analytics.teams import (
    TeamNotFoundError,
    get_team_record,
    highest_team_innings_totals,
    lowest_completed_team_innings_totals,
)


def test_team_record_basic_counts(synthetic_analytics_db):
    record = get_team_record("home", connection=synthetic_analytics_db)
    assert record.matches == 5  # m1..m5 all involve Home
    assert record.wins == 5
    assert record.losses == 0
    assert record.ties == 0
    assert record.no_results == 0
    assert record.win_percentage == 100.0


def test_win_percentage_denominator_excludes_no_results(synthetic_analytics_db):
    con = synthetic_analytics_db
    con.execute("UPDATE matches SET winner = NULL::VARCHAR, result_special = 'no result' WHERE match_id = 'm2'")
    record = get_team_record("home", connection=con)
    assert record.matches == 5
    assert record.no_results == 1
    assert record.wins == 4
    assert record.win_percentage == 100.0  # 4 / (5-1) * 100


def test_unresolved_tie_counts_in_denominator_as_non_win(synthetic_analytics_db):
    # A tie with NO recorded eliminator_winner (genuinely unresolved) -- must still
    # count as a tie, not a win or loss.
    con = synthetic_analytics_db
    con.execute("UPDATE matches SET winner = NULL::VARCHAR, result_special = 'tie' WHERE match_id = 'm3'")
    record = get_team_record("home", connection=con)
    assert record.ties == 1
    assert record.regulation_ties == 1
    assert record.wins_via_super_over == 0
    assert record.wins == 4
    assert record.win_percentage == 80.0  # 4 / 5 * 100


def test_tie_resolved_by_super_over_counts_as_win_not_tie(synthetic_analytics_db):
    # A regulation tie WITH a recorded eliminator_winner must count as a win/loss,
    # not an ordinary tie -- see docs/ANALYTICS_SPEC.md "Phase 3: team match-result
    # policy" and docs/DECISIONS.md.
    con = synthetic_analytics_db
    con.execute(
        "UPDATE matches SET winner = NULL::VARCHAR, result_special = 'tie', "
        "eliminator_winner = 'Home' WHERE match_id = 'm3'"
    )
    record = get_team_record("home", connection=con)
    assert record.ties == 0  # resolved -- not an unresolved tie
    assert record.regulation_ties == 1  # but still preserved as a regulation tie
    assert record.wins == 5  # counts as a win now
    assert record.wins_via_super_over == 1
    assert record.win_percentage == 100.0  # 5 / 5 * 100


def test_tie_resolved_by_super_over_against_this_team_counts_as_loss(synthetic_analytics_db):
    con = synthetic_analytics_db
    con.execute(
        "UPDATE matches SET winner = NULL::VARCHAR, result_special = 'tie', "
        "eliminator_winner = 'Away' WHERE match_id = 'm3'"
    )
    record = get_team_record("home", connection=con)
    assert record.ties == 0
    assert record.regulation_ties == 1
    assert record.losses == 1
    assert record.losses_via_super_over == 1
    assert record.wins == 4


def test_nonexistent_team_raises_clear_error(synthetic_analytics_db):
    try:
        get_team_record("does_not_exist", connection=synthetic_analytics_db)
        raise AssertionError("expected TeamNotFoundError")
    except TeamNotFoundError:
        pass


def test_highest_and_lowest_team_totals_scoped_to_venue(synthetic_analytics_db):
    highest = highest_team_innings_totals(
        filters=AnalyticsFilters(venue_id="test_venue"), connection=synthetic_analytics_db
    )
    assert highest[0].runs == 102  # m2's innings, the fixture's highest non-Super-Over total
    lowest = lowest_completed_team_innings_totals(
        filters=AnalyticsFilters(venue_id="test_venue"), connection=synthetic_analytics_db
    )
    assert all(r.runs <= 102 for r in lowest)


def test_super_over_excluded_from_highest_totals_by_default(synthetic_analytics_db):
    highest = highest_team_innings_totals(connection=synthetic_analytics_db)
    assert all(not (r.match_id == "m5") for r in highest)
