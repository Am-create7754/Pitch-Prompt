"""Deterministic scoring-swing detection: acceleration, slowdown, and wicket
clusters, compared across consecutive fixed-size over windows (docs/DECISIONS.md
"Phase 8: swing-detection thresholds" for why non-overlapping windows were chosen
over a sliding comparison). No single "momentum number" is computed -- every
`SwingEvent` carries the actual before/after `ScoringWindow` measurements it was
detected from.
"""

from __future__ import annotations

from dataclasses import dataclass

from ipl_intelligence.match_intelligence.models import OverState, ScoringWindow, SwingEvent
from ipl_intelligence.rules.overs import legal_balls_to_numeric_overs


@dataclass(frozen=True)
class SwingCriteria:
    window_overs: int = 3
    """Size of each comparison window, in overs."""
    min_run_rate_delta: float = 4.0
    """Minimum change in run rate (runs per legal 6-ball over) between consecutive
    windows to report an acceleration/slowdown."""
    min_cluster_wickets: int = 2
    """Minimum wickets within one window to report a wicket cluster."""


DEFAULT_CRITERIA = SwingCriteria()


def _build_windows(over_states: list[OverState], window_overs: int) -> list[ScoringWindow]:
    windows: list[ScoringWindow] = []
    for start in range(0, len(over_states), window_overs):
        chunk = over_states[start : start + window_overs]
        legal_balls = sum(o.legal_balls for o in chunk)
        runs = sum(o.runs for o in chunk)
        run_rate = runs / legal_balls_to_numeric_overs(legal_balls) if legal_balls > 0 else None
        windows.append(
            ScoringWindow(
                start_over=chunk[0].over_number, end_over=chunk[-1].over_number, legal_balls=legal_balls,
                runs=runs, boundaries=sum(o.boundaries for o in chunk), dot_balls=sum(o.dot_balls for o in chunk),
                wickets=sum(o.wickets for o in chunk), run_rate=run_rate,
            )
        )
    return windows


def detect_swings(
    over_states: list[OverState], criteria: SwingCriteria = DEFAULT_CRITERIA
) -> list[SwingEvent]:
    """Compares each window against the one before it. Returns events in over order;
    a window can produce both a rate-based event (acceleration/slowdown) and a
    wicket-cluster event if both criteria are met -- they're independent evidence."""
    if len(over_states) < 2:
        return []
    match_id, innings_number = over_states[0].match_id, over_states[0].innings_number
    windows = _build_windows(over_states, criteria.window_overs)
    events: list[SwingEvent] = []

    for before, after in zip(windows, windows[1:]):
        if before.run_rate is not None and after.run_rate is not None:
            delta = after.run_rate - before.run_rate
            if delta >= criteria.min_run_rate_delta:
                events.append(SwingEvent(match_id=match_id, innings_number=innings_number, kind="acceleration", before=before, after=after, run_rate_delta=delta))
            elif -delta >= criteria.min_run_rate_delta:
                events.append(SwingEvent(match_id=match_id, innings_number=innings_number, kind="slowdown", before=before, after=after, run_rate_delta=delta))
        if after.wickets >= criteria.min_cluster_wickets:
            delta = (after.run_rate - before.run_rate) if (before.run_rate is not None and after.run_rate is not None) else None
            events.append(SwingEvent(match_id=match_id, innings_number=innings_number, kind="wicket_cluster", before=before, after=after, run_rate_delta=delta))

    return events
