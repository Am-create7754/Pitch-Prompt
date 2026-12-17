"""Player DNA entry points used by the API, the agent and the AI tool."""

from __future__ import annotations

import duckdb

from ipl_intelligence.dna.features import MIN_BALLS, MIN_PHASE_BALLS, population
from ipl_intelligence.dna.model import DnaComparison, DnaDimension, DnaReport, PlayerDNA
from ipl_intelligence.dna.similarity import MIN_SHARED_FRACTION, ROLE_NOUN, compare_vectors, fmt, most_similar

ROLES = ("batting", "bowling")
TRAIT_Z = 1.0

METHOD = [
    "Built from the same batting/bowling statistics as the rest of the app (all IPL matches, Super Overs excluded), overall and per phase.",
    f"A DNA needs at least {MIN_BALLS['batting']} balls faced (batting) or {MIN_BALLS['bowling']} legal balls bowled (bowling); "
    f"a phase dimension needs at least {MIN_PHASE_BALLS} balls in that phase.",
    "Percentile = share of qualified players of the same role with a lower value. It places a value in the distribution; it is not a rating.",
    "Similarity = cosine of the two players' standardized dimension vectors (each dimension as standard deviations from the qualified average), "
    f"over the dimensions both have (at least {int(MIN_SHARED_FRACTION * 100)}% of them). 1 = same shape of profile, 0 = unrelated, −1 = opposite.",
    "Typical gap = root-mean-square difference of those standardized values: how far apart the actual numbers are.",
    "Batters are only compared with batters and bowlers with bowlers.",
]


class DnaError(Exception):
    pass


def player_dna(player_id: str, role: str, connection: duckdb.DuckDBPyConnection) -> PlayerDNA | None:
    """The player's DNA for `role`, or None if they have no record in that role."""
    pop = population(role, connection)
    rows = pop.rows.get(player_id)
    if rows is None:
        return None
    sample = pop.sample(player_id)
    eligible = player_id in pop.eligible
    unit = "balls faced" if role == "batting" else "legal balls bowled"
    dims = []
    for spec in pop.dimensions:
        value = pop.values[player_id][spec.key]
        st = pop.stats.get(spec.key)
        spec_sample = spec.sample(rows) if spec.minimum_sample else sample
        missing = None
        if value is None:
            missing = (f"only {spec_sample} balls in this phase (needs {spec.minimum_sample})" if spec.minimum_sample and spec_sample < spec.minimum_sample
                       else "undefined for this player (e.g. no dismissals / wickets)")
        dims.append(DnaDimension(
            key=spec.key, label=spec.label, group=spec.group, unit=spec.unit, definition=spec.definition,
            value=value, sample=spec_sample, minimum_sample=spec.minimum_sample or MIN_BALLS[role],
            percentile=st.percentile(value) if (eligible and st and value is not None) else None,
            z=st.z(value) if (eligible and st and value is not None) else None,
            population_median=st.median if st else None, missing_reason=missing,
        ))
    dna = PlayerDNA(
        player_id=player_id, display_name=rows["all"].display_name, role=role, eligible=eligible,
        eligibility_reason=None if eligible else f"Needs at least {MIN_BALLS[role]} {unit} for a DNA profile; has {sample}.",
        sample=sample, minimum_sample=MIN_BALLS[role], matches=rows["all"].matches, population_size=len(pop.eligible),
        dimensions=dims,
    )
    specs = {s.key: s for s in pop.dimensions}
    for d in dna.dimensions:
        if d.percentile is not None:
            d.standing = standing(specs[d.key], d.percentile)
    dna.traits = _traits(dna, pop)
    return dna


def standing(spec, percentile: float) -> str:
    if percentile >= 50:
        return f"{spec.higher_word} than {percentile:.0f}%"
    return f"{spec.lower_word} than {100 - percentile:.0f}%"


def _traits(dna: PlayerDNA, pop) -> list[str]:
    """The most distinctive dimensions (|z| >= 1), in words, strongest first."""
    if not dna.eligible:
        return []
    noun = ROLE_NOUN[dna.role]
    return [
        f"{d.label} {fmt(d.value)} {d.unit} — {d.standing} of qualified {noun} (median {fmt(d.population_median)})."
        for d in sorted((d for d in dna.dimensions if d.z is not None and abs(d.z) >= TRAIT_Z), key=lambda d: -abs(d.z))[:4]
    ]


