"""Phase 15 Player DNA against the real IPL dataset. Every DNA value is cross-checked
against an INDEPENDENT call to the existing per-player analytics (`get_batting_stats`
/ `get_bowling_stats`), so the population path (leaderboard rows) can't drift from
the per-player path."""

import time
from pathlib import Path

import duckdb
import pytest

from ipl_intelligence.analytics.batting import get_batting_stats
from ipl_intelligence.analytics.bowling import get_bowling_stats
from ipl_intelligence.analytics.filters import AnalyticsFilters
from ipl_intelligence.dna.features import MIN_BALLS, population
from ipl_intelligence.dna.service import DnaError, compare_dna, dna_report, player_dna
from ipl_intelligence.dna.similarity import compare_vectors

DB_PATH = Path("data/processed/ipl.duckdb")
KOHLI, ROHIT, BUMRAH, MALINGA = "ba607b88", "740742ef", "462411b3", "a12e1d51"

pytestmark = pytest.mark.skipif(
    not DB_PATH.exists()
    or not duckdb.connect(str(DB_PATH), read_only=True).execute(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = 'deliveries_resolved'"
    ).fetchone()[0],
    reason="Real processed + analytics-built dataset not present locally.",
)


@pytest.fixture(scope="module")
def con():
    connection = duckdb.connect(str(DB_PATH), read_only=True)
    yield connection
    connection.close()


def _dims(dna):
    return {d.key: d for d in dna.dimensions}


def test_batting_dna_matches_the_per_player_analytics(con):
    dna = player_dna(KOHLI, "batting", con)
    d = _dims(dna)
    career = get_batting_stats(AnalyticsFilters(player_id=KOHLI), connection=con)
    death = get_batting_stats(AnalyticsFilters(player_id=KOHLI, phase="death"), connection=con)
    pp = get_batting_stats(AnalyticsFilters(player_id=KOHLI, phase="powerplay"), connection=con)
    assert dna.eligible and dna.sample == career.balls_faced == 6926
    assert d["strike_rate"].value == pytest.approx(career.strike_rate)
    assert d["average"].value == pytest.approx(career.average)
    assert d["boundary_percentage"].value == pytest.approx((career.fours + career.sixes) / career.balls_faced * 100)
    assert d["six_share"].value == pytest.approx(career.sixes / (career.fours + career.sixes) * 100)
    assert d["conversion_rate"].value == pytest.approx((career.fifties + career.hundreds) / career.thirties_plus * 100)
    assert d["death_strike_rate"].value == pytest.approx(death.strike_rate)
    assert d["powerplay_share"].value == pytest.approx(pp.balls_faced / career.balls_faced * 100)
    assert d["death_share"].value == pytest.approx(death.balls_faced / career.balls_faced * 100)


def test_bowling_dna_matches_the_per_player_analytics(con):
    dna = player_dna(BUMRAH, "bowling", con)
    d = _dims(dna)
    career = get_bowling_stats(AnalyticsFilters(player_id=BUMRAH), connection=con)
    death = get_bowling_stats(AnalyticsFilters(player_id=BUMRAH, phase="death"), connection=con)
    assert dna.eligible and dna.sample == career.legal_balls
    assert d["economy"].value == pytest.approx(career.economy)
    assert d["strike_rate"].value == pytest.approx(career.strike_rate)
    assert d["boundary_percentage"].value == pytest.approx((career.fours_conceded + career.sixes_conceded) / career.legal_balls * 100)
    assert d["death_economy"].value == pytest.approx(death.economy)
    assert d["death_share"].value == pytest.approx(death.legal_balls / career.legal_balls * 100)


def test_populations_hold_only_players_over_the_sample_minimum(con):
    for role, attr in (("batting", "balls_faced"), ("bowling", "legal_balls")):
        pop = population(role, con)
        assert len(pop.eligible) >= 100
        assert all(getattr(pop.rows[p]["all"], attr) >= MIN_BALLS[role] for p in pop.eligible)
        assert any(getattr(r["all"], attr) < MIN_BALLS[role] for r in pop.rows.values())  # and some are excluded


def test_below_the_minimum_there_is_no_dna_and_no_similar_players(con):
    report = dna_report(BUMRAH, con)
    assert report.dna["batting"].eligible is False  # 86 balls faced
    assert "86" in report.dna["batting"].eligibility_reason
    assert "batting" not in report.similar
    assert report.primary_role == "bowling"


def test_percentiles_and_z_scores_are_bounded(con):
    for pid, role in ((KOHLI, "batting"), (BUMRAH, "bowling")):
        for d in player_dna(pid, role, con).dimensions:
            if d.percentile is not None:
                assert 0 <= d.percentile <= 100 and -3 <= d.z <= 3


def test_similarity_is_symmetric_and_role_bound(con):
    pop = population("batting", con)
    ab, ba = compare_vectors(pop, KOHLI, ROHIT), compare_vectors(pop, ROHIT, KOHLI)
    assert ab.similarity == pytest.approx(ba.similarity) and ab.typical_gap == pytest.approx(ba.typical_gap)
    # Bumrah has no batting DNA, so he is never in the batting population.
    assert BUMRAH not in pop.eligible
    with pytest.raises(DnaError):
        compare_dna(KOHLI, KOHLI, "batting", con)


def test_bumrah_is_most_like_malinga_and_every_match_is_explained(con):
    """Real-data example: two death-overs specialists."""
    report = dna_report(BUMRAH, con)
    similar = report.similar["bowling"]
    assert similar[0].display_name == "SL Malinga"
    assert [s.similarity for s in similar] == sorted((s.similarity for s in similar), reverse=True)
    top = similar[0]
    assert top.similarity > 0.8
    assert "death-over usage" in [t.label.lower() for t in top.shared_traits]
    bumrah, malinga = _dims(player_dna(BUMRAH, "bowling", con)), _dims(player_dna(MALINGA, "bowling", con))
    for t in top.shared_traits:
        assert t.value_a == pytest.approx(bumrah[t.key].value) and t.value_b == pytest.approx(malinga[t.key].value)
        assert f"{t.value_a:.2f}" in t.text and f"{t.value_b:.2f}" in t.text
    for s in similar:
        assert s.explanation and s.shared_dimensions >= 8 and s.player_id != BUMRAH


def test_comparison_names_what_differs(con):
    cmp = compare_dna(KOHLI, ROHIT, "batting", con)
    assert cmp.similarity is not None
    assert "batting average" in [d.label.lower() for d in cmp.similarity.differences]


def test_comparing_an_ineligible_role_explains_instead_of_scoring(con):
    cmp = compare_dna(BUMRAH, KOHLI, "batting", con)
    assert cmp.similarity is None and "500 balls faced" in cmp.note


def test_warm_report_is_fast(con):
    dna_report(KOHLI, con)  # warm
    start = time.perf_counter()
    dna_report(ROHIT, con)
    assert time.perf_counter() - start < 1.0
