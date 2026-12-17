"""Unit tests for Phase 15 Player DNA mechanics on hand-built data with known answers
(real-data behavior: tests/golden/test_dna_reference.py)."""

import math

import pytest

from ipl_intelligence.analytics.models import BattingStats
from ipl_intelligence.dna.features import (
    BATTING_DIMENSIONS,
    MIN_PHASE_BALLS,
    DimensionStats,
    Population,
    build_population,
)
from ipl_intelligence.dna.service import compact_for_ai, player_dna
from ipl_intelligence.dna.similarity import compare_vectors, most_similar


def bat(pid="p", balls=600, runs=780, fours=60, sixes=30, innings=30, thirties=10, fifties=3, hundreds=1, dots=200, sr=None, avg=30.0):
    return BattingStats(
        player_id=pid, display_name=pid.upper(), matches=innings, innings=innings, not_outs=2, runs=runs, balls_faced=balls,
        highest_score=100, highest_score_is_not_out=False, average=avg, average_undefined_reason=None,
        strike_rate=sr if sr is not None else (runs / balls * 100 if balls else None), strike_rate_undefined_reason=None,
        fours=fours, sixes=sixes, dot_balls=dots, dot_ball_percentage=dots / balls * 100 if balls else None,
        thirties_plus=thirties, fifties=fifties, hundreds=hundreds,
    )


SPECS = {s.key: s for s in BATTING_DIMENSIONS}


def rows(all_row, **phases):
    return {"all": all_row, "powerplay": phases.get("powerplay"), "middle": phases.get("middle"), "death": phases.get("death")}


# ---------------------------------------------------------------------------
# Feature formulas
# ---------------------------------------------------------------------------


def test_scoring_dimensions_are_ratios_of_the_analytics_row():
    r = rows(bat(balls=600, runs=780, fours=60, sixes=30))
    assert SPECS["strike_rate"].compute(r) == pytest.approx(130.0)
    assert SPECS["boundary_percentage"].compute(r) == pytest.approx(90 / 600 * 100)
    assert SPECS["six_share"].compute(r) == pytest.approx(30 / 90 * 100)


def test_conversion_is_fifties_over_thirty_plus_and_undefined_without_starts():
    assert SPECS["conversion_rate"].compute(rows(bat(thirties=10, fifties=3, hundreds=1))) == pytest.approx(40.0)
    assert SPECS["conversion_rate"].compute(rows(bat(thirties=0, fifties=0, hundreds=0))) is None


def test_phase_rate_needs_the_phase_minimum_sample():
    enough = bat(balls=MIN_PHASE_BALLS, runs=90)
    too_few = bat(balls=MIN_PHASE_BALLS - 1, runs=90)
    assert SPECS["death_strike_rate"].compute(rows(bat(), death=enough)) == pytest.approx(150.0)
    assert SPECS["death_strike_rate"].compute(rows(bat(), death=too_few)) is None
    assert SPECS["death_strike_rate"].compute(rows(bat())) is None  # never batted at the death


def test_usage_share_is_phase_balls_over_all_balls():
    r = rows(bat(balls=600), powerplay=bat(balls=300), death=bat(balls=60))
    assert SPECS["powerplay_share"].compute(r) == pytest.approx(50.0)
    assert SPECS["death_share"].compute(r) == pytest.approx(10.0)
    assert SPECS["death_share"].compute(rows(bat(balls=600))) == pytest.approx(0.0)


# ---------------------------------------------------------------------------
# Normalization
# ---------------------------------------------------------------------------


def test_percentile_counts_lower_values_and_half_the_ties():
    st = DimensionStats(mean=2.5, std=1.118, median=2.5, sorted_values=[1.0, 2.0, 3.0, 4.0])
    assert st.percentile(1.0) == pytest.approx(12.5)
    assert st.percentile(4.0) == pytest.approx(87.5)
    assert st.percentile(2.5) == pytest.approx(50.0)


def test_z_is_clipped_and_zero_for_a_constant_dimension():
    st = DimensionStats(mean=0.0, std=1.0, median=0.0, sorted_values=[-1.0, 1.0])
    assert st.z(10.0) == 3.0 and st.z(-10.0) == -3.0 and st.z(0.5) == pytest.approx(0.5)
    assert DimensionStats(mean=5, std=0, median=5, sorted_values=[5, 5]).z(5) == 0.0


# ---------------------------------------------------------------------------
# Similarity (hand-built population with exact z-scores)
# ---------------------------------------------------------------------------


