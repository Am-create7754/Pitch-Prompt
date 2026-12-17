"""Phase 18 Match Centre against the real all-format international dataset. Scorecards
are checked against manually verified real results (SA v Australia, Perth, Nov 2016;
the DLS-revised India v Pakistan ODI, Edgbaston 2017; a tied T20I with a Super Over),
everything else against independent queries over the rules-derived tables -- and
every "as of" figure is checked for leakage from the match itself or later."""

import random

import duckdb
import pytest

from ipl_intelligence.matchcentre.build import current_db

DB = current_db()

pytestmark = pytest.mark.skipif(not DB.exists(), reason="All-format dataset not built (python -m ipl_intelligence.matchcentre build --download).")


@pytest.fixture(scope="module")
def con():
    c = duckdb.connect(str(DB), read_only=True)
    yield c
    c.close()


@pytest.fixture(scope="module")
def perth(con):
    from ipl_intelligence.matchcentre.analysis import build_match_analysis

    return build_match_analysis("1000851", con)


def test_perth_2016_scorecard(perth):
    h = perth.header
    assert (h.format, h.result, h.venue_name.startswith("Western Australia")) == ("Test", "South Africa won by 177 runs", True)
    assert [(i.batting_team, i.runs, i.wickets, i.declared) for i in perth.innings] == [
        ("South Africa", 242, 10, False), ("Australia", 244, 10, False), ("South Africa", 540, 8, True), ("Australia", 361, 10, False)]
    first, second, third, fourth = perth.innings
    dk = next(b for b in first.batting if b.name == "Q de Kock")
    assert (dk.runs, dk.balls, dk.dismissal) == (84, 101, "c SE Marsh b JR Hazlewood")
    starc = next(b for b in first.bowling if b.name == "MA Starc")
    assert (starc.overs, starc.runs, starc.wickets) == ("18.4", 71, 4)
    warner = next(b for b in second.batting if b.name == "DA Warner")
    assert (warner.runs, warner.dismissal) == (97, "c HM Amla b DW Steyn")
    assert {b.name: b.runs for b in third.batting if b.name in ("JP Duminy", "D Elgar")} == {"JP Duminy": 141, "D Elgar": 127}
    rabada = next(b for b in fourth.bowling if b.name == "K Rabada")
    assert (rabada.overs, rabada.runs, rabada.wickets) == ("31.0", 92, 5)
    nevill = next(b for b in fourth.batting if b.name == "PM Nevill")
    assert (nevill.runs, nevill.not_out) == (60, True)
    assert fourth.target == 539  # 242 + 540 - 244 + 1
    assert [p.key for p in first.phases] == ["new_ball", "old_ball"]
    assert perth.innings[0].partnerships[0].wicket == 1


def test_special_results(con):
    from ipl_intelligence.matchcentre.analysis import build_match_analysis

    dls = build_match_analysis("1022353", con)
    assert dls.header.result == "India won by 124 runs (DLS method)"
    assert (dls.innings[1].target, dls.innings[1].target_balls) == (289, 246)  # 289 in 41 overs
    tie = build_match_analysis("1144172", con)
    assert tie.header.result == "Match tied (South Africa won the Super Over)"
    assert [i.is_super_over for i in tie.innings] == [False, False, True, True]
    assert tie.innings[2].phases[0].key == "super_over"


