"""Bounded temporal/state primitives (brief section 16/17) -- evaluates one
`Checkpoint` against an innings' or a batter's ball-by-ball progression.

Team-level state reads `deliveries_resolved`'s Phase 2 running-state columns
(`innings_runs_after_delivery`, `innings_wickets_after_delivery`) directly -- the same
columns `match_intelligence.state.reconstruct_innings_deliveries` exposes as
`score_after`/`wickets_after` (CLAUDE.md rule 14: never recomputed). A batter's own
progression uses the same `counts_as_batter_ball` column
`analytics.batting.list_batting_innings` uses, not an approximation.

Both are fetched in ONE query for a whole candidate set (`innings_ball_states`,
`batter_progressions`) rather than per innings -- measured in docs/DECISIONS.md
"Phase 13: batched Detective scan".

Deliberately NOT a general temporal language -- only `model.Checkpoint`'s fixed fields.
"""

from __future__ import annotations

from typing import NamedTuple

import duckdb

from ipl_intelligence.search.model import Checkpoint


class BallState(NamedTuple):
    """The running team state after one delivery (attribute names match
    `match_intelligence.models.DeliveryState`, so either can be evaluated here)."""

    over_number: int
    score_after: int
    wickets_after: int


def innings_ball_states(keys: list[tuple[str, int]], connection: duckdb.DuckDBPyConnection) -> dict[tuple[str, int], list[BallState]]:
    """`(match_id, innings_number) -> [BallState, ...]` in delivery order, one query."""
    out: dict[tuple[str, int], list[BallState]] = {}
    if not keys:
        return out
    rows = connection.execute(
        """
        SELECT d.match_id, d.innings_number, d.over_number, d.innings_runs_after_delivery, d.innings_wickets_after_delivery
        FROM deliveries_resolved d
        JOIN (SELECT unnest(?) AS m, unnest(?) AS i) k ON d.match_id = k.m AND d.innings_number = k.i
        ORDER BY d.match_id, d.innings_number, d.delivery_index
        """,
        [[k[0] for k in keys], [k[1] for k in keys]],
    ).fetchall()
    for match_id, innings_number, over_number, score, wickets in rows:
        out.setdefault((match_id, innings_number), []).append(BallState(over_number, score, wickets))
    return out


def wickets_before_score(deliveries, score: int) -> int:
    """Wickets lost strictly before the team's cumulative score first reached
    `score`. A wicket on the very delivery that reaches `score` does NOT count
    (it fell at, not before, that score). If the innings never reached `score`, every
    wicket fell before it, so the final wicket count is returned."""
    wickets = 0
    for d in deliveries:
        if d.score_after >= score:
            return wickets
        wickets = d.wickets_after
    return wickets


def _state_after_over(deliveries, over_number: int):
    """The last delivery at or before the end of 0-indexed `over_number` -- for an
    innings that ended earlier, its final state. `None` if no delivery qualifies."""
    last = None
    for d in deliveries:
        if d.over_number > over_number:
            break
        last = d
    return last


def score_after_over(deliveries, over_number: int) -> int | None:
    state = _state_after_over(deliveries, over_number)
    return state.score_after if state else None


def wickets_after_over(deliveries, over_number: int) -> int | None:
    state = _state_after_over(deliveries, over_number)
    return state.wickets_after if state else None


def _series_from_rows(rows) -> list[tuple[int, int, float | None]]:
    series: list[tuple[int, int, float | None]] = []
    balls = 0
    runs = 0
    for counts_as_ball, batter_runs in rows:
        runs += batter_runs
        if counts_as_ball:
            balls += 1
        sr = (runs / balls * 100) if balls > 0 else None
        series.append((balls, runs, sr))
    return series


def batter_progression(
    match_id: str, innings_number: int, batter_id: str, connection: duckdb.DuckDBPyConnection
) -> list[tuple[int, int, float | None]]:
    """One `(cumulative_balls_faced, cumulative_runs, strike_rate)` row per delivery
    this batter faced, in order (a wide never counts as a ball faced, but a no-ball
    does -- see docs/DATA_MODEL.md)."""
    return batter_progressions([(match_id, innings_number, batter_id)], connection).get((match_id, innings_number, batter_id), [])


def batter_progressions(
    keys: list[tuple[str, int, str]], connection: duckdb.DuckDBPyConnection
) -> dict[tuple[str, int, str], list[tuple[int, int, float | None]]]:
    """Batched `batter_progression` -- one query for every `(match_id,
    innings_number, batter_id)` in `keys`."""
    if not keys:
        return {}
    rows = connection.execute(
        """
        SELECT d.match_id, d.innings_number, d.batter_id, d.counts_as_batter_ball, d.batter_runs
        FROM deliveries_resolved d
        JOIN (SELECT unnest(?) AS m, unnest(?) AS i, unnest(?) AS b) k
          ON d.match_id = k.m AND d.innings_number = k.i AND d.batter_id = k.b
        ORDER BY d.match_id, d.innings_number, d.batter_id, d.delivery_index
        """,
        [[k[0] for k in keys], [k[1] for k in keys], [k[2] for k in keys]],
    ).fetchall()
    grouped: dict[tuple[str, int, str], list] = {}
    for match_id, innings_number, batter_id, counts_as_ball, batter_runs in rows:
        grouped.setdefault((match_id, innings_number, batter_id), []).append((counts_as_ball, batter_runs))
    return {k: _series_from_rows(v) for k, v in grouped.items()}


def value_at_checkpoint(series: list[tuple[int, int, float | None]], after_balls: int) -> tuple[int, int, float | None] | None:
    """The last progression row with `cumulative_balls_faced <= after_balls` -- `None`
    if the batter never reached that many balls (checkpoint not reached, not a zero)."""
    if not series or series[-1][0] < after_balls:
        return None
    matches = [row for row in series if row[0] <= after_balls]
    return matches[-1] if matches else None


def evaluate_checkpoint_field(
    field: str, checkpoint: Checkpoint, deliveries, batter_series: list[tuple[int, int, float | None]] | None = None,
    target_runs: int | None = None,
) -> float | int | None:
    """What `field` was at `checkpoint` -- the single place `executor.py` asks this.
    Returns `None` when the checkpoint was never reached or the field has no meaning
    there (never a fabricated 0). `after_over` and `at_over` both mean "at the end of
    that 0-indexed over"."""
    over = checkpoint.after_over if checkpoint.after_over is not None else checkpoint.at_over
    if checkpoint.before_score is not None and field == "wickets":
        return wickets_before_score(deliveries, checkpoint.before_score)
    if over is not None:
        if field == "runs":
            return score_after_over(deliveries, over)
        if field == "wickets":
            return wickets_after_over(deliveries, over)
        if field == "runs_required" and target_runs is not None:
            score = score_after_over(deliveries, over)
            return max(target_runs - score, 0) if score is not None else None
    if checkpoint.after_balls is not None and field in ("strike_rate", "runs") and batter_series is not None:
        row = value_at_checkpoint(batter_series, checkpoint.after_balls)
        if row is None:
            return None
        _balls, runs, sr = row
        return sr if field == "strike_rate" else runs
    return None


def required_run_rate_ever_reached(over_states, op_ge: bool, threshold: float) -> bool:
    """Existential check for "required rate crossed N" (no checkpoint given) --
    `over_states` is a `MatchIntelligence.over_states`-shaped list for one chase
    innings."""
    for over in over_states:
        if over.required_run_rate is None:
            continue
        if (op_ge and over.required_run_rate >= threshold) or (not op_ge and over.required_run_rate <= threshold):
            return True
    return False
