"""Explainable similarity between two players' DNA of the SAME role.

    similarity = cosine(z_a, z_b) over the dimensions both players have
    typical_gap = sqrt(mean((z_a - z_b)^2)) over the same dimensions

`z` is each dimension standardized across the role's qualified population, so every
dimension counts equally and "similar" means "deviates from the average IPL
batter/bowler in the same directions". Cosine alone ignores magnitude (a mildly and an
extremely aggressive hitter point the same way), so `typical_gap` is always reported
beside it. Every result also names the dimensions that drive it (per-dimension
contributions to the cosine) and those that differ most -- a score is never shown
without its reasons. See docs/ANALYTICS_SPEC.md "Phase 15: Player DNA".
"""

from __future__ import annotations

import math

from ipl_intelligence.dna.features import DimensionSpec, Population
from ipl_intelligence.dna.model import DimensionContrast, SimilarPlayer

MIN_SHARED_FRACTION = 0.75
"""Two players are only compared when they share at least this fraction of the role's
dimensions (a phase dimension is missing below its minimum sample)."""
TRAIT_MIN_Z = 0.5
GAP_MIN_Z = 1.0
ROLE_NOUN = {"batting": "batters", "bowling": "bowlers"}


def fmt(value: float | None) -> str:
    """Every DNA dimension is a rate or a percentage: 2 decimals (CLAUDE.md rule 20)."""
    return "—" if value is None else f"{value:.2f}"


def _contrast(spec: DimensionSpec, pop: Population, a: str, b: str, za: float, zb: float, norm: float, names: tuple[str, str]) -> DimensionContrast:
    va, vb = pop.values[a][spec.key], pop.values[b][spec.key]
    st = pop.stats[spec.key]
    return DimensionContrast(
        key=spec.key, label=spec.label, unit=spec.unit, value_a=va, value_b=vb,
        percentile_a=st.percentile(va), percentile_b=st.percentile(vb), population_median=st.median,
        z_gap=abs(za - zb), contribution=(za * zb) / norm if norm else 0.0,
        text=f"{spec.label}: {names[0]} {fmt(va)} vs {names[1]} {fmt(vb)} {spec.unit} "
             f"(qualified {ROLE_NOUN[pop.role]}' median {fmt(st.median)}).",
    )


def compare_vectors(pop: Population, a: str, b: str) -> SimilarPlayer | None:
    """None when the two don't share enough dimensions to be compared honestly."""
    za, zb = pop.z_vector(a), pop.z_vector(b)
    shared = [spec for spec in pop.dimensions if spec.key in za and spec.key in zb]
    total = len(pop.dimensions)
    if len(shared) < math.ceil(MIN_SHARED_FRACTION * total):
        return None
    va = [za[s.key] for s in shared]
    vb = [zb[s.key] for s in shared]
    na, nb = math.sqrt(sum(x * x for x in va)), math.sqrt(sum(x * x for x in vb))
    norm = na * nb
    cosine = sum(x * y for x, y in zip(va, vb)) / norm if norm else 0.0
    gap = math.sqrt(sum((x - y) ** 2 for x, y in zip(va, vb)) / len(shared))

    names = (pop.rows[a]["all"].display_name, pop.rows[b]["all"].display_name)
    contrasts = [_contrast(s, pop, a, b, za[s.key], zb[s.key], norm, names) for s in shared]
    zs = {s.key: (za[s.key], zb[s.key]) for s in shared}
    traits = sorted(
        (c for c in contrasts if zs[c.key][0] * zs[c.key][1] > 0 and min(abs(zs[c.key][0]), abs(zs[c.key][1])) >= TRAIT_MIN_Z),
        key=lambda c: c.contribution, reverse=True,
    )[:3]
    differences = sorted((c for c in contrasts if c.z_gap >= GAP_MIN_Z), key=lambda c: c.z_gap, reverse=True)[:2]

    return SimilarPlayer(
        player_id=b, display_name=names[1], role=pop.role, similarity=round(cosine, 4), typical_gap=round(gap, 4),
        shared_dimensions=len(shared), total_dimensions=total, shared_traits=traits, differences=differences,
        explanation=_explain(pop, names, cosine, gap, traits, differences, na / math.sqrt(len(shared))),
    )


def _explain(pop: Population, names: tuple[str, str], cosine: float, gap: float, traits, differences, rms_a: float) -> str:
    noun = ROLE_NOUN[pop.role]
    parts = []
    if traits:
        parts.append(f"Both sit on the same side of the qualified {noun}' average on " + ", ".join(t.label.lower() for t in traits) + ".")
    else:
        parts.append(f"No single dimension puts both clearly away from the qualified {noun}' average in the same direction.")
    if differences:
        parts.append("They differ most on " + " and ".join(d.label.lower() for d in differences) + ".")
    parts.append(f"Typical gap per dimension: {gap:.2f} standard deviations.")
    if rms_a < 0.5:
        parts.append(f"{names[0]} is close to the qualified average on most dimensions, so matches are less distinctive.")
    return " ".join(parts)


def most_similar(pop: Population, player_id: str, limit: int = 5) -> list[SimilarPlayer]:
    """The `limit` most similar ELIGIBLE players of the same role, by cosine, ties
    broken by the smaller typical gap. Empty for an ineligible player."""
    if player_id not in pop.eligible:
        return []
    results = [r for other in pop.eligible if other != player_id and (r := compare_vectors(pop, player_id, other)) is not None]
    results.sort(key=lambda r: (-r.similarity, r.typical_gap, r.display_name))
    return results[:limit]
