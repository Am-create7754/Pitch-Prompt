"""Deterministic investigation templates -- one function per `InvestigationType`,
each composing evidence (`evidence.py`) and deterministic rankings (`rankings.py`)
into a fully-grounded `InvestigationResult` with NO AI call. This is the
"deterministic-first" path (this phase's requirement 11): whenever the planner can
confidently classify a question, it runs the matching template directly, and the
result is *also* what an AI-assisted investigation falls back to if it needs a safer,
already-grounded answer to work from (this phase's requirement 32).

Every `Finding.claim` uses evidence-based, non-causal language ("a major factor",
"coincided with", "contributed significantly") -- never unqualified strict causal
language ("the reason was") and never a counterfactual (this phase's requirements
13/22; see docs/AI_BOUNDARIES.md "Phase 9").
"""

from __future__ import annotations

from ipl_intelligence.investigation.evidence import (
    EvidenceCollector,
    add_chase_pressure_evidence,
    add_collapse_evidence,
    add_over_evidence,
    add_partnership_evidence,
    add_phase_evidence,
    add_player_performance_evidence,
    add_turning_point_evidence,
)
from ipl_intelligence.investigation.models import EvidenceItem, Finding, InvestigationResult, InvestigationType
from ipl_intelligence.investigation.rankings import (
    biggest_partnership,
    classify_strength,
    compare_phases,
    effective_loser,
    effective_winner,
    largest_collapse,
)
from ipl_intelligence.match_intelligence.models import InningsSummary, MatchIntelligence, VisualizationRecommendation


def _team_innings(mi: MatchIntelligence, team_display_name: str) -> InningsSummary | None:
    return next((i for i in mi.innings if i.batting_team == team_display_name and not i.is_super_over), None)


def _other_innings(mi: MatchIntelligence, innings_number: int) -> InningsSummary | None:
    return next((i for i in mi.innings if i.innings_number != innings_number and not i.is_super_over), None)




def _rec(spec_type: str, title: str, reason: str) -> VisualizationRecommendation:
    return VisualizationRecommendation(spec_type=spec_type, title=title, reason=reason)


def _finding(findings: list[Finding], claim: str, evidence_ids: list[str], limitations: str | None = None, ref: EvidenceItem | None = None) -> Finding:
    finding = Finding(
        finding_id=f"F{len(findings) + 1}", claim=claim, evidence_ids=evidence_ids,
        strength=classify_strength(len(evidence_ids)), limitations=limitations,
        visualization_ref=ref.visualization_ref if ref else None, highlight_range=ref.highlight_range if ref else None,
    )
    findings.append(finding)
    return finding


def _compose_conclusion(lead: str, findings: list[Finding], fallback: str) -> str:
    if not findings:
        return fallback
    strong = [f for f in findings if f.strength in ("strong", "moderate")] or findings
    sentences = [lead] + [f.claim for f in strong[:3]]
    return " ".join(sentences)


# ---------------------------------------------------------------------------
# MATCH_EXPLANATION -- "What happened in this match?"
# ---------------------------------------------------------------------------


