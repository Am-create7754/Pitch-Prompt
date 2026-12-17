"""Phase 16 mechanics with known answers (real data: tests/golden/test_archetypes_reference.py)."""

import math

import numpy as np
import pytest

from ipl_intelligence.analytics.models import BattingStats, Matchup
from ipl_intelligence.dna import weakness
from ipl_intelligence.dna.archetypes import _kmeans, _silhouette, build_model, name_for
from ipl_intelligence.dna.crossquery import dimension_for_area
from ipl_intelligence.dna.features import BATTING_DIMENSIONS, DimensionStats, Population, build_population
from ipl_intelligence.dna.weakness import _dismissal_findings, _profile_findings, poisson_upper_tail


# ---------------------------------------------------------------------------
# Clustering
# ---------------------------------------------------------------------------


def _blobs():
    rng = np.random.default_rng(0)
    centres = np.array([[5, 0, 0], [0, 5, 0], [0, 0, 5]], dtype=float)
    X = np.vstack([c + rng.normal(0, 0.3, size=(20, 3)) for c in centres])
    return X, np.repeat([0, 1, 2], 20)


def test_kmeans_recovers_well_separated_groups():
    X, truth = _blobs()
    _, C, labels = _kmeans(X, 3, np.random.default_rng(16))
    # Same partition up to label order.
    pairs = {(t, lab) for t, lab in zip(truth, labels)}
    assert len(pairs) == 3


def test_kmeans_is_deterministic_for_a_seed():
    X, _ = _blobs()
    a = _kmeans(X, 3, np.random.default_rng(16))[2]
    b = _kmeans(X, 3, np.random.default_rng(16))[2]
    assert (a == b).all()


def test_vectorized_silhouette_matches_the_definition():
    X, truth = _blobs()
    D = np.sqrt(((X[:, None] - X[None]) ** 2).sum(-1))
    brute = []
    for i in range(len(X)):
        same = [D[i, j] for j in range(len(X)) if truth[j] == truth[i] and j != i]
        a = sum(same) / len(same)
        b = min(np.mean([D[i, j] for j in range(len(X)) if truth[j] == c]) for c in range(3) if c != truth[i])
        brute.append((b - a) / max(a, b))
    assert _silhouette(D, truth, 3) == pytest.approx(float(np.mean(brute)))
    assert _silhouette(D, truth, 3) > 0.8


def test_too_small_a_population_is_not_clustered(synthetic_analytics_db):
    assert build_model("batting", build_population("batting", synthetic_analytics_db)) is None


# ---------------------------------------------------------------------------
# The naming rule (a function of factor scores -- never a per-cluster label)
# ---------------------------------------------------------------------------


def bat(tempo=0.0, power=0.0, consistency=0.0, top=0.0, late=0.0):
    return {"tempo": tempo, "power": power, "consistency": consistency, "top_order": top, "late_order": late}


def bowl(control=0.0, threat=0.0, new=0.0, death=0.0):
    return {"control": control, "wicket_threat": threat, "new_ball": new, "death": death}


@pytest.mark.parametrize("factors,name", [
    (bat(tempo=1.1, top=1.6), "Explosive opener"),
    (bat(tempo=-0.5, consistency=-0.75, late=0.9), "Cameo finisher"),
    (bat(power=1.3, tempo=0.7, late=0.7), "Power-hitting finisher"),
    (bat(tempo=-0.7, consistency=-0.03, top=0.75), "Anchor (top order)"),
    (bat(tempo=-0.7, consistency=-0.6, top=0.75), "Steady opener"),  # slow AND failing is not an anchor
    (bat(), "Balanced middle-order batter"),
    (bowl(control=0.5, new=-1.0, death=-0.8), "Economical middle-overs bowler"),
    (bowl(threat=0.65, new=0.77, death=0.7), "Wicket-taking new-ball and death-overs bowler"),
    (bowl(control=-1.0), "Expensive all-phase bowler"),
])
def test_names_follow_the_documented_rule(factors, name):
    role = "batting" if "tempo" in factors else "bowling"
    assert name_for(role, factors) == name


# ---------------------------------------------------------------------------
# Weakness Hunter
# ---------------------------------------------------------------------------


def test_poisson_upper_tail_is_exact():
    assert poisson_upper_tail(3, 1.0) == pytest.approx(1 - math.exp(-1) * (1 + 1 + 0.5))
    assert poisson_upper_tail(0, 2.0) == 1.0


def _bat(pid, balls=600, **kw):
    base = dict(player_id=pid, display_name=pid.upper(), matches=30, innings=30, not_outs=2, runs=700, balls_faced=balls,
                highest_score=90, highest_score_is_not_out=False, average=25.0, average_undefined_reason=None, strike_rate=700 / balls * 100,
                strike_rate_undefined_reason=None, fours=50, sixes=20, dot_balls=200, dot_ball_percentage=33.0,
                thirties_plus=8, fifties=2, hundreds=0)
    base.update(kw)
    return BattingStats(**base)