def primary_role(batting: PlayerDNA | None, bowling: PlayerDNA | None) -> str | None:
    faced = batting.sample if batting else 0
    bowled = bowling.sample if bowling else 0
    if faced == 0 and bowled == 0:
        return None
    if bowled >= 2 * faced:
        return "bowling"
    if faced >= 2 * bowled:
        return "batting"
    return None


def dna_report(player_id: str, connection: duckdb.DuckDBPyConnection, limit: int = 5) -> DnaReport:
    dna = {role: d for role in ROLES if (d := player_dna(player_id, role, connection)) is not None}
    if not dna:
        raise DnaError("This player has no batting or bowling record in the dataset.")
    similar = {role: most_similar(population(role, connection), player_id, limit) for role, d in dna.items() if d.eligible}
    from ipl_intelligence.dna.archetypes import membership

    archetypes = {role: m for role, d in dna.items() if d.eligible and (m := membership(player_id, role, connection)) is not None}
    any_dna = next(iter(dna.values()))
    return DnaReport(
        player_id=player_id, display_name=any_dna.display_name,
        primary_role=primary_role(dna.get("batting"), dna.get("bowling")), dna=dna, similar=similar, archetypes=archetypes, method=METHOD,
    )


ARCHETYPE_METHOD = [
    "Players: everyone with a Player DNA for the role (500+ balls). Each is their standardized DNA vector; a missing phase dimension counts as average.",
    "Clusters: k-means (k-means++ start, fixed seed, 12 restarts) for k = 4 to 8; k is the one with the highest mean silhouette, "
    "among splits whose smallest cluster has at least 4% of players.",
    "Names are generated, not assigned: each cluster centre is summarized as factor scores (batting: scoring tempo, six-hitting power, "
    "consistency, top- and late-order usage; bowling: control, wicket threat, new-ball and death usage), and one fixed rule turns the "
    "usage factors into a noun and the strongest style factor into an adjective.",
    "Silhouette scores around 0.2 mean the archetypes are real tendencies with overlapping edges, not hard types — "
    "which is why each player's fit (clear, or between two archetypes) is shown.",
]


def archetype_catalog(role: str, connection: duckdb.DuckDBPyConnection):
    from ipl_intelligence.dna.archetypes import archetype_model
    from ipl_intelligence.dna.model import ArchetypeCatalog

    model = archetype_model(role, connection)
    if model is None:
        raise DnaError(f"Too few qualified {ROLE_NOUN[role]} in this dataset to discover archetypes.")
    return ArchetypeCatalog(
        role=role, k=model.k, silhouette_by_k=model.silhouette_by_k, population_size=len(model.player_ids),
        archetypes=model.archetypes, method=ARCHETYPE_METHOD,
    )


def compare_dna(a_id: str, b_id: str, role: str, connection: duckdb.DuckDBPyConnection) -> DnaComparison:
    if a_id == b_id:
        raise DnaError("Pick two different players to compare.")
    a, b = player_dna(a_id, role, connection), player_dna(b_id, role, connection)
    missing = [x for x, d in ((a_id, a), (b_id, b)) if d is None]
    if missing:
        raise DnaError(f"No {role} record for one of the players, so their {role} DNA can't be compared.")
    note = None
    sim = None
    if a.eligible and b.eligible:
        sim = compare_vectors(population(role, connection), a_id, b_id)
        if sim is None:
            note = "These two don't share enough measured dimensions (phase samples) to compare honestly."
    else:
        note = " ".join(d.eligibility_reason for d in (a, b) if not d.eligible and d.eligibility_reason)
    return DnaComparison(role=role, a=a, b=b, similarity=sim, note=note)


def _r(v):
    return None if v is None else round(v, 2)