def build_match_explanation(mi: MatchIntelligence, question: str, *, team_focus: str | None = None, innings_focus: int | None = None) -> InvestigationResult:
    collector = EvidenceCollector(mi.match_id)
    findings: list[Finding] = []
    limitations: list[str] = []

    for innings in mi.innings:
        if innings.is_super_over:
            continue
        phase_item = add_phase_evidence(collector, mi, innings.innings_number)
        if phase_item:
            _finding(findings, f"{innings.batting_team} scored {innings.runs}/{innings.wickets} in {innings.overs_display} overs -- {phase_item.significance}", [phase_item.evidence_id], ref=phase_item)

    collapse_items = add_collapse_evidence(collector, mi)
    if collapse_items:
        for item in collapse_items:
            _finding(findings, f"A batting collapse contributed to this innings' shape: {item.significance}", [item.evidence_id], ref=item)
    else:
        limitations.append("No collapse detected under the default criteria in either innings.")

    partnership_items = add_partnership_evidence(collector, mi, top_n=2)
    for item in partnership_items:
        _finding(findings, f"A key partnership: {item.significance}", [item.evidence_id], ref=item)

    tp_items = add_turning_point_evidence(collector, mi, top_n=3)
    for item in tp_items:
        _finding(findings, item.significance, [item.evidence_id], ref=item)

    over_items = add_over_evidence(collector, mi, top_n=1)
    for item in over_items:
        _finding(findings, f"The highest-scoring over of the match: {item.significance}", [item.evidence_id], ref=item)

    add_player_performance_evidence(collector, mi)

    if mi.winner:
        margin = f" by {int(mi.win_by_runs)} runs" if mi.win_by_runs else (f" by {int(mi.win_by_wickets)} wickets" if mi.win_by_wickets else "")
        lead = f"{mi.winner} won{margin}."
    elif mi.result_special == "tie" and mi.eliminator_winner:
        lead = f"This match was tied in regulation and resolved by a Super Over, won by {mi.eliminator_winner}."
    elif mi.result_special:
        lead = f"This match ended in a {mi.result_special}."
    else:
        lead = f"{' vs '.join(mi.teams)}."

    conclusion = _compose_conclusion(lead, findings, lead)
    viz = [
        _rec("score_progression", "Score progression", "Shows both innings side by side, including wickets."),
        _rec("over_by_over_runs", "Over-by-over runs", "Shows where scoring accelerated or slowed."),
    ]
    if collapse_items:
        viz.append(_rec("collapse_highlight", "Collapse highlight", "Highlights the detected collapse region(s)."))
    if partnership_items:
        viz.append(_rec("partnerships", "Partnerships", "Shows every reconstructed partnership."))

    return InvestigationResult(
        investigation_type=InvestigationType.MATCH_EXPLANATION, match_id=mi.match_id, team_focus=team_focus,
        innings_focus=innings_focus, question=question, route="deterministic", conclusion=conclusion,
        findings=findings, evidence=collector.items, limitations=limitations, visualization_recommendations=viz,
    )


# ---------------------------------------------------------------------------
# LOSS_ANALYSIS -- "Why did RCB lose?"
# ---------------------------------------------------------------------------


