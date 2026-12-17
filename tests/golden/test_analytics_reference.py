"""Golden/reference validation for Phase 3 analytics against real, well-documented
IPL players and matches (docs/TESTING_STRATEGY.md "Phase 2 golden tests" pattern,
extended to Phase 3).

Like Phase 2's golden tests, these read the local `data/processed/ipl.duckdb` (built
from the real, locally-downloaded Cricsheet dataset, gitignored) and are skipped --
not failed -- when it doesn't exist. No real Cricsheet data is committed to git.

Each reference value's provenance is documented inline: several are widely-known,
independently documented facts about IPL history (verified against this project's own
local dataset during Phase 3 development, not copied from an external source).
"""

from pathlib import Path

import duckdb
import pytest

from ipl_intelligence.analytics.batting import batting_leaderboard, get_batting_stats
from ipl_intelligence.analytics.bowling import bowling_leaderboard, get_bowling_stats
from ipl_intelligence.analytics.filters import AnalyticsFilters
from ipl_intelligence.analytics.matches import best_bowling_figures, highest_individual_scores
from ipl_intelligence.analytics.teams import get_team_record

DB_PATH = Path("data/processed/ipl.duckdb")

pytestmark = pytest.mark.skipif(
    not DB_PATH.exists()
    or not duckdb.connect(str(DB_PATH), read_only=True).execute(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = 'deliveries_resolved'"
    ).fetchone()[0],
    reason="Real processed + analytics-built dataset not present locally -- run "
    "`python -m ipl_intelligence.ingestion --download`, `python -m ipl_intelligence.rules`, "
    "then `python -m ipl_intelligence.analytics build` first.",
)


@pytest.fixture(scope="module")
def con():
    connection = duckdb.connect(str(DB_PATH), read_only=True)
    yield connection
    connection.close()


def _player_id(con, display_name: str) -> str:
    return con.execute("SELECT player_id FROM players WHERE display_name = ?", [display_name]).fetchone()[0]


def test_kohli_2016_season_matches_the_real_ipl_record(con):
    """V Kohli's 2016 IPL season is one of the most famous single-season batting
    records in IPL history: 973 runs, 4 centuries. Widely documented public record,
    verified directly against this project's local dataset."""
    kohli_id = _player_id(con, "V Kohli")
    stats = get_batting_stats(AnalyticsFilters(player_id=kohli_id, season="2016"), connection=con)
    assert stats.runs == 973
    assert stats.hundreds == 4


def test_2008_ipl_opener_mccullum_innings(con):
    """BB McCullum's 158* off 73 balls in the IPL's inaugural match (18 Apr 2008) is
    one of the most famous individual innings in IPL history."""
    mccullum_id = _player_id(con, "BB McCullum")
    stats = get_batting_stats(AnalyticsFilters(player_id=mccullum_id, match_id="335982"), connection=con)
    assert stats.runs == 158
    assert stats.balls_faced == 73
    assert stats.highest_score_is_not_out is True


def test_bumrah_famous_five_for_ten(con):
    """JJ Bumrah's 5/10 (IPL 2020) is a well-documented, famous bowling performance."""
    bumrah_id = _player_id(con, "JJ Bumrah")
    stats = get_bowling_stats(AnalyticsFilters(player_id=bumrah_id), connection=con)
    assert stats.best_bowling_figures_display == "5/10"


def test_gayle_175_is_the_highest_individual_score_in_the_dataset(con):
    """Chris Gayle's 175* (2013) is the highest individual innings in IPL history."""
    top = highest_individual_scores(limit=1, connection=con)
    assert top[0].display_name == "CH Gayle"
    assert top[0].runs == 175
    assert top[0].is_out is False


def test_best_bowling_figures_dataset_wide_are_internally_consistent(con):
    top = best_bowling_figures(limit=5, connection=con)
    wickets = [b.wickets for b in top]
    assert wickets == sorted(wickets, reverse=True)
    # Every entry must actually reconcile with a real recognizable spell shape.
    for spell in top:
        assert spell.wickets >= 5
        assert spell.legal_balls <= 24  # a single T20 spell is at most 4 overs


