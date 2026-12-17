"""Top-level orchestration: `build_match_intelligence(match_id)` -- reconstructs one
match's state exactly once (delivery/over state, partnerships, collapses, swings,
chase pressure, turning points) and composes it into the `MatchIntelligence` evidence
object every other Phase 8 consumer (visualization, the Phase 7 agent's `inspect_match`
tool) builds on. This is the "one match intelligence object -> many visualizations"
performance shape this phase requires -- callers reconstruct once, then read.

`build_match_intelligence_batch` (Phase 13) is the many-matches counterpart: a fixed
number of queries for the whole batch, then the SAME `_assemble` per match -- see
docs/DECISIONS.md "Phase 13: batched Detective scan".
"""

from __future__ import annotations

import duckdb

from ipl_intelligence.analytics.db import connect
from ipl_intelligence.analytics.matches import (
    get_match,
    get_match_batting_performances,
    get_match_bowling_performances,
    get_matches,
)
from ipl_intelligence.analytics.phases import PHASE_OVER_RANGES
from ipl_intelligence.match_intelligence.collapses import DEFAULT_CRITERIA as DEFAULT_COLLAPSE_CRITERIA
from ipl_intelligence.match_intelligence.collapses import detect_collapses
from ipl_intelligence.match_intelligence.models import (
    CollapseCriteria,
    InningsSummary,
    MatchIntelligence,
    VisualizationRecommendation,
)
from ipl_intelligence.match_intelligence.partnerships import reconstruct_partnerships
from ipl_intelligence.match_intelligence.pressure import build_chase_pressure
from ipl_intelligence.match_intelligence.state import (
    build_over_states,
    reconstruct_deliveries_for_matches,
    reconstruct_innings_deliveries,
)
from ipl_intelligence.match_intelligence.swings import DEFAULT_CRITERIA as DEFAULT_SWING_CRITERIA
from ipl_intelligence.match_intelligence.swings import detect_swings
from ipl_intelligence.match_intelligence.turning_points import build_turning_point_candidates
from ipl_intelligence.rules.overs import cricket_notation_value_to_legal_balls


def _phase_runs(deliveries, lo: int, hi: int) -> int:
    return sum(d.total_runs for d in deliveries if lo <= d.over_number <= hi)


def _recommend(mi_partial: dict) -> list[VisualizationRecommendation]:
    """Self-contained, match-intelligence-only recommendations (spec_type names only
    -- no dependency on the `visualization` package, which depends on
    `match_intelligence`, not the other way around; see docs/DECISIONS.md "Phase 8:
    visualization recommendation ownership")."""
    recs = [
        VisualizationRecommendation(
            spec_type="score_progression", title="Score progression",
            reason="Always useful for a completed match with recorded deliveries.",
        ),
        VisualizationRecommendation(
            spec_type="over_by_over_runs", title="Over-by-over runs",
            reason="Shows acceleration/slowdown directly.",
        ),
    ]
    if mi_partial["has_chase"]:
        recs.append(
            VisualizationRecommendation(
                spec_type="chase_pressure", title="Chase pressure",
                reason="This match had a run chase with a defined target.",
            )
        )
    if mi_partial["partnership_count"] > 0:
        recs.append(
            VisualizationRecommendation(
                spec_type="partnerships", title="Partnerships",
                reason="Batting partnerships were reconstructed for this match.",
            )
        )
    if mi_partial["collapse_count"] > 0:
        recs.append(
            VisualizationRecommendation(
                spec_type="collapse_highlight", title="Collapse highlight",
                reason=f"{mi_partial['collapse_count']} collapse(s) detected under the default criteria.",
            )
        )
    return recs


_INNINGS_SELECT = (
    "SELECT match_id, innings_number, batting_team, is_super_over, rules_total_runs, rules_team_wickets, "
    "legal_balls_bowled, overs_display, target_runs, target_overs FROM innings_state"
)