def _population(vectors: dict[str, list[float | None]]) -> Population:
    """A population whose every dimension has mean 0 / std 1, so value == z."""
    specs = BATTING_DIMENSIONS
    pop = Population(role="batting", rows={pid: rows(bat(pid)) for pid in vectors})
    for pid, vec in vectors.items():
        pop.values[pid] = {s.key: v for s, v in zip(specs, vec)}
        pop.eligible.add(pid)
    for s in specs:
        pop.stats[s.key] = DimensionStats(mean=0.0, std=1.0, median=0.0, sorted_values=[-1.0, 0.0, 1.0])
    return pop


N = len(BATTING_DIMENSIONS)


def test_identical_and_opposite_profiles():
    base = [1.0, -1.0, 2.0] + [0.5] * (N - 3)
    pop = _population({"a": base, "b": base, "c": [-x for x in base]})
    assert compare_vectors(pop, "a", "b").similarity == pytest.approx(1.0)
    assert compare_vectors(pop, "a", "b").typical_gap == pytest.approx(0.0)
    assert compare_vectors(pop, "a", "c").similarity == pytest.approx(-1.0)


def test_cosine_is_computed_over_shared_dimensions_only():
    a = [1.0] * N
    b = [1.0] * (N - 2) + [None, None]  # two phase-style dimensions missing
    pop = _population({"a": a, "b": b})
    r = compare_vectors(pop, "a", "b")
    assert r.shared_dimensions == N - 2 and r.similarity == pytest.approx(1.0)


def test_too_few_shared_dimensions_is_not_compared():
    a = [1.0] * N
    b = [1.0] * 3 + [None] * (N - 3)
    assert compare_vectors(_population({"a": a, "b": b}), "a", "b") is None


def test_explanation_names_the_driving_and_the_differing_dimensions():
    a = [2.0, 2.0, 0.1] + [0.0] * (N - 3)
    b = [2.0, 1.5, 2.5] + [0.0] * (N - 3)
    r = compare_vectors(_population({"a": a, "b": b}), "a", "b")
    keys = [t.key for t in r.shared_traits]
    assert keys[0] == BATTING_DIMENSIONS[0].key  # 2.0 * 2.0 is the largest shared contribution
    assert BATTING_DIMENSIONS[2].key not in keys  # a is ~average there: not a SHARED trait
    assert r.differences[0].key == BATTING_DIMENSIONS[2].key  # the 2.4 sd gap
    # Every contrast carries both players' actual values, in words.
    t = r.shared_traits[0]
    assert "2.00" in t.text and "A " in t.text and "B " in t.text
    assert r.explanation and "standard deviations" in r.explanation
    # Contributions sum to the cosine.
    contribs = {c.key: c.contribution for c in r.shared_traits + r.differences}
    assert contribs[BATTING_DIMENSIONS[0].key] == pytest.approx(4.0 / (math.sqrt(8.01) * math.sqrt(12.5)))


def test_most_similar_ranks_by_similarity_and_excludes_self_and_ineligible():
    base = [1.0, 1.0, 1.0] + [0.2] * (N - 3)
    pop = _population({"a": base, "b": [1.0, 1.0, 0.8] + [0.2] * (N - 3), "c": [-1.0, 0.5, 1.0] + [0.2] * (N - 3), "d": base})
    pop.eligible.discard("d")
    result = most_similar(pop, "a", limit=5)
    assert [r.player_id for r in result] == ["b", "c"]
    assert result[0].similarity >= result[1].similarity
    assert most_similar(pop, "d") == []  # an ineligible player has no similar-player list


# ---------------------------------------------------------------------------
# Sample-size safeguards (synthetic database: every player is far below 500 balls)
# ---------------------------------------------------------------------------


def test_small_samples_get_no_dna_and_say_why(synthetic_analytics_db):
    pop = build_population("batting", synthetic_analytics_db)
    assert pop.rows and not pop.eligible
    dna = player_dna(next(iter(pop.rows)), "batting", synthetic_analytics_db)
    assert dna.eligible is False
    assert "500 balls faced" in dna.eligibility_reason
    assert all(d.percentile is None and d.z is None for d in dna.dimensions)
    assert dna.traits == []


def test_ai_view_rounds_every_number_to_two_decimals(synthetic_analytics_db):
    from ipl_intelligence.dna.service import dna_report

    pid = next(iter(build_population("batting", synthetic_analytics_db).rows))
    view = compact_for_ai(dna_report(pid, synthetic_analytics_db))
    for dim in view["dna"]["batting"]["dimensions"]:
        if dim["value"] is not None:
            assert round(dim["value"], 2) == dim["value"]