def test_batting_and_bowling_leaderboards_agree_with_get_stats_for_top_entries(con):
    # Cross-check the fast grouped leaderboard query against the (independently
    # implemented) per-player aggregate query for the top run-scorer, guarding
    # against the exact class of discrepancy found during Phase 3 development
    # (see docs/DECISIONS.md).
    top_batter = batting_leaderboard("runs", limit=1, connection=con)[0]
    recomputed = get_batting_stats(AnalyticsFilters(player_id=top_batter.player_id), connection=con)
    assert top_batter.runs == recomputed.runs
    assert top_batter.matches == recomputed.matches
    assert top_batter.innings == recomputed.innings

    top_bowler = bowling_leaderboard("wickets", limit=1, connection=con)[0]
    recomputed_bowler = get_bowling_stats(AnalyticsFilters(player_id=top_bowler.player_id), connection=con)
    assert top_bowler.wickets == recomputed_bowler.wickets
    assert top_bowler.runs_conceded == recomputed_bowler.runs_conceded


def _team_id(con, raw_name: str) -> str:
    return con.execute("SELECT team_id FROM teams WHERE raw_name = ?", [raw_name]).fetchone()[0]


def test_real_super_over_decided_tie_counts_as_a_win_for_the_eliminator_winner(con):
    """Match 1216517 (Mumbai Indians vs Kings XI Punjab, 18 Oct 2020): tied in
    regulation (both scored 176/6), then tied again through a first Super Over, with
    Kings XI Punjab winning the second Super Over -- Cricsheet records this as
    `result_special = "tie"` with `eliminator_winner = "Kings XI Punjab"`. Under the
    Phase 3 team match-result policy, this must count as a win for Kings XI Punjab and
    a loss for Mumbai Indians, not an ordinary tie for either side."""
    kxip_id = _team_id(con, "Kings XI Punjab")
    mi_id = _team_id(con, "Mumbai Indians")

    kxip_record = get_team_record(kxip_id, filters=AnalyticsFilters(match_id="1216517"), connection=con)
    assert kxip_record.matches == 1
    assert kxip_record.wins == 1
    assert kxip_record.ties == 0
    assert kxip_record.regulation_ties == 1
    assert kxip_record.wins_via_super_over == 1

    mi_record = get_team_record(mi_id, filters=AnalyticsFilters(match_id="1216517"), connection=con)
    assert mi_record.matches == 1
    assert mi_record.losses == 1
    assert mi_record.ties == 0
    assert mi_record.regulation_ties == 1
    assert mi_record.losses_via_super_over == 1


def test_all_real_tie_matches_have_a_recorded_eliminator_winner(con):
    """As of this dataset, every one of the 16 real regulation-tie IPL matches has a
    recorded `eliminator_winner` -- i.e. `TeamRecord.ties` (unresolved ties) should be
    0 for every team when summed, and `regulation_ties` should account for all of
    them. This is a dataset-wide integrity check for the team match-result policy,
    not a single-match spot check."""
    unresolved = con.execute(
        "SELECT COUNT(*) FROM matches WHERE result_special = 'tie' AND eliminator_winner IS NULL"
    ).fetchone()[0]
    assert unresolved == 0

    total_ties = con.execute("SELECT COUNT(*) FROM matches WHERE result_special = 'tie'").fetchone()[0]
    assert total_ties == 16