def build_loss_analysis(mi: MatchIntelligence, question: str, *, team_focus: str | None = None, innings_focus: int | None = None) -> InvestigationResult:
    collector = EvidenceCollector(mi.match_id)
    findings: list[Finding] = []
    limitations: list[str] = []

    winner = effective_winner(mi)
    if team_focus and winner is not None and team_focus == winner:
        # A team_focus was explicitly given, but it's actually the (possibly
        # Super-Over-resolved) winner -- never fabricate a loss narrative for the
        # winning side; say so honestly instead.
        note = f"{team_focus} won this match" + (
            " (via the Super Over, after a regulation tie)." if mi.winner is None and mi.eliminator_winner == team_focus else "."
        )
        return InvestigationResult(
            investigation_type=InvestigationType.LOSS_ANALYSIS, match_id=mi.match_id, team_focus=team_focus,
            innings_focus=innings_focus, question=question, route="deterministic",
            conclusion=f"{team_focus} did not lose this match -- {note}", findings=findings, evidence=collector.items,
            limitations=[note], visualization_recommendations=[],
        )

    losing_team = team_focus or effective_loser(mi)
    losing_innings = _team_innings(mi, losing_team) if losing_team else None

    if losing_innings is None:
        limitations.append(
            f"Could not identify {losing_team or 'the losing team'}'s innings in this match -- "
            f"this match may have no recorded winner (e.g. an unresolved tie or no result)."
        )
        conclusion = "This match's result doesn't identify a clear loser to investigate (an unresolved tie or no-result)."
        return InvestigationResult(
            investigation_type=InvestigationType.LOSS_ANALYSIS, match_id=mi.match_id, team_focus=team_focus,
            innings_focus=innings_focus, question=question, route="deterministic", conclusion=conclusion,
            findings=findings, evidence=collector.items, limitations=limitations, visualization_recommendations=[],
        )

    winning_innings = _other_innings(mi, losing_innings.innings_number)

    collapse_items = add_collapse_evidence(collector, mi, losing_innings.innings_number)
    if collapse_items:
        biggest = max(collapse_items, key=lambda e: e.values["wickets_lost"])
        _finding(findings, f"A collapse was a major factor: {biggest.significance}", [biggest.evidence_id], ref=biggest)
    else:
        limitations.append(f"No collapse detected in {losing_team}'s innings under the default criteria.")

    if winning_innings:
        losing_phase = add_phase_evidence(collector, mi, losing_innings.innings_number)
        winning_phase = add_phase_evidence(collector, mi, winning_innings.innings_number)
        diffs = compare_phases(mi, winning_innings.innings_number, losing_innings.innings_number)
        if diffs and losing_phase and winning_phase:
            worst_phase = max(diffs, key=lambda p: diffs[p]["runs_diff"])
            d = diffs[worst_phase]
            if d["runs_diff"] > 0:
                wicket_clause = f" while losing {d['wickets_diff']} more wicket(s)" if d["wickets_diff"] > 0 else ""
                _finding(
                    findings,
                    f"{winning_innings.batting_team} scored {d['runs_diff']} more runs than {losing_team} "
                    f"during the {worst_phase} phase{wicket_clause}, a significant contributing difference.",
                    [losing_phase.evidence_id, winning_phase.evidence_id],
                )

    if losing_innings.is_chase:
        pressure_items = add_chase_pressure_evidence(collector, mi)
        spike_item = next((e for e in pressure_items if "rrr_before" in e.values), None)
        if spike_item:
            _finding(
                findings,
                f"The chase came under significant pressure: {spike_item.significance}",
                [spike_item.evidence_id], ref=spike_item,
            )

    tp_items = add_turning_point_evidence(collector, mi, top_n=3)
    tp_in_losing_innings = [e for e in tp_items if e.innings_number == losing_innings.innings_number]
    if tp_in_losing_innings:
        top_tp = tp_in_losing_innings[0]
        _finding(findings, f"Contributing turning point: {top_tp.significance}", [top_tp.evidence_id], ref=top_tp)

    lead = f"{losing_team} lost this match" + (" primarily due to the following measurable factors:" if findings else ".")
    conclusion = _compose_conclusion(lead, findings, f"{losing_team} lost, but the available evidence doesn't strongly isolate one factor.")

    viz = [
        _rec("score_progression", "Score progression", "Shows how the deficit developed."),
        _rec("phase_comparison", "Phase comparison", f"Compares {losing_team}'s phase performance against the opponent."),
    ]
    if collapse_items:
        viz.append(_rec("collapse_highlight", "Collapse highlight", "Highlights the detected collapse."))
    if losing_innings.is_chase:
        viz.append(_rec("chase_pressure", "Chase pressure", "Shows the required-rate evolution."))

    return InvestigationResult(
        investigation_type=InvestigationType.LOSS_ANALYSIS, match_id=mi.match_id, team_focus=losing_team,
        innings_focus=losing_innings.innings_number, question=question, route="deterministic", conclusion=conclusion,
        findings=findings, evidence=collector.items, limitations=limitations, visualization_recommendations=viz,
    )


# ---------------------------------------------------------------------------
# CHASE_ANALYSIS -- "Where did the chase go wrong?" / "How did they pull it off?"
# ---------------------------------------------------------------------------