def test_scorecard_invariants_on_a_random_sample(con):
    from ipl_intelligence.matchcentre.analysis import build_match_analysis

    rng = random.Random(18)
    for fmt in ("Test", "ODI", "T20"):
        ids = [r[0] for r in con.execute("SELECT match_id FROM matches WHERE format = ? ORDER BY match_id", [fmt]).fetchall()]
        for mid in rng.sample(ids, 12):
            a = build_match_analysis(mid, con)
            truth = {r[0]: r[1:] for r in con.execute(
                "SELECT i.innings_number, i.total_runs + i.penalty_runs_pre + i.penalty_runs_post, s.rules_team_wickets, s.legal_balls_bowled "
                "FROM innings i JOIN innings_state s USING (format, match_id, innings_number) WHERE match_id = ?", [mid]).fetchall()}
            for inn in a.innings:
                assert (inn.runs, inn.wickets, inn.legal_balls) == truth[inn.innings_number], (mid, inn.innings_number)
                assert sum(b.runs for b in inn.batting) + inn.extras.total == inn.runs, mid
                assert len(inn.fall_of_wickets) == inn.wickets, mid
                assert sum(b.wickets for b in inn.bowling) <= inn.wickets, mid
                assert sum(b.legal_balls for b in inn.bowling) == inn.legal_balls, mid
                core = sum(o.runs for o in inn.overs_detail)
                assert sum(p.runs for p in inn.phases) == core == sum(p.runs for p in inn.partnerships), mid
                last = [t for t in a.timeline if t.innings == inn.innings_number]
                if last:
                    assert last[-1].wickets == inn.wickets and last[-1].overs == inn.overs, mid


def test_player_cards_never_include_the_match(con, perth):
    from ipl_intelligence.analytics.batting import get_batting_stats
    from ipl_intelligence.analytics.filters import AnalyticsFilters
    from ipl_intelligence.matchcentre.context import player_cards

    cards = player_cards(perth, con)
    elgar = next(c for c in cards.values() if c.name == "D Elgar")
    assert elgar.as_of == "2016-11-02"
    including = get_batting_stats(AnalyticsFilters(player_id=elgar.player_id, match_format="Test", date_to="2016-11-07"), connection=con)
    assert including.matches == elgar.batting.matches + 1
    assert including.runs == elgar.batting.runs + 127 + 12  # 12 and 127 in this Test
    assert elgar.bowling is not None and elgar.bowling.best_bowling


def test_venue_profile_counts_only_earlier_matches(con, perth):
    from ipl_intelligence.matchcentre.context import venue_profile

    v = venue_profile(perth, con)
    expected = con.execute("SELECT count(*) FROM matches WHERE venue_id = ? AND format = 'Test' AND gender = 'male' AND start_date < '2016-11-03'",
                           [perth.header.venue_id]).fetchone()[0]
    assert v.matches_before == expected and v.draws is not None and v.chasing_wins is None


def test_projections_use_only_earlier_matches(con):
    from ipl_intelligence.matchcentre.analysis import build_match_analysis
    from ipl_intelligence.matchcentre.comparables import chase_comparables, timeline_projections

    a = build_match_analysis("1022353", con)
    projections = timeline_projections(a, con)
    assert projections and {p.kind for p in projections} == {"chase"}  # DLS match: no first-innings total projection
    for p in projections:
        assert p.comparables >= 30 and p.won + p.lost + p.tied_or_drawn == p.comparables
        assert p.win_low <= p.win_rate <= p.win_high
    first_ever = con.execute("SELECT min(start_date) FROM matches WHERE format = 'ODI'").fetchone()[0]
    assert chase_comparables(con, "ODI", "male", first_ever, 100, 120, 7) is None  # nothing earlier to compare with


def test_feed_and_store(con, tmp_path):
    from ipl_intelligence.matchcentre.service import feed, full_analysis, load_stored

    f = feed(con, days=7, store=tmp_path)
    assert f.total_matches > 0 and f.days and all(d.matches for d in f.days)
    dates = [d.date for d in f.days]
    assert dates == sorted(dates, reverse=True) and dates[0] == f.latest_date
    m = f.days[0].matches[0]
    assert m.analysed is False and all(i.worm for i in m.innings if not i.is_super_over and i.overs != "0.0")
    a = full_analysis(m.match_id, con, store=tmp_path)
    assert load_stored(m.match_id, tmp_path) == a
    assert a.players and a.venue is not None and any("Cricsheet" in n for n in a.notes)


def test_backtest_reports_calibration(con):
    from ipl_intelligence.matchcentre.comparables import backtest

    out = backtest(con, "T20", "male", since="2025-01-01", limit=6)
    assert out["matches"] == 6 and 0 <= out["base_rate"] <= 1
    assert out["chase"]["points"] > 0 and 0 <= out["chase"]["brier"] <= 1