def _assemble(
    match_row: dict,
    innings_rows: list[tuple],
    team_ids: dict[str, str],
    deliveries_by_innings: dict[int, list],
    all_batting_perfs: list,
    all_bowling_perfs: list,
    collapse_criteria: CollapseCriteria,
    swing_criteria,
) -> MatchIntelligence:
    """Composes one match's `MatchIntelligence` from already-fetched rows -- the ONE
    place the per-innings detectors (over states, partnerships, collapses, swings,
    chase pressure, turning points) run, shared by `build_match_intelligence` and
    `build_match_intelligence_batch` so the two can never drift apart."""
    innings_summaries: list[InningsSummary] = []
    all_over_states = []
    all_partnerships = []
    all_collapses = []
    all_swings = []
    all_chase_pressure = []
    has_chase = False

    for (
        innings_number, batting_team, is_super_over, runs, wickets,
        legal_balls, overs_display, target_runs, target_overs,
    ) in innings_rows:
        deliveries = deliveries_by_innings.get(innings_number, [])
        # `target_runs`/`target_overs` come back from DuckDB as whatever numeric
        # type the source column was inferred as (float in the real dataset, but
        # normalized here defensively -- e.g. a DECIMAL would otherwise fail to
        # combine with the float arithmetic in `build_over_states`/`overs.py`).
        target_runs = int(target_runs) if target_runs is not None else None
        target_legal_balls = (
            cricket_notation_value_to_legal_balls(float(target_overs)) if target_overs is not None else None
        )
        over_states = build_over_states(deliveries, target_runs=target_runs, target_legal_balls=target_legal_balls)
        partnerships = reconstruct_partnerships(deliveries)
        collapses = detect_collapses(deliveries, collapse_criteria) if deliveries else []
        swings = detect_swings(over_states, swing_criteria) if over_states else []

        is_chase = target_runs is not None
        chase_pressure = []
        if is_chase and over_states:
            has_chase = True
            chase_pressure = build_chase_pressure(over_states, target=int(target_runs))

        all_over_states.extend(over_states)
        all_partnerships.extend(partnerships)
        all_collapses.extend(collapses)
        all_swings.extend(swings)
        all_chase_pressure.extend(chase_pressure)

        bowling_team_names = [t for t in match_row["teams"] if t != batting_team]
        bowling_team = bowling_team_names[0] if bowling_team_names else ""

        batting_perfs = [p for p in all_batting_perfs if p.innings_number == innings_number]
        bowling_perfs = [p for p in all_bowling_perfs if p.innings_number == innings_number]
        top_scorer = max(batting_perfs, key=lambda p: p.runs, default=None)
        top_bowler = max(bowling_perfs, key=lambda p: (p.wickets, -p.runs_conceded), default=None) if bowling_perfs else None

        pp_lo, pp_hi = PHASE_OVER_RANGES["powerplay"]
        mid_lo, mid_hi = PHASE_OVER_RANGES["middle"]
        death_lo, death_hi = PHASE_OVER_RANGES["death"]

        innings_summaries.append(
            InningsSummary(
                innings_number=innings_number,
                batting_team_id=team_ids.get(batting_team), batting_team=batting_team,
                bowling_team_id=team_ids.get(bowling_team), bowling_team=bowling_team,
                is_super_over=is_super_over, runs=runs, wickets=wickets,
                legal_balls_bowled=legal_balls, overs_display=overs_display,
                target_runs=int(target_runs) if target_runs is not None else None,
                target_legal_balls=target_legal_balls, is_chase=is_chase,
                chase_successful=(runs >= target_runs) if is_chase else None,
                powerplay_runs=_phase_runs(deliveries, pp_lo, pp_hi),
                middle_runs=_phase_runs(deliveries, mid_lo, mid_hi),
                death_runs=_phase_runs(deliveries, death_lo, death_hi),
                top_scorer=top_scorer, top_bowler=top_bowler,
            )
        )

    turning_points = build_turning_point_candidates(
        collapses=all_collapses, swings=all_swings, partnerships=all_partnerships, chase_pressure=all_chase_pressure,
    )
    recommendations = _recommend(
        {"has_chase": has_chase, "partnership_count": len(all_partnerships), "collapse_count": len(all_collapses)}
    )

    return MatchIntelligence(
        match_id=match_row["match_id"], season_raw=match_row["season_raw"], start_date=match_row["start_date"],
        venue_id=match_row["venue_id"], venue_display_name=match_row["venue_display_name"],
        teams=match_row["teams"], toss_winner=match_row["toss_winner"], toss_decision=match_row["toss_decision"],
        winner=match_row["winner"], eliminator_winner=match_row["eliminator_winner"],
        win_by_runs=match_row["win_by_runs"], win_by_wickets=match_row["win_by_wickets"],
        result_special=match_row["result_special"], dls_applied=match_row["dls_applied"],
        innings=innings_summaries, over_states=all_over_states, partnerships=all_partnerships,
        collapses=all_collapses, swings=all_swings, chase_pressure=all_chase_pressure,
        turning_points=turning_points, visualization_recommendations=recommendations,
    )