def compact_for_ai(result: DnaReport | DnaComparison) -> dict:
    """What the AI tool sees: every number already rounded to 2 decimals (so a figure
    the model repeats can be matched against this evidence by the grounding check),
    plus the deterministic trait/explanation sentences it may paraphrase."""

    def dna_view(d: PlayerDNA) -> dict:
        return {
            "player": d.display_name, "role": d.role, "eligible": d.eligible, "eligibility_reason": d.eligibility_reason,
            "sample_balls": d.sample, "qualified_population": d.population_size, "traits": d.traits,
            "dimensions": [
                {"dimension": x.label, "value": _r(x.value), "unit": x.unit, "percentile": None if x.percentile is None else round(x.percentile),
                 "qualified_median": _r(x.population_median), "missing_reason": x.missing_reason}
                for x in d.dimensions
            ],
        }

    def sim_view(s) -> dict:
        return {
            "player": s.display_name, "similarity": _r(s.similarity), "typical_gap_sd": _r(s.typical_gap),
            "shared_dimensions": s.shared_dimensions, "explanation": s.explanation,
            "shared_traits": [t.text for t in s.shared_traits], "differences": [d.text for d in s.differences],
        }

    from ipl_intelligence.dna.model import ArchetypeCatalog, StrongerSearch, WeaknessReport

    def finding_view(f) -> dict:
        return {"kind": f.kind, "area": f.area, "title": f.title, "player_value": _r(f.player_value), "unit": f.unit,
                "reference_value": _r(f.reference_value), "reference": f.reference_label, "sample": f.sample, "sample_unit": f.sample_unit,
                "adjusted_p": None if f.p_value is None else round(f.p_value, 4), "strength": f.strength, "evidence": f.evidence}

    def archetype_view(a) -> dict:
        return {"name": a.name, "size": a.size, "factors": {f.label: _r(f.score) for f in a.factors},
                "defining": [{"dimension": x.label, "members_mean": _r(x.members_mean), "qualified_median": _r(x.population_median)}
                             for x in a.defining_features],
                "exemplars": [e["display_name"] for e in a.exemplars]}

    if isinstance(result, list) and all(isinstance(c, ArchetypeCatalog) for c in result):
        return {"catalogs": [{"role": c.role, "k": c.k, "archetypes": [archetype_view(a) for a in c.archetypes], "method": c.method} for c in result]}
    if isinstance(result, WeaknessReport):
        return {"player": result.display_name, "role": result.role, "eligible": result.eligible, "eligibility_reason": result.eligibility_reason,
                "archetype": None if result.archetype is None else {**archetype_view(result.archetype.archetype), "fit": result.archetype.fit_text},
                "weaknesses": [finding_view(f) for f in result.weaknesses], "strengths": [finding_view(f) for f in result.strengths],
                "checked": result.checked, "method": result.method}
    if isinstance(result, StrongerSearch):
        return {"player": result.display_name, "role": result.role, "target": result.target_dimension_label,
                "player_value": _r(result.subject_value), "note": result.note,
                "candidates": [{"player": c.display_name, "similarity": _r(c.similarity), "value": _r(c.value), "explanation": c.explanation}
                               for c in result.candidates]}
    if isinstance(result, DnaComparison):
        return {"role": result.role, "a": dna_view(result.a), "b": dna_view(result.b),
                "similarity": sim_view(result.similarity) if result.similarity else None, "note": result.note, "method": METHOD}
    return {"player": result.display_name, "primary_role": result.primary_role,
            "dna": {role: dna_view(d) for role, d in result.dna.items()},
            "similar": {role: [sim_view(s) for s in sims] for role, sims in result.similar.items()}, "method": METHOD}


def render_report(report: DnaReport) -> str:
    """Plain-text form (CLI / `answer` field); the browser renders the structured report."""
    lines = [f"{report.display_name} — Player DNA"]
    for role, dna in report.dna.items():
        if not dna.eligible:
            lines.append(f"{role.title()}: {dna.eligibility_reason}")
            continue
        lines.append(f"{role.title()} DNA (vs {dna.population_size} qualified {ROLE_NOUN[role]}):")
        lines += [f"  - {t}" for t in dna.traits] or ["  - close to the qualified average on every dimension"]
        for s in report.similar.get(role, [])[:3]:
            lines.append(f"  Similar: {s.display_name} (similarity {s.similarity:.2f}, typical gap {s.typical_gap:.2f} sd) — {s.explanation}")
    return "\n".join(lines)


def render_comparison(cmp: DnaComparison) -> str:
    head = f"{cmp.a.display_name} vs {cmp.b.display_name} — {cmp.role} DNA"
    if cmp.similarity is None:
        return f"{head}\n{cmp.note or ''}".strip()
    s = cmp.similarity
    lines = [head, f"Similarity {s.similarity:.2f} (typical gap {s.typical_gap:.2f} sd over {s.shared_dimensions} dimensions). {s.explanation}"]
    lines += [f"  Shared: {t.text}" for t in s.shared_traits]
    lines += [f"  Differs: {d.text}" for d in s.differences]
    return "\n".join(lines)
