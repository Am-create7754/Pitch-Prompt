"""Deterministic chase-pressure reconstruction (docs/ANALYTICS_SPEC.md "Chase pressure
engine"). Every field is a directly measurable quantity already derivable from
`state.OverState` -- there is no "win probability" and no manufactured percentage
here or anywhere in this module (this phase's explicit, permanent constraint; see
docs/AI_BOUNDARIES.md).
"""

from __future__ import annotations

from ipl_intelligence.match_intelligence.models import ChasePressurePoint, OverState
from ipl_intelligence.rules.overs import legal_balls_to_numeric_overs

RECENT_WINDOW_OVERS = 3
"""How many trailing overs count as "recent" scoring-rate/dot-ball/wicket evidence at
each pressure point -- a documented, overridable constant, not a hidden magic number."""


def build_chase_pressure(
    over_states: list[OverState], *, target: int, initial_wickets_remaining: int = 10,
    recent_window_overs: int = RECENT_WINDOW_OVERS,
) -> list[ChasePressurePoint]:
    """One `ChasePressurePoint` per over of a chase innings. Returns `[]` if
    `over_states` is empty or the innings was never actually a chase (callers should
    only pass overs from an innings with a real `target_runs`, e.g. via
    `match.build_match_intelligence`, which checks this)."""
    if not over_states:
        return []
    match_id, innings_number = over_states[0].match_id, over_states[0].innings_number

    points: list[ChasePressurePoint] = []
    for i, over in enumerate(over_states):
        recent = over_states[max(0, i - recent_window_overs + 1) : i + 1]
        recent_legal_balls = sum(o.legal_balls for o in recent)
        recent_run_rate = (
            sum(o.runs for o in recent) / legal_balls_to_numeric_overs(recent_legal_balls)
            if recent_legal_balls > 0 else None
        )
        points.append(
            ChasePressurePoint(
                match_id=match_id, innings_number=innings_number, over_number=over.over_number,
                target=target, score=over.cumulative_runs, runs_required=over.runs_required or 0,
                legal_balls_remaining=over.balls_remaining or 0,
                wickets_remaining=max(initial_wickets_remaining - over.cumulative_wickets, 0),
                current_run_rate=over.run_rate, required_run_rate=over.required_run_rate,
                recent_run_rate=recent_run_rate,
                recent_dot_balls=sum(o.dot_balls for o in recent),
                recent_boundaries=sum(o.boundaries for o in recent),
                recent_wickets=sum(o.wickets for o in recent),
            )
        )
    return points
