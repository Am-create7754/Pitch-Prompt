"""Phase 16: data-discovered player archetypes.

    qualified players' Phase 15 DNA z-vectors (missing phase dimension -> 0 = average)
      -> k-means (k-means++ init, fixed seed, several restarts; k chosen by silhouette)
      -> each cluster centre summarized as FACTOR scores (tempo, power, consistency,
         top/late order; control, wicket threat, new-ball/death usage)
      -> a name generated from those factor scores by one documented rule

No player or cluster is labelled by hand: the name is a function of the cluster's
measured centre, and every archetype carries the centre's factor scores and defining
dimensions (members' average values vs the qualified median) as its evidence. See
docs/ANALYTICS_SPEC.md "Phase 16: Player archetypes".
"""

from __future__ import annotations

from dataclasses import dataclass

import duckdb
import numpy as np

from ipl_intelligence.dna.features import Population, population
from ipl_intelligence.dna.model import Archetype, ArchetypeFeature, ArchetypeMembership, FactorScore

K_RANGE = range(4, 9)
"""Candidate cluster counts. Fewer than 4 only separates batting order (or new ball /
death / other); more than 8 leaves clusters of a handful of players in a ~150-player
population."""
MIN_CLUSTER_FRACTION = 0.04
SEED = 16
RESTARTS = 12
FEATURE_MIN_Z = 0.5
CLEAR_MARGIN = 0.15
"""A player is a "clear" member when their distance to the second-nearest centre is at
least 15% larger than to their own; otherwise they sit between two archetypes."""

# Factor definitions: (name, [(dimension, sign)]) -- a factor is the mean of its
# dimensions' z-scores, sign-adjusted so that + reads as the factor's name.
FACTORS = {
    "batting": {
        "tempo": [("strike_rate", 1), ("boundary_percentage", 1), ("powerplay_strike_rate", 1), ("middle_strike_rate", 1),
                  ("death_strike_rate", 1), ("dot_ball_percentage", -1)],
        "power": [("six_share", 1)],
        "consistency": [("average", 1), ("thirty_plus_rate", 1), ("conversion_rate", 1)],
        "top_order": [("powerplay_share", 1)],
        "late_order": [("death_share", 1)],
    },
    "bowling": {
        "control": [("economy", -1), ("dot_ball_percentage", 1), ("boundary_percentage", -1), ("powerplay_economy", -1),
                    ("middle_economy", -1), ("death_economy", -1)],
        "wicket_threat": [("strike_rate", -1), ("average", -1)],
        "new_ball": [("powerplay_share", 1)],
        "death": [("death_share", 1)],
    },
}
FACTOR_LABEL = {
    "tempo": "Scoring tempo", "power": "Six-hitting power", "consistency": "Consistency", "top_order": "Top-order usage",
    "late_order": "Late-order usage", "control": "Control (runs saved)", "wicket_threat": "Wicket threat",
    "new_ball": "New-ball usage", "death": "Death-over usage",
}
# Naming rule: noun from usage, adjective from the strongest style factor.
ADJECTIVES = {
    "tempo": ("Explosive", "Steady"), "power": ("Power-hitting", "Placement"), "consistency": ("Consistent", "Cameo"),
    "control": ("Economical", "Expensive"), "wicket_threat": ("Wicket-taking", "Low-threat"),
}
STYLE_FACTORS = {"batting": ["tempo", "power", "consistency"], "bowling": ["control", "wicket_threat"]}
ADJECTIVE_MIN = 0.35


def _noun(role: str, f: dict[str, float]) -> str:
    if role == "batting":
        if f["top_order"] >= 0.5 and f["top_order"] >= f["late_order"]:
            return "opener"
        if f["late_order"] >= 0.5:
            return "finisher"
        return "middle-order batter"
    if f["new_ball"] >= 0.5 and f["death"] >= 0.5:
        return "new-ball and death-overs bowler"
    if f["new_ball"] >= 0.5 and f["new_ball"] >= f["death"]:
        return "new-ball bowler"
    if f["death"] >= 0.5:
        return "death-overs bowler"
    if f["new_ball"] <= -0.5 and f["death"] <= -0.5:
        return "middle-overs bowler"
    return "all-phase bowler"


def _adjectives(role: str, f: dict[str, float]) -> list[str]:
    ranked = sorted(STYLE_FACTORS[role], key=lambda k: -abs(f[k]))
    out = []
    for k in ranked:
        if abs(f[k]) >= ADJECTIVE_MIN:
            out.append(ADJECTIVES[k][0 if f[k] > 0 else 1])
    return out


