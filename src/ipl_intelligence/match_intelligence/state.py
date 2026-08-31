"""Delivery-level and over-level match-state reconstruction -- the foundation every
other `match_intelligence` module builds on. Reuses `deliveries_resolved`/
`dismissals_resolved`'s existing Phase 2 running-state columns
(`innings_runs_after_delivery`, `innings_wickets_after_delivery`,
`legal_ball_number`) directly; never recomputes them (CLAUDE.md rule 14).

The partnership-pair grouping (`partnership_group`) is computed here, once, via a
single vectorized SQL window-function pass (gaps-and-islands over
`{batter_id, non_striker_id}` changes) -- `partnerships.py` then just groups by it,
so the pairing logic exists in exactly one place.
"""

from __future__ import annotations

import duckdb

from ipl_intelligence.analytics.db import connect
from ipl_intelligence.analytics.phases import PHASE_OVER_RANGES
from ipl_intelligence.match_intelligence.models import DeliveryState, OverState
from ipl_intelligence.rules.overs import legal_balls_to_numeric_overs

_DELIVERY_SQL = """
WITH ordered AS (
    SELECT
        d.match_id, d.innings_number, d.delivery_id, d.delivery_index, d.over_number,
        d.delivery_sequence_in_over, d.legal_ball_number, d.is_legal_delivery,
        d.batter_id, bp.display_name AS batter_display_name,
        d.non_striker_id, np.display_name AS non_striker_display_name,
        d.bowler_id, bwp.display_name AS bowler_display_name,
        d.batter_runs, d.total_runs, d.is_wicket,
        d.innings_runs_after_delivery AS score_after,
        d.innings_wickets_after_delivery AS wickets_after,
        LEAST(d.batter_id, d.non_striker_id) || '|' || GREATEST(d.batter_id, d.non_striker_id) AS pair_key
    FROM deliveries_resolved d
    JOIN players bp ON bp.player_id = d.batter_id
    JOIN players np ON np.player_id = d.non_striker_id
    JOIN players bwp ON bwp.player_id = d.bowler_id
    WHERE d.match_id = ? AND d.innings_number = ?
),
lagged AS (
    SELECT *, LAG(pair_key) OVER (ORDER BY delivery_index) AS prev_pair_key FROM ordered
),
grouped AS (
    SELECT *,
        SUM(CASE WHEN prev_pair_key IS NULL OR pair_key != prev_pair_key THEN 1 ELSE 0 END)
            OVER (ORDER BY delivery_index) - 1 AS partnership_group
    FROM lagged
)
SELECT g.match_id, g.innings_number, g.delivery_index, g.over_number, g.delivery_sequence_in_over,
       g.legal_ball_number, g.is_legal_delivery, g.batter_id, g.batter_display_name,
       g.non_striker_id, g.non_striker_display_name, g.bowler_id, g.bowler_display_name,
       g.batter_runs, g.total_runs, g.is_wicket,
       dm.player_out_id, pop.display_name AS player_out_display_name, dm.kind AS dismissal_kind,
       g.score_after, g.wickets_after, g.partnership_group
FROM grouped g
LEFT JOIN dismissals_resolved dm ON dm.delivery_id = g.delivery_id
LEFT JOIN players pop ON pop.player_id = dm.player_out_id
ORDER BY g.delivery_index
"""


def reconstruct_innings_deliveries(
    match_id: str, innings_number: int, connection: duckdb.DuckDBPyConnection | None = None
) -> list[DeliveryState]:
    """Every delivery of one innings, in order, with full running state. Empty for an
    innings that doesn't exist (e.g. a match with fewer innings than asked) -- never
    an error, matching the rest of this project's "empty result is a valid proof"
    convention for a query with no matching rows."""

    def _query(con: duckdb.DuckDBPyConnection) -> list[DeliveryState]:
        rows = con.execute(_DELIVERY_SQL, [match_id, innings_number]).fetchall()
        columns = [
            "match_id", "innings_number", "delivery_index", "over_number", "delivery_sequence_in_over",
            "legal_ball_number", "is_legal_delivery", "batter_id", "batter_display_name",
            "non_striker_id", "non_striker_display_name", "bowler_id", "bowler_display_name",
            "batter_runs", "total_runs", "is_wicket",
            "player_out_id", "player_out_display_name", "dismissal_kind",
            "score_after", "wickets_after", "partnership_group",
        ]
        return [DeliveryState(**dict(zip(columns, row, strict=True))) for row in rows]

    if connection is not None:
        return _query(connection)
    with connect() as con:
        return _query(con)


def _phase_for_over(over_number: int) -> str:
    for phase, (lo, hi) in PHASE_OVER_RANGES.items():
        if lo <= over_number <= hi:
            return phase
    return "death" if over_number > PHASE_OVER_RANGES["death"][1] else "powerplay"


def build_over_states(
    deliveries: list[DeliveryState],
    *,
    target_runs: int | None = None,
    target_legal_balls: int | None = None,
) -> list[OverState]:
    """One `OverState` per over actually present in `deliveries` (handles a
    rain-shortened innings naturally -- there simply are fewer overs, no rescaling).
    `target_runs`/`target_legal_balls` are optional -- when given (a chase innings),
    each over also carries `required_run_rate`/`runs_required`/`balls_remaining`."""
    if not deliveries:
        return []

    is_chase = target_runs is not None and target_legal_balls is not None
    by_over: dict[int, list[DeliveryState]] = {}
    for delivery in deliveries:
        by_over.setdefault(delivery.over_number, []).append(delivery)

    results: list[OverState] = []
    cumulative_legal_balls = 0
    for over_number in sorted(by_over):
        rows = by_over[over_number]
        legal_balls_this_over = sum(1 for r in rows if r.is_legal_delivery)
        runs_this_over = sum(r.total_runs for r in rows)
        wickets_this_over = sum(1 for r in rows if r.player_out_id is not None)
        boundaries = sum(1 for r in rows if r.batter_runs in (4, 6))
        dot_balls = sum(1 for r in rows if r.is_legal_delivery and r.total_runs == 0)

        cumulative_legal_balls += legal_balls_this_over
        cumulative_runs = rows[-1].score_after
        cumulative_wickets = rows[-1].wickets_after

        run_rate = (
            cumulative_runs / legal_balls_to_numeric_overs(cumulative_legal_balls)
            if cumulative_legal_balls > 0 else None
        )
        over_run_rate = (
            runs_this_over / legal_balls_to_numeric_overs(legal_balls_this_over)
            if legal_balls_this_over > 0 else None
        )

        required_run_rate = runs_required = balls_remaining = None
        if is_chase:
            runs_required = max(target_runs - cumulative_runs, 0)
            balls_remaining = max(target_legal_balls - cumulative_legal_balls, 0)
            required_run_rate = (
                runs_required / legal_balls_to_numeric_overs(balls_remaining) if balls_remaining > 0 else None
            )

        results.append(
            OverState(
                match_id=rows[0].match_id, innings_number=rows[0].innings_number, over_number=over_number,
                legal_balls=legal_balls_this_over, runs=runs_this_over, wickets=wickets_this_over,
                boundaries=boundaries, dot_balls=dot_balls,
                cumulative_runs=cumulative_runs, cumulative_wickets=cumulative_wickets,
                cumulative_legal_balls=cumulative_legal_balls, run_rate=run_rate, over_run_rate=over_run_rate,
                required_run_rate=required_run_rate, runs_required=runs_required, balls_remaining=balls_remaining,
                phase=_phase_for_over(over_number),
            )
        )
    return results
