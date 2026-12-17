"""Configurable, deterministic collapse detection (docs/ANALYTICS_SPEC.md "Match-level
statistics: Collapse"). No single threshold is treated as universal cricket truth --
every `CollapseEvent` names the exact `CollapseCriteria` it was detected under, and a
caller/test can supply a different one. See docs/DECISIONS.md "Phase 8: collapse
detection is a sliding-window scan, not a fixed lookup" for the algorithm choice.
"""

from __future__ import annotations

from ipl_intelligence.match_intelligence.models import CollapseCriteria, CollapseEvent, DeliveryState

DEFAULT_CRITERIA = CollapseCriteria(min_wickets=4, max_runs=25)
"""A reasonable, documented starting point ("4 wickets for 25 or fewer runs") -- not
the only valid definition; every detector call accepts an explicit override."""


def detect_collapses(
    deliveries: list[DeliveryState], criteria: CollapseCriteria = DEFAULT_CRITERIA
) -> list[CollapseEvent]:
    """Scans every wicket-to-wicket window in `deliveries` (ordered by delivery_index)
    for a stretch that loses `>= criteria.min_wickets` wickets while conceding
    `<= criteria.max_runs` runs (and, if set, within `<= criteria.max_legal_balls`).
    Returns the maximal (largest wicket-count) non-overlapping collapse windows found,
    earliest first -- a single sliding scan over wicket indices, not a fixed lookup of
    "the one collapse," since a real innings can have more than one qualifying stretch.
    """
    if not deliveries:
        return []

    wicket_indices = [i for i, d in enumerate(deliveries) if d.player_out_id is not None]
    if len(wicket_indices) < criteria.min_wickets:
        return []

    events: list[CollapseEvent] = []
    i = 0
    n = len(wicket_indices)
    while i + criteria.min_wickets - 1 < n:
        # Try the largest qualifying window starting at wicket i, shrinking from the
        # far end until the runs/balls constraints are satisfied (or we run out of
        # wickets to try) -- guarantees the reported window is the biggest one
        # anchored at this starting wicket, not just the first that happens to fit.
        best_end = None
        for end in range(n - 1, i + criteria.min_wickets - 2, -1):
            start_idx = wicket_indices[i]
            end_idx = wicket_indices[end]
            wickets_lost = end - i + 1
            start_score = deliveries[start_idx - 1].score_after if start_idx > 0 else 0
            end_score = deliveries[end_idx].score_after
            runs_added = end_score - start_score
            legal_balls = sum(1 for d in deliveries[start_idx : end_idx + 1] if d.is_legal_delivery)
            if runs_added <= criteria.max_runs and (
                criteria.max_legal_balls is None or legal_balls <= criteria.max_legal_balls
            ):
                best_end = end
                break

        if best_end is not None:
            start_idx = wicket_indices[i]
            end_idx = wicket_indices[best_end]
            start_score = deliveries[start_idx - 1].score_after if start_idx > 0 else 0
            players = [
                deliveries[wicket_indices[k]].player_out_display_name
                for k in range(i, best_end + 1)
                if deliveries[wicket_indices[k]].player_out_display_name
            ]
            events.append(
                CollapseEvent(
                    match_id=deliveries[0].match_id, innings_number=deliveries[0].innings_number, criteria=criteria,
                    start_over=deliveries[start_idx].over_number, end_over=deliveries[end_idx].over_number,
                    start_score=start_score, end_score=deliveries[end_idx].score_after,
                    wickets_lost=best_end - i + 1,
                    runs_added=deliveries[end_idx].score_after - start_score,
                    legal_balls=sum(1 for d in deliveries[start_idx : end_idx + 1] if d.is_legal_delivery),
                    players_dismissed=players,
                    start_wickets=deliveries[start_idx - 1].wickets_after if start_idx > 0 else 0,
                    end_wickets=deliveries[end_idx].wickets_after,
                )
            )
            i = best_end + 1  # non-overlapping: continue scanning after this collapse
        else:
            i += 1

    return events
