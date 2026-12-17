"""Deterministic ranking helpers (this phase's requirement 9: "do not require an LLM
for conclusions that can be derived directly"). Every function here is a pure,
transparent computation over an already-built `MatchIntelligence` object -- no new
statistic is computed; these only select/compare/rank what `match_intelligence`
(Phase 8) already produced.
"""

from __future__ import annotations

from ipl_intelligence.match_intelligence.models import ChasePressurePoint, CollapseEvent, MatchIntelligence, OverState, Partnership
from ipl_intelligence.rules.overs import legal_balls_to_numeric_overs

PHASES = ("powerplay", "middle", "death")


def effective_winner(mi: MatchIntelligence) -> str | None:
    """`mi.winner`, or `mi.eliminator_winner` when the match was a regulation tie
    resolved by a Super Over -- the same "a Super-Over-resolved tie counts as a win
    for eliminator_winner" policy Phase 3 established for team win/loss records
    (`docs/ANALYTICS_SPEC.md` "Phase 3: team match-result policy"), applied here so
    Phase 9 doesn't silently treat the eliminator-winning team as a loser. `None` for
    a genuine no-result or an unresolved tie."""
    return mi.winner or mi.eliminator_winner


def effective_loser(mi: MatchIntelligence) -> str | None:
    winner = effective_winner(mi)
    if winner is None:
        return None
    return next((t for t in mi.teams if t != winner), None)


def biggest_partnership(mi: MatchIntelligence, innings_number: int | None = None) -> Partnership | None:
    candidates = [p for p in mi.partnerships if innings_number is None or p.innings_number == innings_number]
    return max(candidates, key=lambda p: p.runs, default=None)


def largest_collapse(mi: MatchIntelligence, innings_number: int | None = None) -> CollapseEvent | None:
    """Ranked by wickets lost first, then fewest runs conceded -- the same
    "more wickets for fewer runs is more severe" convention as best-bowling-figures
    ranking (docs/ANALYTICS_SPEC.md), applied to collapse severity."""
    candidates = [c for c in mi.collapses if innings_number is None or c.innings_number == innings_number]
    return max(candidates, key=lambda c: (c.wickets_lost, -c.runs_added), default=None)


def highest_scoring_over(mi: MatchIntelligence, innings_number: int | None = None) -> OverState | None:
    candidates = [o for o in mi.over_states if innings_number is None or o.innings_number == innings_number]
    return max(candidates, key=lambda o: o.runs, default=None)


def largest_required_rate_increase(
    mi: MatchIntelligence, innings_number: int | None = None
) -> tuple[ChasePressurePoint, ChasePressurePoint] | None:
    """The consecutive-over pair with the biggest required-run-rate jump, or `None`
    if this match had no chase (or the chase never had two consecutive defined RRR
    values, e.g. it ended in one over)."""
    points = [p for p in mi.chase_pressure if innings_number is None or p.innings_number == innings_number]
    best: tuple[ChasePressurePoint, ChasePressurePoint, float] | None = None
    for before, after in zip(points, points[1:]):
        if before.required_run_rate is None or after.required_run_rate is None:
            continue
        delta = after.required_run_rate - before.required_run_rate
        if best is None or delta > best[2]:
            best = (before, after, delta)
    return (best[0], best[1]) if best else None


def most_wickets_in_window(
    mi: MatchIntelligence, innings_number: int, window_overs: int = 3
) -> tuple[int, int, int] | None:
    """(start_over, end_over, wickets) for the window with the most wickets, or
    `None` if the innings has no overs. Non-overlapping windows, matching
    `swings.SwingCriteria.window_overs`'s convention."""
    overs = sorted((o for o in mi.over_states if o.innings_number == innings_number), key=lambda o: o.over_number)
    if not overs:
        return None
    best = None
    for start in range(0, len(overs), window_overs):
        chunk = overs[start : start + window_overs]
        wickets = sum(o.wickets for o in chunk)
        if best is None or wickets > best[2]:
            best = (chunk[0].over_number, chunk[-1].over_number, wickets)
    return best


def phase_breakdown(mi: MatchIntelligence, innings_number: int) -> dict[str, dict] | None:
    """Runs/wickets/legal_balls/boundaries/dot_balls/run_rate per phase for one
    innings -- the composable building block for both phase-based findings and
    innings comparisons (`compare_phases`)."""
    overs = [o for o in mi.over_states if o.innings_number == innings_number]
    if not overs:
        return None
    result: dict[str, dict] = {}
    for phase in PHASES:
        rows = [o for o in overs if o.phase == phase]
        legal_balls = sum(o.legal_balls for o in rows)
        runs = sum(o.runs for o in rows)
        result[phase] = {
            "runs": runs,
            "wickets": sum(o.wickets for o in rows),
            "legal_balls": legal_balls,
            "boundaries": sum(o.boundaries for o in rows),
            "dot_balls": sum(o.dot_balls for o in rows),
            "run_rate": runs / legal_balls_to_numeric_overs(legal_balls) if legal_balls > 0 else None,
        }
    return result


def best_worst_phase_by_run_rate(mi: MatchIntelligence, innings_number: int) -> tuple[str, str] | None:
    stats = phase_breakdown(mi, innings_number)
    if not stats:
        return None
    rated = {phase: values["run_rate"] for phase, values in stats.items() if values["run_rate"] is not None}
    if not rated:
        return None
    return max(rated, key=rated.get), min(rated, key=rated.get)


def compare_phases(mi: MatchIntelligence, innings_a: int, innings_b: int) -> dict[str, dict] | None:
    """Per-phase (runs_diff, wickets_diff) = innings_a - innings_b. `None` if either
    innings has no over data."""
    a, b = phase_breakdown(mi, innings_a), phase_breakdown(mi, innings_b)
    if not a or not b:
        return None
    return {
        phase: {"runs_diff": a[phase]["runs"] - b[phase]["runs"], "wickets_diff": a[phase]["wickets"] - b[phase]["wickets"]}
        for phase in PHASES
    }


def classify_strength(evidence_count: int) -> str:
    """"strong" (>=3 corroborating evidence items) | "moderate" (2) | "limited" (0-1)
    -- a transparent, documented rule (this phase's requirement 33: no fabricated
    confidence percentage), based purely on how many independent pieces of evidence
    support one finding."""
    if evidence_count >= 3:
        return "strong"
    if evidence_count == 2:
        return "moderate"
    return "limited"
