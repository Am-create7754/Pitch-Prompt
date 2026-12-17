"""Deterministic evidence composition -- turns already-computed `match_intelligence`
data into compact `EvidenceItem`s (this phase's requirement 6/7: compose, never
recompute; keep evidence compact rather than dumping raw delivery data). Every
`add_*_evidence` function appends to an `EvidenceCollector` and returns the items it
added, so a template (`templates.py`) can both attach them to findings and reference
their `evidence_id`s.
"""

from __future__ import annotations

from ipl_intelligence.investigation.models import EvidenceItem
from ipl_intelligence.investigation.rankings import largest_required_rate_increase, phase_breakdown
from ipl_intelligence.match_intelligence.models import MatchIntelligence


class EvidenceCollector:
    """Assigns stable, sequential `evidence_id`s ("E1", "E2", ...) as evidence is
    added -- the single place IDs are generated, so two templates never collide."""

    def __init__(self, match_id: str) -> None:
        self.match_id = match_id
        self.items: list[EvidenceItem] = []

    def add(
        self,
        evidence_type: str,
        *,
        innings_number: int | None = None,
        over_range: tuple[int, int] | None = None,
        entities: list[str] | None = None,
        values: dict | None = None,
        source_tool: str,
        significance: str | None = None,
        visualization_ref: str | None = None,
        highlight_range: tuple[float, float] | None = None,
    ) -> EvidenceItem:
        item = EvidenceItem(
            evidence_id=f"E{len(self.items) + 1}", evidence_type=evidence_type, match_id=self.match_id,
            innings_number=innings_number, over_range=over_range, entities=entities or [], values=values or {},
            source_tool=source_tool, significance=significance, visualization_ref=visualization_ref,
            highlight_range=highlight_range,
        )
        self.items.append(item)
        return item


def add_collapse_evidence(collector: EvidenceCollector, mi: MatchIntelligence, innings_number: int | None = None) -> list[EvidenceItem]:
    added = []
    for c in mi.collapses:
        if innings_number is not None and c.innings_number != innings_number:
            continue
        added.append(
            collector.add(
                "COLLAPSE", innings_number=c.innings_number, over_range=(c.start_over, c.end_over),
                entities=list(c.players_dismissed),
                values={
                    "wickets_lost": c.wickets_lost, "runs_added": c.runs_added, "legal_balls": c.legal_balls,
                    "start_score": c.start_score, "end_score": c.end_score, "criteria": c.criteria.label(),
                },
                source_tool="match_intelligence.collapses.detect_collapses",
                significance=f"{c.wickets_lost} wickets fell for {c.runs_added} runs between overs "
                             f"{c.start_over}-{c.end_over} (detected under: {c.criteria.label()}).",
                visualization_ref="collapse_highlight", highlight_range=(float(c.start_over), float(c.end_over)),
            )
        )
    return added


def add_partnership_evidence(
    collector: EvidenceCollector, mi: MatchIntelligence, innings_number: int | None = None, top_n: int = 5
) -> list[EvidenceItem]:
    partnerships = sorted(
        (p for p in mi.partnerships if innings_number is None or p.innings_number == innings_number),
        key=lambda p: -p.runs,
    )[:top_n]
    added = []
    for p in partnerships:
        added.append(
            collector.add(
                "PARTNERSHIP", innings_number=p.innings_number, over_range=(p.start_over, p.end_over),
                entities=[p.batter_a_display_name, p.batter_b_display_name],
                values={
                    "runs": p.runs, "legal_balls": p.legal_balls, "start_score": p.start_score, "end_score": p.end_score,
                    "ended_by_dismissal": p.ended_by_dismissal, "dismissed_player": p.dismissed_player_display_name,
                    "dismissal_kind": p.dismissal_kind,
                },
                source_tool="match_intelligence.partnerships.reconstruct_partnerships",
                significance=f"{p.batter_a_display_name} & {p.batter_b_display_name} added {p.runs} runs off "
                             f"{p.legal_balls} balls (overs {p.start_over}-{p.end_over}).",
                visualization_ref="partnerships", highlight_range=(float(p.start_over), float(p.end_over)),
            )
        )
    return added