def test_rg_sharma_non_striker_only_dismissal_is_consistent_across_all_query_paths(con):
    """Regression test for a real correctness bug found and fixed during Phase 3
    development: RG Sharma, match 501269 (2011-05-25) innings 2, stood at the
    non-striker's end for three deliveries and was run out without ever facing a
    single ball -- a genuine dismissed innings with 0 runs and 0 balls faced. He never
    appears as `batter` on any delivery in that innings, only as `non_striker`.

    This must be counted consistently as one batted (and dismissed) innings by every
    query path: the per-innings list, the career aggregate, a season-scoped aggregate,
    and the cross-player leaderboard -- verifying the exact class of discrepancy fixed
    in `batting_leaderboard` (docs/DECISIONS.md "Phase 3 leaderboard performance
    design") cannot recur silently.
    """
    from ipl_intelligence.analytics.batting import list_batting_innings

    rohit_id = _player_id(con, "RG Sharma")
    filters = AnalyticsFilters(player_id=rohit_id)

    # 1. Per-innings: the specific innings must appear, with 0 runs/0 balls, as out.
    innings = list_batting_innings(filters, connection=con)
    match_innings = next(i for i in innings if i.match_id == "501269" and i.innings_number == 2)
    assert match_innings.runs == 0
    assert match_innings.balls_faced == 0
    assert match_innings.is_out is True
    assert match_innings.dismissal_kind == "run out"

    # 2. Career aggregate: this innings must be included in matches/innings counts.
    career = get_batting_stats(filters, connection=con)
    assert "501269" in {i.match_id for i in innings}
    assert career.matches == len({i.match_id for i in innings})
    assert career.innings == len(innings)

    # 3. Season-scoped aggregate (2011) must independently agree with the per-innings
    # list filtered to that season.
    season_innings = [i for i in innings if i.season_raw == "2011"]
    season_stats = get_batting_stats(AnalyticsFilters(player_id=rohit_id, season="2011"), connection=con)
    assert season_stats.innings == len(season_innings)
    assert season_stats.matches == len({i.match_id for i in season_innings})
    assert any(i.match_id == "501269" for i in season_innings)

    # 4. Cross-player leaderboard must agree exactly with the career aggregate --
    # this is the specific query path where the bug was originally found.
    board = batting_leaderboard("runs", limit=1000, connection=con)
    leaderboard_row = next(s for s in board if s.player_id == rohit_id)
    assert leaderboard_row.matches == career.matches
    assert leaderboard_row.innings == career.innings
    assert leaderboard_row.not_outs == career.not_outs
    assert leaderboard_row.runs == career.runs


def test_phase4_high_sample_matchup_kohli_vs_ashwin(con):
    """V Kohli vs R Ashwin is one of the most-analyzed real IPL matchups (extensive
    media coverage of Ashwin's mankad-adjacent and tactical battles with Kohli over
    many seasons) -- a genuinely high-sample real pairing, verified directly against
    this project's local dataset."""
    from ipl_intelligence.analytics.matchups import get_matchup

    kohli_id = _player_id(con, "V Kohli")
    ashwin_id = _player_id(con, "R Ashwin")
    m = get_matchup(kohli_id, ashwin_id, connection=con)
    assert m.balls >= 100  # genuinely high sample, not a handful of deliveries
    assert m.runs == 181
    assert m.balls == 149
    assert m.dismissals == 1


def test_phase4_kohli_powerplay_record(con):
    from ipl_intelligence.analytics.batting import get_batting_stats

    kohli_id = _player_id(con, "V Kohli")
    pp = get_batting_stats(AnalyticsFilters(player_id=kohli_id, phase="powerplay"), connection=con)
    assert pp.balls_faced > 0
    assert pp.runs == 3477
    assert pp.balls_faced == 2684


def test_phase4_kohli_death_overs_record(con):
    """Kohli's death-overs strike rate (~188) is well above his powerplay/middle
    figures, consistent with his real, well-documented shift toward a death-overs
    finisher role in the latter half of his IPL career."""
    from ipl_intelligence.analytics.batting import get_batting_stats

    kohli_id = _player_id(con, "V Kohli")
    death = get_batting_stats(AnalyticsFilters(player_id=kohli_id, phase="death"), connection=con)
    powerplay = get_batting_stats(AnalyticsFilters(player_id=kohli_id, phase="powerplay"), connection=con)
    assert death.runs == 1573
    assert death.balls_faced == 835
    assert death.strike_rate > powerplay.strike_rate


def test_phase4_bumrah_is_a_death_overs_specialist(con):
    """JJ Bumrah's real-world reputation is as an elite death-overs bowler -- the
    large majority of his career wickets come in the death overs specifically."""
    from ipl_intelligence.analytics.bowling import get_bowling_stats

    bumrah_id = _player_id(con, "JJ Bumrah")
    death = get_bowling_stats(AnalyticsFilters(player_id=bumrah_id, phase="death"), connection=con)
    career = get_bowling_stats(AnalyticsFilters(player_id=bumrah_id), connection=con)
    assert death.wickets == 173
    assert death.wickets / career.wickets > 0.9  # the large majority of his wickets


