"""Phase 16: Weakness Hunter -- statistically meaningful weaker (and stronger) areas of
one player's game, from existing analytics only. Every finding carries its numbers,
its reference, its sample and why it passed; anything below the minimum evidence is
not reported at all (never a "weakness" from a handful of balls).

Areas (docs/ANALYTICS_SPEC.md "Phase 16: Weakness Hunter"):
- profile / phase: a Phase 15 quality dimension in the bottom (weakness) or top
  (strength) quarter of qualified players of the role, in the dimension's own good
  direction; phase dimensions need >= 120 balls in the phase;
- dismissal (batting): a dismissal type making up a larger share of the player's
  dismissals than for qualified batters overall -- one-sided binomial test on >= 30
  dismissals, Bonferroni-adjusted across the 6 types (p < 0.05), and >= 5 points;
- matchup (batting): a bowler who dismisses the player more often than their own rate
  against all bowlers -- exact one-sided Poisson test over >= 30 balls, >= 3
  dismissals, Bonferroni-adjusted across EVERY bowler tested (p < 0.05), so testing
  hundreds of bowlers doesn't manufacture chance "weaknesses";
- matchup (bowling): a batter who scores >= 30% faster off the bowler than batters do
  overall, over >= 36 balls (a gap-and-sample rule; runs per ball has no simple test).

Findings describe what the data shows; they never assert a cause.
"""

from __future__ import annotations

import math
from statistics import NormalDist

import duckdb

from ipl_intelligence.analytics.dismissal_patterns import dismissal_kind_counts
from ipl_intelligence.analytics.matchups import batter_vs_bowlers, bowler_vs_batters
from ipl_intelligence.dna.archetypes import membership
from ipl_intelligence.dna.features import MIN_BALLS, population
from ipl_intelligence.dna.model import Finding, WeaknessReport
from ipl_intelligence.dna.similarity import fmt

PHASE_WEAKNESS_MIN_BALLS = 120
"""A phase finding needs 20 overs' worth of balls in that phase (stricter than the
60-ball DNA minimum: a claim of weakness needs more than a description does)."""
WEAK_PCT = 25.0
STRONG_PCT = 75.0
DISMISSAL_MIN = 30
DISMISSAL_MIN_GAP = 0.05
MATCHUP_MIN_BALLS = 30
MATCHUP_MIN_DISMISSALS = 3
ALPHA = 0.05
"""Family-wise error rate for each kind of test, Bonferroni-adjusted per player."""
STRONG_P = 0.01
BOWLER_MATCHUP_MIN_BALLS = 36
BOWLER_MATCHUP_RATIO = 1.3
MAX_FINDINGS = 5
DISMISSAL_KINDS = ("bowled", "lbw", "caught", "caught and bowled", "stumped", "run out")
ROLE_NOUN = {"batting": "batters", "bowling": "bowlers"}

METHOD = [
    "Only players with a Player DNA for the role (500+ balls) are assessed.",
    f"Profile and phase: a quality dimension in the bottom quarter (weakness) or top quarter (strength) of qualified players, "
    f"in that dimension's own good direction; a phase needs {PHASE_WEAKNESS_MIN_BALLS}+ balls in it.",
    f"Dismissal types: a type's share of the player's dismissals vs qualified batters overall — one-sided binomial test on "
    f"{DISMISSAL_MIN}+ dismissals, Bonferroni-adjusted across the {len(DISMISSAL_KINDS)} types (p < {ALPHA}), at least "
    f"{DISMISSAL_MIN_GAP * 100:.0f} percentage points higher.",
    f"Bowler matchups: dismissed more often than against all bowlers — exact one-sided Poisson test, {MATCHUP_MIN_BALLS}+ balls and "
    f"{MATCHUP_MIN_DISMISSALS}+ dismissals, Bonferroni-adjusted across every bowler with {MATCHUP_MIN_BALLS}+ balls (p < {ALPHA}); "
    f"bowler-credited wickets, as in every matchup.",
    f"Batter matchups (bowlers): a batter scoring {int((BOWLER_MATCHUP_RATIO - 1) * 100)}%+ faster off the bowler than batters do overall, "
    f"over {BOWLER_MATCHUP_MIN_BALLS}+ balls.",
    f"Strength labels: strong = bottom/top 10%, or adjusted p < {STRONG_P}; moderate otherwise. Weaker evidence is not reported.",
    "Findings describe what the numbers show; they don't claim why.",
]


def poisson_upper_tail(k: int, lam: float) -> float:
    """P(X >= k) for X ~ Poisson(lam), exact."""
    if k <= 0:
        return 1.0
    term = math.exp(-lam)
    cdf = term
    for i in range(1, k):
        term *= lam / i
        cdf += term
    return max(0.0, 1.0 - cdf)


def _p(p: float) -> str:
    return "< 0.001" if p < 0.001 else f"{p:.3f}"


def _label_strength(favourable_pct: float) -> str:
    return "strong" if favourable_pct <= 10 or favourable_pct >= 90 else "moderate"