def add_chase_pressure_evidence(collector: EvidenceCollector, mi: MatchIntelligence) -> list[EvidenceItem]:
    """Compact by design (this phase's cost/token-efficiency requirement): the start
    point, the single biggest required-rate jump, and the end point -- not all ~20
    per-over pressure points."""
    points = mi.chase_pressure
    if not points:
        return []
    added = []
    first = points[0]
    added.append(
        collector.add(
            "CHASE_PRESSURE", innings_number=first.innings_number, over_range=(first.over_number, first.over_number),
            values={
                "score": first.score, "runs_required": first.runs_required,
                "legal_balls_remaining": first.legal_balls_remaining, "required_run_rate": first.required_run_rate,
            },
            source_tool="match_intelligence.pressure.build_chase_pressure",
            significance=f"Chase began over {first.over_number}: {first.runs_required} required off "
                         f"{first.legal_balls_remaining} balls.",
            visualization_ref="chase_pressure", highlight_range=(float(first.over_number), float(first.over_number)),
        )
    )

    spike = largest_required_rate_increase(mi)
    if spike:
        before, after = spike
        added.append(
            collector.add(
                "CHASE_PRESSURE", innings_number=before.innings_number, over_range=(before.over_number, after.over_number),
                values={
                    "rrr_before": before.required_run_rate, "rrr_after": after.required_run_rate,
                    "score_before": before.score, "score_after": after.score,
                    "wickets_remaining_after": after.wickets_remaining,
                },
                source_tool="match_intelligence.pressure.build_chase_pressure",
                significance=f"Required run rate rose from {before.required_run_rate:.1f} to "
                             f"{after.required_run_rate:.1f} between overs {before.over_number}-{after.over_number}.",
                visualization_ref="chase_pressure", highlight_range=(float(before.over_number), float(after.over_number)),
            )
        )

    last = points[-1]
    added.append(
        collector.add(
            "CHASE_PRESSURE", innings_number=last.innings_number, over_range=(last.over_number, last.over_number),
            values={"score": last.score, "runs_required": last.runs_required, "wickets_remaining": last.wickets_remaining},
            source_tool="match_intelligence.pressure.build_chase_pressure",
            significance=(
                f"Chase ended over {last.over_number}: {last.runs_required} runs still required, "
                f"{last.wickets_remaining} wickets in hand."
                if last.runs_required > 0
                else f"Target reached by over {last.over_number} with {last.wickets_remaining} wickets in hand."
            ),
            visualization_ref="chase_pressure", highlight_range=(float(last.over_number), float(last.over_number)),
        )
    )
    return added


def add_turning_point_evidence(collector: EvidenceCollector, mi: MatchIntelligence, top_n: int = 5) -> list[EvidenceItem]:
    """Wraps `mi.turning_points` directly -- every candidate is already fully
    evidenced by Phase 8; this only re-shapes it into the `EvidenceItem` contract, it
    never invents an additional one (this phase's requirement 15)."""
    added = []
    for tp in mi.turning_points[:top_n]:
        added.append(
            collector.add(
                "TURNING_POINT", innings_number=tp.innings_number, over_range=(tp.start_over, tp.end_over),
                entities=list(tp.evidence.players_involved), values=tp.evidence.model_dump(exclude_none=True) | {"kind": tp.kind},
                source_tool="match_intelligence.turning_points.build_turning_point_candidates",
                significance=tp.description, visualization_ref="score_progression",
                highlight_range=(float(tp.start_over), float(tp.end_over)),
            )
        )
    return added


def add_phase_evidence(collector: EvidenceCollector, mi: MatchIntelligence, innings_number: int) -> EvidenceItem | None:
    stats = phase_breakdown(mi, innings_number)
    if stats is None:
        return None
    return collector.add(
        "PHASE_COMPARISON", innings_number=innings_number, values=stats,
        source_tool="investigation.rankings.phase_breakdown",
        significance=f"Powerplay {stats['powerplay']['runs']}, Middle {stats['middle']['runs']}, "
                     f"Death {stats['death']['runs']}.",
        visualization_ref="phase_comparison",
    )


def add_over_evidence(collector: EvidenceCollector, mi: MatchIntelligence, innings_number: int | None = None, top_n: int = 2) -> list[EvidenceItem]:
    overs = sorted(
        (o for o in mi.over_states if innings_number is None or o.innings_number == innings_number),
        key=lambda o: -o.runs,
    )[:top_n]
    added = []
    for o in overs:
        added.append(
            collector.add(
                "OVER", innings_number=o.innings_number, over_range=(o.over_number, o.over_number),
                values={"runs": o.runs, "wickets": o.wickets, "boundaries": o.boundaries, "dot_balls": o.dot_balls},
                source_tool="match_intelligence.state.build_over_states",
                significance=f"Over {o.over_number}: {o.runs} runs ({o.boundaries} boundaries, {o.wickets} wicket(s)).",
                visualization_ref="over_by_over_runs", highlight_range=(float(o.over_number), float(o.over_number) + 1),
            )
        )
    return added


def add_player_performance_evidence(collector: EvidenceCollector, mi: MatchIntelligence, innings_number: int | None = None) -> list[EvidenceItem]:
    added = []
    for innings in mi.innings:
        if innings_number is not None and innings.innings_number != innings_number:
            continue
        if innings.top_scorer:
            s = innings.top_scorer
            added.append(
                collector.add(
                    "PLAYER_PERFORMANCE", innings_number=innings.innings_number, entities=[s.display_name],
                    values={"runs": s.runs, "balls_faced": s.balls_faced, "strike_rate": s.strike_rate},
                    source_tool="analytics.matches.get_match_batting_performances",
                    significance=f"{s.display_name} top-scored with {s.runs} off {s.balls_faced} balls.",
                )
            )
        if innings.top_bowler:
            b = innings.top_bowler
            added.append(
                collector.add(
                    "PLAYER_PERFORMANCE", innings_number=innings.innings_number, entities=[b.display_name],
                    values={"wickets": b.wickets, "runs_conceded": b.runs_conceded, "economy": b.economy},
                    source_tool="analytics.matches.get_match_bowling_performances",
                    significance=f"{b.display_name} took {b.wickets}/{b.runs_conceded}.",
                )
            )
    return added