def build_chase_analysis(mi: MatchIntelligence, question: str, *, team_focus: str | None = None, innings_focus: int | None = None) -> InvestigationResult:
    collector = EvidenceCollector(mi.match_id)
    findings: list[Finding] = []
    limitations: list[str] = []

    chase_innings = next((i for i in mi.innings if i.is_chase and not i.is_super_over), None)
    if innings_focus is not None:
        chase_innings = next((i for i in mi.innings if i.innings_number == innings_focus), chase_innings)

    if chase_innings is None:
        limitations.append("This match had no run chase (no second-innings target).")
        return InvestigationResult(
            investigation_type=InvestigationType.CHASE_ANALYSIS, match_id=mi.match_id, team_focus=team_focus,
            innings_focus=innings_focus, question=question, route="deterministic",
            conclusion="This match had no run chase to investigate.", findings=findings, evidence=collector.items,
            limitations=limitations, visualization_recommendations=[],
        )

    successful = bool(chase_innings.chase_successful)
    pressure_items = add_chase_pressure_evidence(collector, mi)
    for item in pressure_items:
        _finding(findings, item.significance, [item.evidence_id], ref=item)

    partnership_items = add_partnership_evidence(collector, mi, chase_innings.innings_number, top_n=3)
    if partnership_items:
        biggest = partnership_items[0]
        verb = "underpinned the chase" if successful else "was the platform, but ultimately wasn't enough"
        _finding(findings, f"The largest partnership ({biggest.significance}) {verb}.", [biggest.evidence_id], ref=biggest)

    collapse_items = add_collapse_evidence(collector, mi, chase_innings.innings_number)
    if collapse_items:
        for item in collapse_items:
            _finding(findings, f"A collapse disrupted the chase: {item.significance}", [item.evidence_id], ref=item)

    tp_items = [e for e in add_turning_point_evidence(collector, mi, top_n=5) if e.innings_number == chase_innings.innings_number]
    if tp_items:
        _finding(findings, tp_items[0].significance, [tp_items[0].evidence_id], ref=tp_items[0])

    if successful:
        lead = f"{chase_innings.batting_team} successfully chased {chase_innings.target_runs}."
    else:
        lead = f"{chase_innings.batting_team} fell short of {chase_innings.target_runs}."
    conclusion = _compose_conclusion(lead, findings, lead)

    viz = [
        _rec("chase_pressure", "Chase pressure", "Required run rate, current run rate, and wickets remaining."),
        _rec("score_progression", "Score progression", "The chase's progress against the target line."),
    ]
    if partnership_items:
        viz.append(_rec("partnerships", "Partnerships", "The partnerships that shaped the chase."))
    if collapse_items:
        viz.append(_rec("collapse_highlight", "Collapse highlight", "Highlights the disrupting collapse."))

    return InvestigationResult(
        investigation_type=InvestigationType.CHASE_ANALYSIS, match_id=mi.match_id, team_focus=chase_innings.batting_team,
        innings_focus=chase_innings.innings_number, question=question, route="deterministic", conclusion=conclusion,
        findings=findings, evidence=collector.items, limitations=limitations, visualization_recommendations=viz,
    )


# ---------------------------------------------------------------------------
# COLLAPSE_ANALYSIS -- "How did this batting collapse happen?"
# ---------------------------------------------------------------------------


def build_collapse_analysis(mi: MatchIntelligence, question: str, *, team_focus: str | None = None, innings_focus: int | None = None) -> InvestigationResult:
    collector = EvidenceCollector(mi.match_id)
    findings: list[Finding] = []
    limitations: list[str] = []

    innings_number = innings_focus
    if innings_number is None and team_focus:
        innings = _team_innings(mi, team_focus)
        innings_number = innings.innings_number if innings else None

    collapse = largest_collapse(mi, innings_number)
    if collapse is None:
        limitations.append("No collapse detected under the default criteria" + (f" in innings {innings_number}." if innings_number else "."))
        return InvestigationResult(
            investigation_type=InvestigationType.COLLAPSE_ANALYSIS, match_id=mi.match_id, team_focus=team_focus,
            innings_focus=innings_number, question=question, route="deterministic",
            conclusion="No collapse was detected under the default criteria -- the batting side may simply have "
                       "scored too slowly, or lost wickets steadily rather than in a cluster.",
            findings=findings, evidence=collector.items, limitations=limitations, visualization_recommendations=[],
        )

    collapse_items = add_collapse_evidence(collector, mi, collapse.innings_number)
    main_item = next(e for e in collapse_items if e.over_range == (collapse.start_over, collapse.end_over))
    _finding(findings, main_item.significance, [main_item.evidence_id], ref=main_item)

    # Bowling contribution: the innings' leading bowling performance (already
    # deterministically computed by Phase 8) -- reported as an innings-wide figure,
    # not claimed to be specific to the collapse window itself (no per-window bowler
    # breakdown is precomputed, and this phase must not overclaim beyond what's
    # actually measured).
    bowling_items = [e for e in add_player_performance_evidence(collector, mi, collapse.innings_number) if "wickets" in e.values]
    if bowling_items:
        top_bowling = bowling_items[0]
        _finding(
            findings,
            f"{top_bowling.entities[0]} had the leading bowling figures in this innings ({top_bowling.significance}), "
            "though this reflects the whole innings, not the collapse window specifically.",
            [top_bowling.evidence_id], ref=top_bowling,
        )

    resulting_innings = next((i for i in mi.innings if i.innings_number == collapse.innings_number), None)
    if resulting_innings and resulting_innings.is_chase:
        pressure_items = [e for e in add_chase_pressure_evidence(collector, mi) if e.innings_number == collapse.innings_number]
        for item in pressure_items:
            if item.over_range and item.over_range[0] >= collapse.start_over - 1:
                _finding(findings, f"The collapse coincided with a shift in chase state: {item.significance}", [item.evidence_id], ref=item)

    partnership_items = add_partnership_evidence(collector, mi, collapse.innings_number, top_n=5)
    broken_during = [e for e in partnership_items if e.values.get("dismissed_player") in collapse.players_dismissed]
    for item in broken_during[:2]:
        _finding(findings, f"A partnership ended during the collapse: {item.significance}", [item.evidence_id], ref=item)

    lead = (
        f"A collapse of {collapse.wickets_lost} wickets for {collapse.runs_added} runs "
        f"(overs {collapse.start_over}-{collapse.end_over}, score {collapse.start_score} -> {collapse.end_score}) "
        f"was detected under criterion ({collapse.criteria.label()})."
    )
    conclusion = _compose_conclusion(lead, findings, lead)

    viz = [
        _rec("collapse_highlight", "Collapse highlight", "Highlights this collapse on the score progression."),
        _rec("over_by_over_runs", "Over-by-over runs", "Shows the scoring rate before/during/after the collapse."),
    ]
    if broken_during:
        viz.append(_rec("partnerships", "Partnerships", "Shows the partnership(s) broken during the collapse."))

    return InvestigationResult(
        investigation_type=InvestigationType.COLLAPSE_ANALYSIS, match_id=mi.match_id, team_focus=team_focus,
        innings_focus=collapse.innings_number, question=question, route="deterministic", conclusion=conclusion,
        findings=findings, evidence=collector.items, limitations=limitations, visualization_recommendations=viz,
    )