def _profile_findings(player_id: str, role: str, pop) -> tuple[list[Finding], list[Finding], int]:
    weaknesses, strengths, checked = [], [], 0
    noun = ROLE_NOUN[role]
    unit_word = "balls faced" if role == "batting" else "legal balls"
    for spec in pop.dimensions:
        if spec.better is None or spec.key not in pop.stats:
            continue
        value = pop.values[player_id].get(spec.key)
        if value is None:
            continue
        sample = spec.sample(pop.rows[player_id]) if spec.minimum_sample else pop.sample(player_id)
        is_phase = bool(spec.minimum_sample)
        if is_phase and sample < PHASE_WEAKNESS_MIN_BALLS:
            continue
        checked += 1
        st = pop.stats[spec.key]
        pct = st.percentile(value)
        favourable = pct if spec.better == "higher" else 100 - pct
        if favourable > WEAK_PCT and favourable < STRONG_PCT:
            continue
        weak = favourable <= WEAK_PCT
        words = (spec.higher_word if pct >= 50 else spec.lower_word)
        share = pct if pct >= 50 else 100 - pct
        finding = Finding(
            kind="weakness" if weak else "strength", area="phase" if is_phase else "profile",
            title=spec.label, dimension_key=spec.key, metric=spec.label, unit=spec.unit,
            player_value=round(value, 4), reference_value=round(st.median, 4), reference_label=f"qualified {noun}' median",
            sample=sample, sample_unit=unit_word, percentile=round(pct, 1), strength=_label_strength(favourable),
            evidence=f"{spec.label} {fmt(value)} {spec.unit} vs a qualified {noun}' median of {fmt(st.median)} — "
                     f"{words} than {share:.0f}% of qualified {noun} ({sample:,} {unit_word}).",
        )
        (weaknesses if weak else strengths).append(finding)
    return weaknesses, strengths, checked


def _dismissal_findings(player_id: str, pop, counts: dict[str, dict[str, int]]) -> tuple[list[Finding], int]:
    own = counts.get(player_id, {})
    n = sum(own.values())
    if n < DISMISSAL_MIN:
        return [], n
    pooled: dict[str, int] = {}
    for pid in pop.eligible:
        for kind, c in counts.get(pid, {}).items():
            pooled[kind] = pooled.get(kind, 0) + c
    total = sum(pooled.values())
    out = []
    tests = len(DISMISSAL_KINDS)
    for kind in DISMISSAL_KINDS:
        p0 = pooled.get(kind, 0) / total if total else 0
        k = own.get(kind, 0)
        if p0 <= 0 or p0 >= 1:
            continue
        # Normal approximation with continuity correction (n >= 30).
        z = (k - 0.5 - n * p0) / math.sqrt(n * p0 * (1 - p0))
        p_adj = min(1.0, (1 - NormalDist().cdf(z)) * tests)
        share = k / n
        if p_adj < ALPHA and share - p0 >= DISMISSAL_MIN_GAP:
            out.append(Finding(
                kind="weakness", area="dismissal", title=f"Dismissed {kind}", metric=f"share of dismissals: {kind}", unit="% of dismissals",
                player_value=round(share * 100, 4), reference_value=round(p0 * 100, 4), reference_label="qualified batters' share",
                sample=n, sample_unit="dismissals", test_statistic=round(z, 2), p_value=p_adj,
                strength="strong" if p_adj < STRONG_P else "moderate",
                evidence=f"{kind.capitalize()} in {k} of {n} dismissals ({share * 100:.2f}%) vs {p0 * 100:.2f}% for qualified batters "
                         f"(adjusted p = {_p(p_adj)}).",
            ))
    out.sort(key=lambda f: f.p_value)
    return out, n


def _batter_matchup_findings(player_id: str, connection) -> tuple[list[Finding], int]:
    rows = batter_vs_bowlers(player_id, metric="balls", limit=1_000_000, connection=connection)
    balls = sum(r.balls for r in rows)
    dismissals = sum(r.dismissals for r in rows)
    if not balls or not dismissals:
        return [], len(rows), 0
    rate = dismissals / balls
    tested = [r for r in rows if r.balls >= MATCHUP_MIN_BALLS]
    out = []
    for r in tested:
        if r.dismissals < MATCHUP_MIN_DISMISSALS:
            continue
        expected = r.balls * rate
        p_adj = min(1.0, poisson_upper_tail(r.dismissals, expected) * len(tested))
        if p_adj >= ALPHA:
            continue
        z = (r.dismissals - expected) / math.sqrt(expected)
        out.append(Finding(
            kind="weakness", area="matchup", title=f"Against {r.bowler_display_name}", metric="balls per dismissal", unit="balls per dismissal",
            player_value=round(r.balls / r.dismissals, 4), reference_value=round(1 / rate, 4), reference_label="against all bowlers",
            sample=r.balls, sample_unit="balls", test_statistic=round(z, 2), p_value=p_adj,
            strength="strong" if p_adj < STRONG_P else "moderate",
            evidence=f"Dismissed {r.dismissals} times in {r.balls} balls by {r.bowler_display_name} (once every {r.balls / r.dismissals:.2f} balls) "
                     f"vs once every {1 / rate:.2f} balls against all bowlers; strike rate {fmt(r.strike_rate)} in this matchup "
                     f"(adjusted p = {_p(p_adj)} across {len(tested)} bowlers).",
        ))
    out.sort(key=lambda f: f.p_value)
    return out[:3], len(rows), len(tested)