def _population(values: dict[str, dict], death_balls: dict[str, int]):
    pop = Population(role="batting", rows={})
    for pid, vals in values.items():
        pop.rows[pid] = {"all": _bat(pid), "powerplay": None, "middle": None, "death": _bat(pid, balls=death_balls.get(pid, 200))}
        pop.values[pid] = {s.key: vals.get(s.key) for s in BATTING_DIMENSIONS}
        pop.eligible.add(pid)
    for s in BATTING_DIMENSIONS:
        vals = sorted(v[s.key] for v in values.values() if v.get(s.key) is not None)
        if len(vals) >= 2:
            pop.stats[s.key] = DimensionStats(mean=float(np.mean(vals)), std=float(np.std(vals)), median=float(np.median(vals)), sorted_values=vals)
    return pop


def test_phase_findings_need_the_phase_minimum_even_when_extreme():
    values = {f"p{i}": {"death_strike_rate": 150.0 + i} for i in range(20)}
    values["weak"] = {"death_strike_rate": 90.0}
    values["weak_small"] = {"death_strike_rate": 80.0}
    pop = _population(values, {"weak": 400, "weak_small": weakness.PHASE_WEAKNESS_MIN_BALLS - 1})
    weak, _, _ = _profile_findings("weak", "batting", pop)
    assert [f.dimension_key for f in weak] == ["death_strike_rate"] and weak[0].strength == "strong"
    assert _profile_findings("weak_small", "batting", pop)[0] == []  # bottom of the list, but too few balls


def test_style_dimensions_are_never_strengths_or_weaknesses():
    values = {f"p{i}": {"six_share": 20.0 + i} for i in range(20)}
    values["x"] = {"six_share": 99.0}
    pop = _population(values, {})
    weak, strong, checked = _profile_findings("x", "batting", pop)
    assert weak == [] and strong == [] and checked == 0


def test_dismissal_type_needs_a_significant_excess_after_correction():
    pop = Population(role="batting", rows={}, eligible={f"p{i}" for i in range(50)})
    counts = {f"p{i}": {"caught": 60, "bowled": 15, "lbw": 5, "run out": 5, "stumped": 5, "caught and bowled": 2} for i in range(50)}
    counts["x"] = {"caught": 30, "bowled": 40, "lbw": 5, "run out": 5, "stumped": 2}  # bowled 48.8% vs ~16%
    counts["y"] = {"caught": 55, "bowled": 20, "lbw": 5, "run out": 5, "stumped": 5}  # 22% -- within noise
    pop.eligible |= {"x", "y"}
    found, n = _dismissal_findings("x", pop, counts)
    assert n == 82 and [f.title for f in found] == ["Dismissed bowled"] and found[0].p_value < 0.001
    assert _dismissal_findings("y", pop, counts)[0] == []
    counts["z"] = {"bowled": 20}  # 100% bowled, but only 20 dismissals
    assert _dismissal_findings("z", pop, counts) == ([], 20)


def _matchup(bowler, balls, dismissals, sr=100.0):
    return Matchup(batter_id="b", batter_display_name="B", bowler_id=bowler, bowler_display_name=bowler, matches=5, innings=5,
                   runs=int(balls * sr / 100), balls=balls, strike_rate=sr, strike_rate_undefined_reason=None, dismissals=dismissals,
                   dot_balls=0, dot_ball_percentage=0.0, fours=0, sixes=0, boundary_runs=0, sample_size=balls)


def test_matchup_weakness_is_bonferroni_adjusted_across_every_bowler(monkeypatch):
    # 40 bowlers x 60 balls, 2 dismissals each (1 per 30 balls); one bowler: 10 in 60.
    rows = [_matchup(f"b{i}", 60, 2) for i in range(40)] + [_matchup("nemesis", 60, 10)]
    monkeypatch.setattr(weakness, "batter_vs_bowlers", lambda *a, **k: rows)
    found, n_rows, n_tested = weakness._batter_matchup_findings("b", None)
    assert n_tested == 41 and [f.title for f in found] == ["Against nemesis"]
    rate = 90 / (41 * 60)
    raw = poisson_upper_tail(10, 60 * rate)
    assert found[0].p_value == pytest.approx(min(1.0, raw * 41))
    # 6 in 60 would look striking alone, but across 41 bowlers it is within chance.
    monkeypatch.setattr(weakness, "batter_vs_bowlers", lambda *a, **k: rows[:-1] + [_matchup("nemesis", 60, 6)])
    assert weakness._batter_matchup_findings("b", None)[0] == []


@pytest.mark.parametrize("area,role,key", [
    ("the death overs", "batting", "death_strike_rate"),
    ("the powerplay", "bowling", "powerplay_economy"),
    ("boundaries", "batting", "boundary_percentage"),
    ("wicket-taking", "bowling", "strike_rate"),
    ("dot-ball rate", "bowling", "dot_ball_percentage"),
    ("pizza", "batting", None),
])
def test_area_words_map_to_dna_dimensions(area, role, key):
    assert dimension_for_area(area, role) == key