# ---------------------------------------------------------------------------
# PARTNERSHIP_ANALYSIS -- "Which partnership had the biggest impact?"
# ---------------------------------------------------------------------------


def build_partnership_analysis(mi: MatchIntelligence, question: str, *, team_focus: str | None = None, innings_focus: int | None = None) -> InvestigationResult:
    collector = EvidenceCollector(mi.match_id)
    findings: list[Finding] = []
    limitations: list[str] = []

    innings_number = innings_focus
    if innings_number is None and team_focus:
        innings = _team_innings(mi, team_focus)
        innings_number = innings.innings_number if innings else None

    partnership_items = add_partnership_evidence(collector, mi, innings_number, top_n=5)
    if not partnership_items:
        limitations.append("No partnerships were reconstructed for this match/innings.")
        return InvestigationResult(
            investigation_type=InvestigationType.PARTNERSHIP_ANALYSIS, match_id=mi.match_id, team_focus=team_focus,
            innings_focus=innings_number, question=question, route="deterministic",
            conclusion="No partnership data is available for this match/innings.", findings=findings,
            evidence=collector.items, limitations=limitations, visualization_recommendations=[],
        )

    biggest = partnership_items[0]
    _finding(findings, f"The largest partnership: {biggest.significance}", [biggest.evidence_id], ref=biggest)

    innings_summary = next((i for i in mi.innings if i.innings_number == biggest.innings_number), None)
    if innings_summary and innings_summary.is_chase:
        _finding(
            findings,
            f"This partnership occurred during {innings_summary.batting_team}'s chase of {innings_summary.target_runs}, "
            f"taking the score from {biggest.values['start_score']} to {biggest.values['end_score']}.",
            [biggest.evidence_id], ref=biggest,
        )

    if not biggest.values["ended_by_dismissal"]:
        _finding(findings, "This partnership remained unbeaten at the end of the innings.", [biggest.evidence_id], ref=biggest)
    elif len(partnership_items) > 1:
        next_biggest = partnership_items[1]
        if biggest.values["runs"] - next_biggest.values["runs"] >= 20:
            _finding(
                findings,
                f"This partnership was substantially larger than the next-biggest ({next_biggest.significance}), "
                f"a {biggest.values['runs'] - next_biggest.values['runs']}-run gap.",
                [biggest.evidence_id, next_biggest.evidence_id],
            )

    lead = f"The most significant partnership was {biggest.entities[0]} & {biggest.entities[1]}."
    conclusion = _compose_conclusion(lead, findings, lead)

    return InvestigationResult(
        investigation_type=InvestigationType.PARTNERSHIP_ANALYSIS, match_id=mi.match_id, team_focus=team_focus,
        innings_focus=innings_number, question=question, route="deterministic", conclusion=conclusion,
        findings=findings, evidence=collector.items, limitations=limitations,
        visualization_recommendations=[_rec("partnerships", "Partnerships", "Shows every reconstructed partnership."),
                                        _rec("score_progression", "Score progression", "Shows this partnership's segment in context.")],
    )