def _bowler_matchup_findings(player_id: str, pop, connection) -> tuple[list[Finding], int]:
    rows = bowler_vs_batters(player_id, metric="balls", limit=1_000_000, connection=connection)
    overall = pop.rows[player_id]["all"]
    runs_per_ball = overall.runs_conceded / overall.legal_balls if overall.legal_balls else None
    if not runs_per_ball:
        return [], len(rows)
    baseline_sr = runs_per_ball * 100
    out = []
    for r in rows:
        if r.balls < BOWLER_MATCHUP_MIN_BALLS or r.strike_rate is None:
            continue
        if r.strike_rate < BOWLER_MATCHUP_RATIO * baseline_sr:
            continue
        out.append(Finding(
            kind="weakness", area="matchup", title=f"Against {r.batter_display_name}", metric="batter's strike rate", unit="runs per 100 balls",
            player_value=round(r.strike_rate, 4), reference_value=round(baseline_sr, 4), reference_label="runs per 100 balls conceded overall",
            sample=r.balls, sample_unit="balls", strength="strong" if r.balls >= 2 * BOWLER_MATCHUP_MIN_BALLS else "moderate",
            evidence=f"{r.batter_display_name} scores at {fmt(r.strike_rate)} per 100 balls off him ({r.runs} runs, {r.balls} balls, "
                     f"{r.dismissals} dismissals) vs {fmt(baseline_sr)} conceded per 100 balls overall.",
        ))
    out.sort(key=lambda f: -(f.player_value / f.reference_value))
    return out[:3], len(rows)


def weakness_report(player_id: str, role: str, connection: duckdb.DuckDBPyConnection) -> WeaknessReport | None:
    """None if the player has no record in `role` at all."""
    pop = population(role, connection)
    rows = pop.rows.get(player_id)
    if rows is None:
        return None
    name = rows["all"].display_name
    if player_id not in pop.eligible:
        unit = "balls faced" if role == "batting" else "legal balls bowled"
        return WeaknessReport(
            player_id=player_id, display_name=name, role=role, eligible=False, method=METHOD,
            eligibility_reason=f"Needs at least {MIN_BALLS[role]} {unit} before strengths or weaknesses are assessed; has {pop.sample(player_id)}.",
        )

    weak, strong, n_dims = _profile_findings(player_id, role, pop)
    checked = [f"{n_dims} profile and phase dimensions against {len(pop.eligible)} qualified {ROLE_NOUN[role]}"]
    if role == "batting":
        dismissal, n_dismissals = _dismissal_findings(player_id, pop, dismissal_kind_counts(connection))
        matchup, n_bowlers, n_tested = _batter_matchup_findings(player_id, connection)
        checked.append(f"dismissal types ({n_dismissals} dismissals)" + ("" if n_dismissals >= DISMISSAL_MIN else f" — below the {DISMISSAL_MIN} needed"))
        checked.append(f"matchups against {n_bowlers} bowlers ({n_tested} with {MATCHUP_MIN_BALLS}+ balls tested)")
        weak += dismissal + matchup
    else:
        matchup, n_batters = _bowler_matchup_findings(player_id, pop, connection)
        checked.append(f"matchups against {n_batters} batters")
        weak += matchup

    order = {"strong": 0, "moderate": 1}
    weak.sort(key=lambda f: (order[f.strength], f.area != "phase" and f.area != "profile"))
    strong.sort(key=lambda f: (order[f.strength], -(f.percentile or 0)))
    return WeaknessReport(
        player_id=player_id, display_name=name, role=role, eligible=True, archetype=membership(player_id, role, connection),
        strengths=strong[:MAX_FINDINGS], weaknesses=weak[:MAX_FINDINGS], checked=checked, method=METHOD,
    )


def render_weaknesses(report: WeaknessReport) -> str:
    lines = [f"{report.display_name} — {report.role} strengths and weaknesses"]
    if not report.eligible:
        return "\n".join(lines + [report.eligibility_reason or ""])
    if report.archetype:
        lines.append(f"Archetype: {report.archetype.archetype.name}. {report.archetype.fit_text}")
    lines += [f"Weakness ({w.strength}): {w.evidence}" for w in report.weaknesses] or ["No weakness passed the evidence thresholds."]
    lines += [f"Strength ({s.strength}): {s.evidence}" for s in report.strengths]
    lines.append("Checked: " + "; ".join(report.checked) + ".")
    return "\n".join(lines)
