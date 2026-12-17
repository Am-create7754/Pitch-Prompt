"""Phase 16 against the real IPL dataset: archetypes, the Weakness Hunter and the
cross-feature "similar but stronger" query."""

from pathlib import Path

import duckdb
import pytest

from ipl_intelligence.dna.archetypes import K_RANGE, MIN_CLUSTER_FRACTION, archetype_model, build_model, membership, name_for
from ipl_intelligence.dna.crossquery import MIN_GAIN_Z, POOL_SIZE, stronger_search
from ipl_intelligence.dna.features import population
from ipl_intelligence.dna.service import player_dna
from ipl_intelligence.dna.similarity import compare_vectors
from ipl_intelligence.dna.weakness import ALPHA, PHASE_WEAKNESS_MIN_BALLS, weakness_report

DB_PATH = Path("data/processed/ipl.duckdb")
KOHLI, DHONI, BUMRAH, HEAD = "ba607b88", "4a8a2e3b", "462411b3", "12b610c2"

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


# ---------------------------------------------------------------------------
# Archetypes
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("role", ["batting", "bowling"])
def test_archetype_model_is_deterministic_and_complete(con, role):
    model = archetype_model(role, con)
    again = build_model(role, population(role, con))
    assert (model.labels == again.labels).all() and model.k == again.k
    assert model.k in K_RANGE and model.k == max(model.silhouette_by_k, key=lambda k: (model.silhouette_by_k[k], -k))
    assert sorted(model.player_ids) == sorted(population(role, con).eligible)  # every qualified player, only them
    assert min(a.size for a in model.archetypes) >= MIN_CLUSTER_FRACTION * len(model.player_ids)
    assert sum(a.size for a in model.archetypes) == len(model.player_ids)


@pytest.mark.parametrize("role", ["batting", "bowling"])
def test_names_are_generated_from_the_measured_centres(con, role):
    """Re-running the naming rule on each archetype's factor scores reproduces its
    name: no archetype is labelled by hand."""
    model = archetype_model(role, con)
    names = [a.name for a in model.archetypes]
    assert len(set(names)) == len(names)
    for a in model.archetypes:
        factors = {f.key: f.score for f in a.factors}
        assert a.name in {name_for(role, factors, d) for d in (1, 2, 3)} or a.name.startswith(name_for(role, factors, 3))
        assert a.defining_features and all(abs(f.centre_z) >= 0.5 for f in a.defining_features)
        assert len(a.exemplars) == min(5, a.size)


def test_real_players_land_in_recognizable_archetypes(con):
    head = membership(HEAD, "batting", con)
    assert head is not None and "opener" in head.archetype.name.lower() and "explosive" in head.archetype.name.lower()
    assert "finisher" in membership(DHONI, "batting", con).archetype.name.lower()
    assert "death" in membership(BUMRAH, "bowling", con).archetype.name.lower()
    assert membership(BUMRAH, "batting", con) is None  # 86 balls faced: no batting DNA, so no archetype


def test_defining_features_are_the_members_actual_averages(con):
    model = archetype_model("batting", con)
    pop = population("batting", con)
    a = model.archetypes[0]
    members = [p for p, lab in zip(model.player_ids, model.labels) if lab == 0]
    f = a.defining_features[0]
    vals = [pop.values[p][f.key] for p in members if pop.values[p][f.key] is not None]
    assert f.members_mean == pytest.approx(sum(vals) / len(vals), abs=1e-3)


# ---------------------------------------------------------------------------
# Weakness Hunter
# ---------------------------------------------------------------------------


def test_dhoni_middle_overs_weakness_matches_his_dna(con):
    report = weakness_report(DHONI, "batting", con)
    middle = next(w for w in report.weaknesses if w.dimension_key == "middle_strike_rate")
    dim = next(d for d in player_dna(DHONI, "batting", con).dimensions if d.key == "middle_strike_rate")
    assert middle.player_value == pytest.approx(dim.value, abs=1e-3) and middle.strength == "strong"
    assert middle.sample >= PHASE_WEAKNESS_MIN_BALLS and middle.percentile <= 25
    assert f"{dim.value:.2f}" in middle.evidence


@pytest.mark.parametrize("pid,role", [(KOHLI, "batting"), (DHONI, "batting"), (BUMRAH, "bowling"), ("740742ef", "batting"), ("a12e1d51", "bowling")])
def test_every_reported_finding_clears_its_evidence_bar(con, pid, role):
    report = weakness_report(pid, role, con)
    assert report.eligible and report.checked
    for f in report.weaknesses + report.strengths:
        assert f.strength in ("strong", "moderate") and f.evidence
        if f.area == "phase":
            assert f.sample >= PHASE_WEAKNESS_MIN_BALLS
        if f.area == "dismissal":
            assert f.sample >= 30 and f.p_value < ALPHA
        if f.area == "matchup" and role == "batting":
            assert f.sample >= 30 and f.p_value < ALPHA
        if f.kind == "weakness" and f.area in ("phase", "profile"):
            assert f.percentile is not None


def test_many_comparisons_do_not_manufacture_weaknesses(con):
    """Kohli faced 300+ bowlers; single matchups that look striking alone (e.g. 6
    dismissals in 54 balls) don't survive the correction across all of them."""
    report = weakness_report(KOHLI, "batting", con)
    assert not [w for w in report.weaknesses if w.area == "matchup"]
    assert any("tested" in c for c in report.checked)


def test_small_samples_get_no_weakness_report(con):
    report = weakness_report(BUMRAH, "batting", con)
    assert report.eligible is False and "86" in report.eligibility_reason
    assert report.weaknesses == [] and report.strengths == []


# ---------------------------------------------------------------------------
# Cross-feature: similar but stronger
# ---------------------------------------------------------------------------


def test_similar_but_stronger_in_the_weakest_area(con):
    search = stronger_search(DHONI, "batting", con)
    assert search.target is not None and search.target.dimension_key == "middle_strike_rate"
    assert search.candidates and search.candidates[0].display_name == "DA Miller"
    pop = population("batting", con)
    pool = sorted((compare_vectors(pop, DHONI, o) for o in pop.eligible if o != DHONI), key=lambda r: -r.similarity)[:POOL_SIZE]
    pool_ids = {r.player_id for r in pool}
    for c in search.candidates:
        assert c.player_id in pool_ids and c.value > search.subject_value and c.gain_z >= MIN_GAIN_Z
    sims = [c.similarity for c in search.candidates]
    assert sims == sorted(sims, reverse=True)


def test_without_a_passing_weakness_the_lowest_ranked_area_is_used_and_said(con):
    search = stronger_search(KOHLI, "batting", con)
    assert search.target is None and "lowest-ranked" in search.note
    assert search.candidates and all(c.value > search.subject_value for c in search.candidates)


def test_a_named_area_overrides_the_weakest(con):
    search = stronger_search(BUMRAH, "bowling", con, "powerplay_economy")
    assert search.target_dimension_label == "Powerplay economy"
    assert all(c.value < search.subject_value for c in search.candidates)  # economy: lower is stronger