# ---------------------------------------------------------------------------
# TURNING_POINT_ANALYSIS -- "What changed the game?"
# ---------------------------------------------------------------------------


def build_turning_point_analysis(mi: MatchIntelligence, question: str, *, team_focus: str | None = None, innings_focus: int | None = None) -> InvestigationResult:
    collector = EvidenceCollector(mi.match_id)
    findings: list[Finding] = []
    limitations: list[str] = []

    tp_items = add_turning_point_evidence(collector, mi, top_n=12)
    if innings_focus is not None:
        tp_items = [e for e in tp_items if e.innings_number == innings_focus]

    if not tp_items:
        limitations.append("No turning-point candidates were detected under the default criteria.")
        return InvestigationResult(
            investigation_type=InvestigationType.TURNING_POINT_ANALYSIS, match_id=mi.match_id, team_focus=team_focus,
            innings_focus=innings_focus, question=question, route="deterministic",
            conclusion="No turning-point candidates were detected under the default criteria.", findings=findings,
            evidence=collector.items, limitations=limitations, visualization_recommendations=[],
        )

    # Corroboration: candidates whose MIDPOINT overs land close together are treated
    # as multiple evidence sources supporting the same moment (this phase's
    # requirement 15 -- "a collapse was more consequential than one isolated
    # delivery because multiple evidence sources support it"). Clustered separately
    # per innings (an over 5 in innings 1 is unrelated to an over 5 in innings 2),
    # and by midpoint proximity rather than raw range overlap -- a wide-spanning
    # partnership (e.g. overs 1-10) would otherwise transitively swallow every other
    # candidate its span happens to touch, merging the whole innings into one
    # meaningless "cluster." `CLUSTER_WINDOW_OVERS` is the one documented, explicit
    # threshold this relies on.
    CLUSTER_WINDOW_OVERS = 2.0

    def _midpoint(item: EvidenceItem) -> float:
        return (item.over_range[0] + item.over_range[1]) / 2

    clusters: list[list[EvidenceItem]] = []
    for innings_number in sorted({e.innings_number for e in tp_items}):
        ordered = sorted((e for e in tp_items if e.innings_number == innings_number), key=_midpoint)
        for item in ordered:
            if clusters and clusters[-1][0].innings_number == innings_number and _midpoint(item) - _midpoint(clusters[-1][-1]) <= CLUSTER_WINDOW_OVERS:
                clusters[-1].append(item)
            else:
                clusters.append([item])
    clusters.sort(key=len, reverse=True)

    for cluster in clusters[:4]:
        ids = [e.evidence_id for e in cluster]
        if len(cluster) > 1:
            span = (min(e.over_range[0] for e in cluster), max(e.over_range[1] for e in cluster))
            claim = (
                f"Overs {span[0]}-{span[1]} were corroborated by {len(cluster)} independent pieces of evidence "
                f"({'; '.join(e.significance for e in cluster)}), making this the strongest turning-point candidate."
            )
        else:
            claim = cluster[0].significance
        _finding(findings, claim, ids, ref=cluster[0])

    lead = "The most consequential moments of this match were:"
    conclusion = _compose_conclusion(lead, findings, lead)

    return InvestigationResult(
        investigation_type=InvestigationType.TURNING_POINT_ANALYSIS, match_id=mi.match_id, team_focus=team_focus,
        innings_focus=innings_focus, question=question, route="deterministic", conclusion=conclusion,
        findings=findings, evidence=collector.items, limitations=limitations,
        visualization_recommendations=[_rec("score_progression", "Score progression", "Annotated with turning-point candidates.")],
    )


# ---------------------------------------------------------------------------
# INNINGS_COMPARISON -- "Compare the two innings and explain the difference."
# ---------------------------------------------------------------------------


