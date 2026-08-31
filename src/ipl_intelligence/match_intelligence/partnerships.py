"""Deterministic partnership reconstruction (docs/ANALYTICS_SPEC.md "Match-level
statistics: Partnership"). Built directly from `state.DeliveryState.partnership_group`
(a maximal run of consecutive deliveries sharing the same two-batter pair, computed
once in `state.py`'s SQL) -- grouping by an actual observed batter-pair change is more
reliable than inferring partnership boundaries from wicket intervals alone: it
correctly handles a non-striker being run out (the pair changes even though the
batter who was "in" longest didn't get out), and needs no assumption about how many
wickets an innings has.
"""

from __future__ import annotations

from ipl_intelligence.match_intelligence.models import DeliveryState, Partnership


def reconstruct_partnerships(deliveries: list[DeliveryState]) -> list[Partnership]:
    """One `Partnership` per `partnership_group` in `deliveries` (already ordered by
    `delivery_index` from `state.reconstruct_innings_deliveries`). Empty list for an
    empty `deliveries` input."""
    if not deliveries:
        return []

    groups: dict[int, list[DeliveryState]] = {}
    for delivery in deliveries:
        groups.setdefault(delivery.partnership_group, []).append(delivery)

    results: list[Partnership] = []
    previous_end_score = 0
    for group_index in sorted(groups):
        rows = groups[group_index]
        first, last = rows[0], rows[-1]

        # The pair is whichever two distinct batter_ids appear in this group (striker
        # role can rotate delivery to delivery, but the SET of two players is fixed by
        # construction of `partnership_group`).
        pair_ids: list[str] = []
        pair_names: dict[str, str] = {}
        for row in rows:
            for pid, name in ((row.batter_id, row.batter_display_name), (row.non_striker_id, row.non_striker_display_name)):
                if pid not in pair_names:
                    pair_names[pid] = name
                    pair_ids.append(pid)
        # A pair is always exactly 2 players except an innings' very first partnership
        # can only ever have exactly 2 (the two openers) and every subsequent one also
        # has exactly 2 by construction -- guarded defensively rather than assumed.
        batter_a_id, batter_b_id = (pair_ids + [None, None])[:2]

        runs_by_batter: dict[str, int] = {}
        for row in rows:
            runs_by_batter[row.batter_id] = runs_by_batter.get(row.batter_id, 0) + row.batter_runs

        runs_added = last.score_after - previous_end_score
        legal_balls = sum(1 for r in rows if r.is_legal_delivery)

        ending_wicket = last if last.player_out_id is not None else None
        # A dismissal on the group's own final delivery whose player_out_id is one of
        # this pair is what actually ended the partnership (a non-striker run-out
        # still qualifies -- `player_out_id` need not equal `batter_id`).
        ended_by_dismissal = ending_wicket is not None and ending_wicket.player_out_id in pair_names

        results.append(
            Partnership(
                match_id=first.match_id, innings_number=first.innings_number, partnership_index=group_index,
                batter_a_id=batter_a_id, batter_a_display_name=pair_names.get(batter_a_id, ""),
                batter_a_runs=runs_by_batter.get(batter_a_id, 0),
                batter_b_id=batter_b_id, batter_b_display_name=pair_names.get(batter_b_id, ""),
                batter_b_runs=runs_by_batter.get(batter_b_id, 0),
                runs=runs_added, legal_balls=legal_balls,
                start_over=first.over_number, end_over=last.over_number,
                start_score=previous_end_score, end_score=last.score_after,
                ended_by_dismissal=ended_by_dismissal,
                dismissed_player_id=ending_wicket.player_out_id if ended_by_dismissal else None,
                dismissed_player_display_name=ending_wicket.player_out_display_name if ended_by_dismissal else None,
                dismissal_kind=ending_wicket.dismissal_kind if ended_by_dismissal else None,
            )
        )
        previous_end_score = last.score_after

    return results