def build_match_intelligence(
    match_id: str,
    connection: duckdb.DuckDBPyConnection | None = None,
    *,
    collapse_criteria: CollapseCriteria = DEFAULT_COLLAPSE_CRITERIA,
    swing_criteria=DEFAULT_SWING_CRITERIA,
) -> MatchIntelligence:
    """Reconstructs one match end to end. Raises `MatchNotFoundError` for an unknown
    `match_id` (the same error `analytics.matches.get_match` raises -- never silently
    returns a partial/empty object for a nonexistent match)."""

    def _build(con: duckdb.DuckDBPyConnection) -> MatchIntelligence:
        match_row = get_match(match_id, connection=con)  # raises MatchNotFoundError if unknown

        innings_rows = [
            r[1:] for r in con.execute(_INNINGS_SELECT + " WHERE match_id = ? ORDER BY innings_number", [match_id]).fetchall()
        ]

        team_ids: dict[str, str] = dict(
            con.execute("SELECT raw_name, team_id FROM teams WHERE raw_name = ANY(?)", [match_row["teams"]]).fetchall()
        )

        # Fetched once for the whole match (not per innings) -- avoids an N+1 query
        # pattern re-scanning the same match's deliveries/dismissals for every innings.
        all_batting_perfs = get_match_batting_performances(match_id, connection=con)
        all_bowling_perfs = get_match_bowling_performances(match_id, connection=con)
        deliveries_by_innings = {r[0]: reconstruct_innings_deliveries(match_id, r[0], connection=con) for r in innings_rows}
        return _assemble(
            match_row, innings_rows, team_ids, deliveries_by_innings, all_batting_perfs, all_bowling_perfs,
            collapse_criteria, swing_criteria,
        )

    if connection is not None:
        return _build(connection)
    with connect() as con:
        return _build(con)


def build_match_intelligence_batch(
    match_ids: list[str],
    connection: duckdb.DuckDBPyConnection,
    *,
    collapse_criteria: CollapseCriteria = DEFAULT_COLLAPSE_CRITERIA,
    swing_criteria=DEFAULT_SWING_CRITERIA,
) -> dict[str, MatchIntelligence]:
    """`match_id -> MatchIntelligence` for many matches using a FIXED number of
    queries (matches, innings, teams, one batched delivery reconstruction) instead of
    ~6 per match -- for scans over many matches (Phase 13's Detective). Every detector
    runs through the same `_assemble` as `build_match_intelligence`, so collapses/
    swings/partnerships/chase pressure/turning points are identical (pinned by
    tests/unit/test_match_intelligence_match.py).

    One documented difference: `InningsSummary.top_scorer`/`top_bowler` are left
    `None` (both fields are optional) -- the per-match batting/bowling performance
    queries were measured at ~40ms per match, and no batch consumer reads them; a
    caller that needs them uses `build_match_intelligence`. Unknown ids are skipped
    (absent from the result), never raised for."""
    if not match_ids:
        return {}
    match_rows = get_matches(match_ids, connection=connection)
    innings_by_match: dict[str, list[tuple]] = {}
    for r in connection.execute(
        _INNINGS_SELECT + " WHERE match_id IN (SELECT unnest(?)) ORDER BY match_id, innings_number", [list(match_ids)]
    ).fetchall():
        innings_by_match.setdefault(r[0], []).append(r[1:])
    team_ids: dict[str, str] = dict(connection.execute("SELECT raw_name, team_id FROM teams").fetchall())
    deliveries = reconstruct_deliveries_for_matches(list(match_rows), connection)

    out: dict[str, MatchIntelligence] = {}
    for match_id in match_ids:
        match_row = match_rows.get(match_id)
        if match_row is None:
            continue
        innings_rows = innings_by_match.get(match_id, [])
        deliveries_by_innings = {r[0]: deliveries.get((match_id, r[0]), []) for r in innings_rows}
        out[match_id] = _assemble(
            match_row, innings_rows, team_ids, deliveries_by_innings, [], [], collapse_criteria, swing_criteria,
        )
    return out
