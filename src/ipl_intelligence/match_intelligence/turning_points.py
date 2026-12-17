"""Deterministic turning-point CANDIDATES -- never a single subjective "the" turning
point. Every candidate is produced by composing the already-computed, already-evidenced
outputs of `collapses.py`/`swings.py`/`pressure.py`/`partnerships.py`; nothing here
performs new statistical computation of its own (CLAUDE.md rule 14's spirit: don't
recompute what another module already derived). Six concrete kinds are implemented --
"collapse", "acceleration", "slowdown", "wicket_cluster" (from `swings`/`collapses`),
"high_impact_partnership" (from `partnerships`), and "required_rate_spike" (from
`pressure`) -- a deliberately scoped subset of this phase's example list; see
docs/DECISIONS.md "Phase 8: turning-point candidate kinds implemented" for why the
remaining named examples ("major_wicket", "exceptional_over", "chase_recovery") were
judged as already covered by these six rather than added as separate, weakly-evidenced
kinds. A future phase can add a new kind the same way, without redesigning this module.

The later AI layer (Phase 9) may rank or explain these candidates in prose -- it may
never invent one that isn't in this list (docs/AI_BOUNDARIES.md).
"""

from __future__ import annotations

from ipl_intelligence.match_intelligence.models import (
    ChasePressurePoint,
    CollapseEvent,
    Partnership,
    SwingEvent,
    TurningPointCandidate,
    TurningPointEvidence,
)

HIGH_IMPACT_PARTNERSHIP_RUNS = 50
"""Minimum partnership runs to count as a "high-impact partnership" candidate --
documented, overridable via the `min_partnership_runs` parameter."""

REQUIRED_RATE_SPIKE_DELTA = 2.0
"""Minimum required-run-rate increase between consecutive overs of a chase to count as
a "required_rate_spike" candidate -- documented, overridable."""


def _collapse_candidates(collapses: list[CollapseEvent]) -> list[TurningPointCandidate]:
    return [
        TurningPointCandidate(
            match_id=c.match_id, innings_number=c.innings_number, kind="collapse",
            start_over=c.start_over, end_over=c.end_over,
            evidence=TurningPointEvidence(runs=c.runs_added, legal_balls=c.legal_balls, wickets=c.wickets_lost, players_involved=c.players_dismissed),
            description=f"Detected collapse under criterion ({c.criteria.label()}): {c.wickets_lost} wickets for {c.runs_added} runs "
                        f"between overs {c.start_over}-{c.end_over} ({c.start_score} -> {c.end_score}).",
        )
        for c in collapses
    ]


def _swing_candidates(swings: list[SwingEvent]) -> list[TurningPointCandidate]:
    candidates = []
    for s in swings:
        if s.kind == "acceleration":
            description = (
                f"Scoring accelerated from {s.before.run_rate:.1f} to {s.after.run_rate:.1f} runs/over "
                f"between overs {s.before.start_over}-{s.after.end_over}."
            )
        elif s.kind == "slowdown":
            description = (
                f"Scoring slowed from {s.before.run_rate:.1f} to {s.after.run_rate:.1f} runs/over "
                f"between overs {s.before.start_over}-{s.after.end_over}."
            )
        else:
            description = (
                f"{s.after.wickets} wicket(s) fell in overs {s.after.start_over}-{s.after.end_over} "
                f"(a wicket cluster)."
            )
        candidates.append(
            TurningPointCandidate(
                match_id=s.match_id, innings_number=s.innings_number, kind=s.kind,
                start_over=s.before.start_over, end_over=s.after.end_over,
                evidence=TurningPointEvidence(
                    run_rate_before=s.before.run_rate, run_rate_after=s.after.run_rate,
                    runs=s.after.runs, legal_balls=s.after.legal_balls, wickets=s.after.wickets,
                ),
                description=description,
            )
        )
    return candidates


def _partnership_candidates(partnerships: list[Partnership], min_runs: int) -> list[TurningPointCandidate]:
    candidates = []
    for p in partnerships:
        if p.runs < min_runs:
            continue
        candidates.append(
            TurningPointCandidate(
                match_id=p.match_id, innings_number=p.innings_number, kind="high_impact_partnership",
                start_over=p.start_over, end_over=p.end_over,
                evidence=TurningPointEvidence(
                    runs=p.runs, legal_balls=p.legal_balls,
                    players_involved=[p.batter_a_display_name, p.batter_b_display_name],
                ),
                description=f"{p.batter_a_display_name} and {p.batter_b_display_name} added {p.runs} runs "
                            f"off {p.legal_balls} balls (overs {p.start_over}-{p.end_over}).",
            )
        )
    return candidates


def _pressure_candidates(pressure: list[ChasePressurePoint], min_delta: float) -> list[TurningPointCandidate]:
    candidates = []
    for before, after in zip(pressure, pressure[1:]):
        if before.required_run_rate is None or after.required_run_rate is None:
            continue
        delta = after.required_run_rate - before.required_run_rate
        if delta >= min_delta:
            candidates.append(
                TurningPointCandidate(
                    match_id=after.match_id, innings_number=after.innings_number, kind="required_rate_spike",
                    start_over=before.over_number, end_over=after.over_number,
                    evidence=TurningPointEvidence(
                        rrr_before=before.required_run_rate, rrr_after=after.required_run_rate,
                        runs=after.runs_required, wickets=after.recent_wickets,
                    ),
                    description=f"Required run rate rose from {before.required_run_rate:.1f} to "
                                f"{after.required_run_rate:.1f} across overs {before.over_number}-{after.over_number}.",
                )
            )
    return candidates


def build_turning_point_candidates(
    *,
    collapses: list[CollapseEvent],
    swings: list[SwingEvent],
    partnerships: list[Partnership],
    chase_pressure: list[ChasePressurePoint],
    min_partnership_runs: int = HIGH_IMPACT_PARTNERSHIP_RUNS,
    required_rate_spike_delta: float = REQUIRED_RATE_SPIKE_DELTA,
) -> list[TurningPointCandidate]:
    """Composes every already-detected event type into one ordered candidate list
    (by `start_over`) -- no new detection logic, purely a merge/sort."""
    candidates = [
        *_collapse_candidates(collapses),
        *_swing_candidates(swings),
        *_partnership_candidates(partnerships, min_partnership_runs),
        *_pressure_candidates(chase_pressure, required_rate_spike_delta),
    ]
    candidates.sort(key=lambda c: (c.innings_number, c.start_over))
    return candidates