def test_phase4_kohli_vs_mumbai_indians(con):
    """RCB vs Mumbai Indians is one of IPL's most storied rivalries; Kohli (RCB's
    long-time talisman) has a large, well-documented sample against MI specifically."""
    from ipl_intelligence.analytics.batting import get_batting_stats

    kohli_id = _player_id(con, "V Kohli")
    mi_id = _team_id(con, "Mumbai Indians")
    vs_mi = get_batting_stats(AnalyticsFilters(player_id=kohli_id, opponent_team_id=mi_id), connection=con)
    assert vs_mi.matches == 35
    assert vs_mi.runs == 972


def test_phase4_kohli_at_home_ground(con):
    """M Chinnaswamy Stadium is Kohli's home ground (RCB) for his entire career --
    real, well-documented as a stronghold for him, with a far larger sample and
    materially different figures than his powerplay/death splits above."""
    from ipl_intelligence.analytics.batting import get_batting_stats

    kohli_id = _player_id(con, "V Kohli")
    chinnaswamy_id = con.execute(
        "SELECT venue_id FROM venues WHERE display_name = 'M Chinnaswamy Stadium'"
    ).fetchone()[0]
    at_venue = get_batting_stats(AnalyticsFilters(player_id=kohli_id, venue_id=chinnaswamy_id), connection=con)
    assert at_venue.matches == 96
    assert at_venue.runs == 3448


def test_phase4_career_vs_season_comparison(con):
    from ipl_intelligence.analytics.comparisons import batting_career_vs_season

    kohli_id = _player_id(con, "V Kohli")
    career, season_2016 = batting_career_vs_season(kohli_id, "2016", connection=con)
    assert career.runs == 9336
    assert season_2016.runs == 973  # the real 2016 record, also covered in its own test
    assert career.runs > season_2016.runs


def test_phase4_qualified_death_overs_strike_rate_leaderboard(con):
    """AB de Villiers topping a qualified (min 200 balls) death-overs strike-rate
    leaderboard matches his extremely well-documented real-world reputation as one of
    the greatest T20/IPL death-overs hitters."""
    from ipl_intelligence.analytics.batting import batting_leaderboard
    from ipl_intelligence.analytics.qualification import Qualification

    board = batting_leaderboard(
        "strike_rate", filters=AnalyticsFilters(phase="death"), qualification=Qualification(min_balls_faced=200), limit=5
    )
    assert board[0].display_name == "AB de Villiers"
    assert board[0].balls_faced >= 200
    # Qualification must be genuinely enforced, not just documented.
    assert all(b.balls_faced >= 200 for b in board)
    strike_rates = [b.strike_rate for b in board]
    assert strike_rates == sorted(strike_rates, reverse=True)


def test_phase4_record_search_returns_real_matches(con):
    from ipl_intelligence.analytics.search import search_batting_innings

    results = search_batting_innings(min_runs=150, connection=con)
    assert len(results) == 3
    assert {r.display_name for r in results} == {"CH Gayle", "BB McCullum", "KL Rahul"}


def test_phase4_deliberately_impossible_search_proves_absence(con):
    """No IPL innings of 200+ exists in this dataset -- the search must prove that by
    returning an empty list, not omit an answer or guess."""
    from ipl_intelligence.analytics.search import search_batting_innings

    results = search_batting_innings(min_runs=200, connection=con)
    assert results == []


def test_season_order_is_chronological_and_deterministic():
    """`2009` and `2009/10` share season_start_year 2009; ordering on that alone made
    their order vary between runs (seen live: a career story listed 2010 before 2009).
    Seasons must follow when they were actually played, every time."""
    from ipl_intelligence.analytics.comparisons import batting_by_season

    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        orders = {tuple(batting_by_season("ba607b88", connection=con)) for _ in range(5)}
    finally:
        con.close()
    assert len(orders) == 1
    order = list(orders.pop())
    assert order[:4] == ["2007/08", "2009", "2009/10", "2011"]
    assert order.index("2020/21") < order.index("2021")