def build_innings_comparison(mi: MatchIntelligence, question: str, *, team_focus: str | None = None, innings_focus: int | None = None) -> InvestigationResult:
    collector = EvidenceCollector(mi.match_id)
    findings: list[Finding] = []
    limitations: list[str] = []

    regulation = [i for i in mi.innings if not i.is_super_over]
    if len(regulation) < 2:
        limitations.append("This match does not have two regulation innings to compare.")
        return InvestigationResult(
            investigation_type=InvestigationType.INNINGS_COMPARISON, match_id=mi.match_id, team_focus=team_focus,
            innings_focus=innings_focus, question=question, route="deterministic",
            conclusion="This match does not have two regulation innings to compare.", findings=findings,
            evidence=collector.items, limitations=limitations, visualization_recommendations=[],
        )

    first, second = regulation[0], regulation[1]
    phase_a = add_phase_evidence(collector, mi, first.innings_number)
    phase_b = add_phase_evidence(collector, mi, second.innings_number)
    diffs = compare_phases(mi, first.innings_number, second.innings_number)

    total_diff = first.runs - second.runs
    higher = first if total_diff >= 0 else second
    lower = second if total_diff >= 0 else first
    _finding(
        findings, f"{higher.batting_team} scored {abs(total_diff)} more runs than {lower.batting_team} overall.",
        [e.evidence_id for e in (phase_a, phase_b) if e], ref=phase_a,
    )

    if diffs and phase_a and phase_b:
        worst_phase = max(diffs, key=lambda p: abs(diffs[p]["runs_diff"]))
        d = diffs[worst_phase]
        if d["runs_diff"] != 0:
            leader = first.batting_team if d["runs_diff"] > 0 else second.batting_team
            trailer = second.batting_team if d["runs_diff"] > 0 else first.batting_team
            wicket_clause = f" while losing {abs(d['wickets_diff'])} more wicket(s)" if d["wickets_diff"] != 0 else ""
            _finding(
                findings,
                f"The largest measurable difference was in the {worst_phase} phase: {leader} scored "
                f"{abs(d['runs_diff'])} more runs than {trailer}{wicket_clause}.",
                [phase_a.evidence_id, phase_b.evidence_id],
            )

    partnership_items = add_partnership_evidence(collector, mi, first.innings_number, top_n=1) + add_partnership_evidence(collector, mi, second.innings_number, top_n=1)
    if len(partnership_items) == 2 and partnership_items[0].values["runs"] != partnership_items[1].values["runs"]:
        bigger, smaller = sorted(partnership_items, key=lambda e: -e.values["runs"])
        _finding(
            findings,
            f"{bigger.entities[0]} & {bigger.entities[1]}'s partnership ({bigger.values['runs']} runs) was larger than "
            f"the best partnership in the other innings ({smaller.values['runs']} runs).",
            [bigger.evidence_id, smaller.evidence_id],
        )

    collapse_items = add_collapse_evidence(collector, mi)
    for item in collapse_items:
        _finding(findings, f"A collapse affected one innings but not necessarily the other: {item.significance}", [item.evidence_id], ref=item)

    lead = f"{higher.batting_team} ({higher.runs}/{higher.wickets}) scored more than {lower.batting_team} ({lower.runs}/{lower.wickets})."
    conclusion = _compose_conclusion(lead, findings, lead)

    return InvestigationResult(
        investigation_type=InvestigationType.INNINGS_COMPARISON, match_id=mi.match_id, team_focus=team_focus,
        innings_focus=innings_focus, question=question, route="deterministic", conclusion=conclusion,
        findings=findings, evidence=collector.items, limitations=limitations,
        visualization_recommendations=[
            _rec("phase_comparison", "Phase comparison", "Compares powerplay/middle/death between the two innings."),
            _rec("score_progression", "Score progression", "Shows both innings side by side."),
        ],
    )


TEMPLATES = {
    InvestigationType.MATCH_EXPLANATION: build_match_explanation,
    InvestigationType.LOSS_ANALYSIS: build_loss_analysis,
    InvestigationType.CHASE_ANALYSIS: build_chase_analysis,
    InvestigationType.COLLAPSE_ANALYSIS: build_collapse_analysis,
    InvestigationType.PARTNERSHIP_ANALYSIS: build_partnership_analysis,
    InvestigationType.TURNING_POINT_ANALYSIS: build_turning_point_analysis,
    InvestigationType.INNINGS_COMPARISON: build_innings_comparison,
}