def name_for(role: str, factors: dict[str, float], depth: int = 1) -> str:
    """The naming rule (docs/ANALYTICS_SPEC.md "Phase 16"): the usage noun, preceded by
    up to `depth` adjectives from the strongest style factors (|score| >= 0.35);
    "Anchor" for a batter whose tempo is clearly below average (<= -0.4) while
    consistency is NOT clearly below it (> -ADJECTIVE_MIN) -- slow scoring that isn't
    explained by failing. Words come only from the factor scores, never from a list of
    known players."""
    noun = _noun(role, factors)
    if role == "batting" and factors["tempo"] <= -0.4 and factors["consistency"] > -ADJECTIVE_MIN:
        return "Anchor" + (" (top order)" if noun == "opener" else "")
    adjs = _adjectives(role, factors)[:depth]
    phrase = ", ".join(adjs)
    return f"{phrase} {noun}".strip().capitalize() if phrase else f"Balanced {noun}"


# ---------------------------------------------------------------------------
# Clustering (numpy -- already installed as a pandas dependency, no new package)
# ---------------------------------------------------------------------------


def _kmeans(X: np.ndarray, k: int, rng: np.random.Generator) -> tuple[float, np.ndarray, np.ndarray]:
    best = None
    for _ in range(RESTARTS):
        centres = [X[rng.integers(len(X))]]
        for _ in range(1, k):
            d2 = np.min(((X[:, None, :] - np.array(centres)[None, :, :]) ** 2).sum(-1), axis=1)
            centres.append(X[rng.choice(len(X), p=d2 / d2.sum())])
        C = np.array(centres)
        for _ in range(100):
            labels = ((X[:, None, :] - C[None, :, :]) ** 2).sum(-1).argmin(1)
            new = np.array([X[labels == j].mean(0) if (labels == j).any() else C[j] for j in range(k)])
            if np.allclose(new, C):
                break
            C = new
        inertia = float(((X - C[labels]) ** 2).sum())
        if best is None or inertia < best[0] - 1e-9:
            best = (inertia, C, labels)
    return best


def _silhouette(D: np.ndarray, labels: np.ndarray, k: int) -> float:
    """Mean silhouette (Rousseeuw 1987), vectorized: a = mean distance to the rest of
    the own cluster, b = smallest mean distance to another cluster."""
    onehot = np.eye(k)[labels]
    counts = onehot.sum(0)
    sums = D @ onehot                              # n x k: summed distance to each cluster
    own = sums[np.arange(len(labels)), labels]
    own_n = counts[labels] - 1
    a = np.divide(own, own_n, out=np.zeros_like(own), where=own_n > 0)
    means = sums / np.where(counts > 0, counts, np.inf)
    means[np.arange(len(labels)), labels] = np.inf
    b = means.min(1)
    s = np.where(own_n > 0, (b - a) / np.maximum(a, b), 0.0)
    return float(s.mean())


@dataclass
class ArchetypeModel:
    role: str
    k: int
    silhouette_by_k: dict[int, float]
    player_ids: list[str]
    keys: list[str]
    X: np.ndarray
    centres: np.ndarray
    labels: np.ndarray
    archetypes: list[Archetype]


def _factor_scores(role: str, keys: list[str], vector: np.ndarray) -> dict[str, float]:
    idx = {k: i for i, k in enumerate(keys)}
    return {name: float(np.mean([sign * vector[idx[d]] for d, sign in dims if d in idx])) for name, dims in FACTORS[role].items()}


