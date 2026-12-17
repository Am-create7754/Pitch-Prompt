"""Phase 16 cross-feature query: "players similar to X but stronger in X's weakest
area" -- Phase 15 similarity + the Weakness Hunter, nothing new computed.

    target  = X's most severe weakness that is a DNA dimension (a matchup or dismissal
              type can't be compared across players); if none passes the weakness
              thresholds, X's LOWEST-ranked quality dimension -- and the result says so
    pool    = the POOL_SIZE players most similar to X (same role, Phase 15 cosine)
    result  = those better than X on the target by >= MIN_GAIN_Z standard deviations,
              most similar first
"""

from __future__ import annotations

import duckdb

from ipl_intelligence.dna.features import population
from ipl_intelligence.dna.model import Finding, StrongerCandidate, StrongerSearch
from ipl_intelligence.dna.similarity import compare_vectors, fmt
from ipl_intelligence.dna.weakness import PHASE_WEAKNESS_MIN_BALLS, weakness_report

POOL_SIZE = 25
MIN_GAIN_Z = 0.5
LIMIT = 5


def _lowest_ranked(player_id: str, pop) -> tuple[str, float] | None:
    """(dimension key, favourable percentile) of the player's weakest-ranked quality
    dimension with enough sample, or None."""
    best = None
    for spec in pop.dimensions:
        value = pop.values[player_id].get(spec.key)
        if spec.better is None or value is None or spec.key not in pop.stats:
            continue
        if spec.minimum_sample and spec.sample(pop.rows[player_id]) < PHASE_WEAKNESS_MIN_BALLS:
            continue
        pct = pop.stats[spec.key].percentile(value)
        favourable = pct if spec.better == "higher" else 100 - pct
        if best is None or favourable < best[1]:
            best = (spec.key, favourable)
    return best


def stronger_search(player_id: str, role: str, connection: duckdb.DuckDBPyConnection, dimension: str | None = None) -> StrongerSearch | None:
    """None if the player has no record in `role`. `dimension` overrides the target
    (e.g. "death_strike_rate" for "similar to X but better at the death")."""
    report = weakness_report(player_id, role, connection)
    if report is None:
        return None
    pop = population(role, connection)
    search = StrongerSearch(player_id=player_id, display_name=report.display_name, role=role, target=None)
    if not report.eligible:
        search.note = report.eligibility_reason
        return search
    specs = {s.key: s for s in pop.dimensions}

    target: Finding | None = None
    note = None
    if dimension is not None:
        if dimension not in specs or specs[dimension].better is None:
            search.note = "That area isn't a dimension with a better and worse direction in this role's DNA."
            return search
        key = dimension
        target = next((w for w in report.weaknesses if w.dimension_key == key), None)
    else:
        target = next((w for w in report.weaknesses if w.dimension_key), None)
        if target is not None:
            key = target.dimension_key
        else:
            lowest = _lowest_ranked(player_id, pop)
            if lowest is None:
                search.note = "No quality dimension has enough sample to search on."
                return search
            key = lowest[0]
            note = (f"No area passes the weakness thresholds for {report.display_name}, so this uses the lowest-ranked "
                    f"dimension of their game instead: {specs[key].label.lower()} (better than {lowest[1]:.0f}% of qualified players).")
    spec = specs[key]
    subject_value = pop.values[player_id][key]
    if subject_value is None:
        search.note = f"{report.display_name} has no value for {spec.label.lower()} (too few balls in that phase)."
        return search
    st = pop.stats[key]
    sign = 1 if spec.better == "higher" else -1

    pool = sorted(
        (r for other in pop.eligible if other != player_id and (r := compare_vectors(pop, player_id, other)) is not None),
        key=lambda r: (-r.similarity, r.typical_gap),
    )[:POOL_SIZE]
    candidates = []
    for sim in pool:
        value = pop.values[sim.player_id].get(key)
        if value is None:
            continue
        gain = sign * (st.z(value) - st.z(subject_value))
        if gain < MIN_GAIN_Z:
            continue
        candidates.append(StrongerCandidate(
            player_id=sim.player_id, display_name=sim.display_name, similarity=sim.similarity, typical_gap=sim.typical_gap,
            value=value, percentile=st.percentile(value), gain_z=round(gain, 3),
            explanation=f"Style similarity {sim.similarity:.2f} to {report.display_name}; {spec.label.lower()} {fmt(value)} vs "
                        f"{report.display_name}'s {fmt(subject_value)} {spec.unit} ({gain:.2f} standard deviations better).",
        ))
    search.target = target
    search.target_dimension_label = spec.label
    search.subject_value = subject_value
    search.candidates = candidates[:LIMIT]
    search.pool_size = len(pool)
    search.note = note if candidates else (note or "") + (" " if note else "") + (
        f"None of the {len(pool)} most similar players is clearly stronger on {spec.label.lower()}.")
    return search


_AREA_WORDS = {
    "batting": [
        (("strike rate", "scoring rate", "tempo", "scoring quickly", "scoring faster", "faster"), "strike_rate"),
        (("30+", "30+ score", "thirty"), "thirty_plus_rate"),
        (("average", "consistency", "consistent"), "average"),
        (("conversion", "converting", "starts", "big scores", "fifties", "hundreds"), "conversion_rate"),
        (("boundaries", "boundary", "sixes", "fours", "power", "hitting"), "boundary_percentage"),
        (("dot-ball", "dot ball", "dot balls", "dots", "rotating", "rotation", "singles"), "dot_ball_percentage"),
    ],
    "bowling": [
        (("economy", "economical", "control", "runs"), "economy"),
        (("wickets", "wicket-taking", "wicket taking", "strike rate", "striking"), "strike_rate"),
        (("average",), "average"),
        (("dot-ball", "dot ball", "dot balls", "dots", "pressure"), "dot_ball_percentage"),
        (("boundaries", "boundary", "sixes", "fours"), "boundary_percentage"),
    ],
}


def dimension_for_area(area: str, role: str) -> str | None:
    """Maps "the death overs" / "boundaries" / "wicket-taking" to a DNA dimension key
    for `role`: a phase (Phase 14's phase vocabulary) means that phase's strike rate
    (batting) or economy (bowling); otherwise the first matching area word. None when
    nothing maps -- the caller then says so rather than guessing."""
    from ipl_intelligence.understanding.lexicon import PHASE_TERMS

    text = " " + area.lower().strip() + " "
    for term in sorted(PHASE_TERMS, key=lambda t: -len(t.phrase)):
        if f" {term.phrase} " in text:
            return f"{term.phase}_{'strike_rate' if role == 'batting' else 'economy'}"
    for words, key in _AREA_WORDS[role]:
        if any(f" {w} " in text for w in words):
            return key
    return None


def render_stronger(search: StrongerSearch) -> str:
    lines = [f"Players similar to {search.display_name} but stronger on {(search.target_dimension_label or 'the target area').lower()}"]
    if search.note:
        lines.append(search.note.strip())
    lines += [f"  {c.display_name}: {c.explanation}" for c in search.candidates]
    return "\n".join(lines)