def build_model(role: str, pop: Population) -> ArchetypeModel | None:
    player_ids = sorted(pop.eligible)
    keys = [s.key for s in pop.dimensions if s.key in pop.stats]
    if len(player_ids) < 2 * max(K_RANGE):
        return None
    X = np.array([[pop.z_vector(p).get(k, 0.0) for k in keys] for p in player_ids])
    D = np.sqrt(((X[:, None, :] - X[None, :, :]) ** 2).sum(-1))
    min_size = max(5, int(np.ceil(MIN_CLUSTER_FRACTION * len(X))))
    fits: dict[int, tuple[float, np.ndarray, np.ndarray]] = {}
    silhouettes: dict[int, float] = {}
    for k in K_RANGE:
        inertia, C, labels = _kmeans(X, k, np.random.default_rng(SEED))
        if np.bincount(labels, minlength=k).min() < min_size:
            continue
        fits[k] = (inertia, C, labels)
        silhouettes[k] = round(_silhouette(D, labels, k), 4)
    k = max(silhouettes, key=lambda kk: (silhouettes[kk], -kk))
    _, C, labels = fits[k]
    order = np.argsort(-np.bincount(labels, minlength=k), kind="stable")  # largest archetype first
    C = C[order]
    labels = np.array([int(np.where(order == l)[0][0]) for l in labels])

    archetypes = []
    specs = {s.key: s for s in pop.dimensions}
    for j in range(k):
        members = [p for p, l in zip(player_ids, labels) if l == j]
        factors = _factor_scores(role, keys, C[j])
        dists = np.sqrt(((X[labels == j] - C[j]) ** 2).sum(-1))
        exemplars = [members[i] for i in np.argsort(dists, kind="stable")[:5]]
        features = []
        for i in np.argsort(-np.abs(C[j]), kind="stable"):
            if abs(C[j][i]) < FEATURE_MIN_Z:
                break
            key = keys[i]
            vals = [v for p in members if (v := pop.values[p].get(key)) is not None]
            features.append(ArchetypeFeature(
                key=key, label=specs[key].label, unit=specs[key].unit, centre_z=round(float(C[j][i]), 3),
                members_mean=round(float(np.mean(vals)), 4) if vals else None, population_median=pop.stats[key].median,
                direction="above" if C[j][i] > 0 else "below",
            ))
        archetypes.append(Archetype(
            id=f"{role}-{j + 1}", role=role, name=name_for(role, factors), size=len(members),
            factors=[FactorScore(key=f, label=FACTOR_LABEL[f], score=round(v, 3)) for f, v in factors.items()],
            defining_features=features[:6],
            exemplars=[{"player_id": p, "display_name": pop.rows[p]["all"].display_name} for p in exemplars],
            cohesion=round(float(dists.mean()), 3),
        ))
    _disambiguate_names(role, archetypes)
    return ArchetypeModel(role, k, silhouettes, player_ids, keys, X, C, labels, archetypes)


def _disambiguate_names(role: str, archetypes: list[Archetype]) -> None:
    """Two clusters with the same generated name get one more adjective each (the
    same rule, one level deeper) -- still a function of their measured centres."""
    for depth in (2, 3):
        names = [a.name for a in archetypes]
        dupes = {n for n in names if names.count(n) > 1}
        if not dupes:
            return
        for a in archetypes:
            if a.name in dupes:
                a.name = name_for(role, {f.key: f.score for f in a.factors}, depth=depth)
    names = [a.name for a in archetypes]
    for a in archetypes:
        if names.count(a.name) > 1:
            a.name = f"{a.name} ({a.id.split('-')[1]})"


_CACHE: dict[tuple[int, str], tuple[duckdb.DuckDBPyConnection, ArchetypeModel | None]] = {}


def archetype_model(role: str, connection: duckdb.DuckDBPyConnection) -> ArchetypeModel | None:
    """The role's archetype model, built once per connection (~1 s) and reused. None
    when the qualified population is too small to cluster (e.g. a test database)."""
    key = (id(connection), role)
    cached = _CACHE.get(key)
    if cached is not None and cached[0] is connection:
        return cached[1]
    model = build_model(role, population(role, connection))
    if len(_CACHE) > 8:
        _CACHE.clear()
    _CACHE[key] = (connection, model)
    return model


def membership(player_id: str, role: str, connection: duckdb.DuckDBPyConnection) -> ArchetypeMembership | None:
    model = archetype_model(role, connection)
    if model is None or player_id not in model.player_ids:
        return None
    i = model.player_ids.index(player_id)
    d = np.sqrt(((model.centres - model.X[i]) ** 2).sum(-1))
    own = int(model.labels[i])
    second = int(np.argsort(d)[1])
    margin = float((d[second] - d[own]) / d[second]) if d[second] else 0.0
    own_arch, second_arch = model.archetypes[own], model.archetypes[second]
    clear = margin >= CLEAR_MARGIN
    return ArchetypeMembership(
        archetype=own_arch, distance=round(float(d[own]), 3), clear=clear,
        nearest_other=second_arch.name, nearest_other_id=second_arch.id,
        fit_text=(f"A clear {own_arch.name.lower()}: much closer to this archetype's centre than to any other."
                  if clear else f"Between {own_arch.name.lower()} and {second_arch.name.lower()} — nearly as close to both centres."),
    )
