"""Match stories (this phase's requirement 23): turns a Phase 9
`investigation.models.InvestigationResult` into a structured `StoryResult` --
composing, never re-deriving, the underlying evidence/findings (CLAUDE.md rule 14
applied one level up: Phase 9 already computed this match's evidence, Phase 10 does
not recompute it, only re-presents it as story sections).

Focuses on MEANINGFUL changes (setup, trajectories, decisive partnerships,
turning points, result), not an over-by-over narration -- the same "do not narrate
every ball" discipline Phase 9's templates already apply.
"""

from __future__ import annotations

import duckdb

from ipl_intelligence.investigation.models import InvestigationResult, InvestigationType
from ipl_intelligence.investigation.planner import investigate
from ipl_intelligence.match_intelligence.match import build_match_intelligence
from ipl_intelligence.match_intelligence.models import VisualizationRecommendation
from ipl_intelligence.story.claims import make_claim
from ipl_intelligence.story.evidence import EvidenceCollector
from ipl_intelligence.story.models import AnswerDepth, Claim, Evidence, StoryResult, StorySection, StoryType


def _convert_investigation_evidence(collector: EvidenceCollector, investigation: InvestigationResult) -> dict[str, str]:
    """Wraps each Phase 9 `EvidenceItem` into a Phase 10 `Evidence` -- id remapping is
    necessary since Phase 9 ids are scoped `E1..` within one `InvestigationResult` and
    a match story may combine evidence from more than one investigation type."""
    remap: dict[str, str] = {}
    for item in investigation.evidence:
        values = dict(item.values)
        if item.over_range is not None:
            values["over_range"] = item.over_range
        if item.innings_number is not None:
            values["innings_number"] = item.innings_number
        new_item = collector.add(
            item.evidence_type, entities=item.entities, values=values, source_tool="investigation.planner.investigate",
            significance=item.significance, visualization_ref=item.visualization_ref,
        )
        remap[item.evidence_id] = new_item.evidence_id
    return remap


def build_match_story(
    match_id: str,
    question: str,
    connection: duckdb.DuckDBPyConnection,
    *,
    depth: AnswerDepth = AnswerDepth.ANALYSIS,
) -> StoryResult:
    explanation = investigate(match_id, InvestigationType.MATCH_EXPLANATION, connection, question=question)
    collector = EvidenceCollector()
    claims: list[Claim] = []
    sections: list[StorySection] = []
    all_evidence: list[Evidence] = []

    remap = _convert_investigation_evidence(collector, explanation)
    setup_ids = [remap[e.evidence_id] for e in explanation.evidence]

    # Phase 9's match_explanation conclusion states innings totals/result directly
    # from `MatchIntelligence.innings`/`winner`, which aren't otherwise wrapped as
    # EvidenceItem there -- add them explicitly here so C1 (the verdict claim) is
    # fully grounded, not just partially.
    mi = build_match_intelligence(match_id, connection=connection)
    for innings in mi.innings:
        item = collector.add(
            "INNINGS_TOTAL", entities=[innings.batting_team],
            values={"innings_number": innings.innings_number, "runs": innings.runs, "wickets": innings.wickets, "overs_display": innings.overs_display},
            source_tool="match_intelligence.build_match_intelligence",
            significance=f"{innings.batting_team}: {innings.runs}/{innings.wickets} in {innings.overs_display} overs.",
        )
        setup_ids.append(item.evidence_id)
    if mi.winner:
        result_item = collector.add(
            "MATCH_RESULT", entities=[mi.winner],
            values={"winner": mi.winner, "win_by_runs": mi.win_by_runs, "win_by_wickets": mi.win_by_wickets},
            source_tool="match_intelligence.build_match_intelligence", significance=f"{mi.winner} won the match.",
        )
        setup_ids.append(result_item.evidence_id)

    make_claim(claims, explanation.conclusion, setup_ids, limitations=explanation.limitations)
    sections.append(StorySection(kind="headline", title="Verdict", body=explanation.conclusion, claim_ids=[claims[-1].claim_id]))
    # Every finding below may restate an innings total or the match result inline
    # (e.g. "SRH scored 207 more runs...") even though its Phase 9 `evidence_ids`
    # only cite the narrower evidence (a phase breakdown, a partnership) that
    # produced the FINDING itself -- `setup_ids` (innings totals + result, added
    # above) are real, relevant context for interpreting any finding about this
    # match, so they're cited alongside every finding's own evidence, not just C1.
    for finding in explanation.findings:
        mapped_ids = [remap[eid] for eid in finding.evidence_ids if eid in remap]
        cited_ids = mapped_ids + [eid for eid in setup_ids if eid not in mapped_ids]
        c = make_claim(claims, finding.claim, cited_ids, limitations=[finding.limitations] if finding.limitations else [], strength_override=finding.strength)
        sections.append(StorySection(kind="finding", evidence_ids=mapped_ids, claim_ids=[c.claim_id], visualization_ref=finding.visualization_ref))

    if depth != AnswerDepth.QUICK:
        turning = investigate(match_id, InvestigationType.TURNING_POINT_ANALYSIS, connection, question="what changed the match?")
        tp_remap = _convert_investigation_evidence(collector, turning)
        for finding in turning.findings:
            mapped_ids = [tp_remap[eid] for eid in finding.evidence_ids if eid in tp_remap]
            cited_ids = mapped_ids + [eid for eid in setup_ids if eid not in mapped_ids]
            c = make_claim(claims, finding.claim, cited_ids, limitations=[finding.limitations] if finding.limitations else [], strength_override=finding.strength)
            sections.append(StorySection(kind="finding", title="Turning point", evidence_ids=mapped_ids, claim_ids=[c.claim_id], visualization_ref="score_progression"))

    if depth == AnswerDepth.DEEP_DIVE:
        comparison = investigate(match_id, InvestigationType.INNINGS_COMPARISON, connection, question="compare the two innings")
        cmp_remap = _convert_investigation_evidence(collector, comparison)
        for finding in comparison.findings:
            mapped_ids = [cmp_remap[eid] for eid in finding.evidence_ids if eid in cmp_remap]
            cited_ids = mapped_ids + [eid for eid in setup_ids if eid not in mapped_ids]
            c = make_claim(claims, finding.claim, cited_ids, limitations=[finding.limitations] if finding.limitations else [], strength_override=finding.strength)
            sections.append(StorySection(kind="finding", title="Innings comparison", evidence_ids=mapped_ids, claim_ids=[c.claim_id], visualization_ref="phase_comparison"))

    sections.append(
        StorySection(
            kind="methodology", title="Methodology",
            body="Built entirely from Phase 9's investigation engine (investigation.planner.investigate) -- no evidence is independently recomputed here; see docs/ANALYTICS_SPEC.md 'Phase 9'.",
        )
    )

    return StoryResult(
        story_type=StoryType.MATCH_STORY, depth=depth, question=question,
        headline=f"Match story — {explanation.match_id}", conclusion=explanation.conclusion,
        sections=sections, claims=claims, evidence=collector.items,
        limitations=explanation.limitations,
        methodology=["Built from investigation.planner.investigate (Phase 9) -- match_explanation, turning_point_analysis, and (for deep dives) innings_comparison."],
        visualization_recommendations=[
            VisualizationRecommendation(spec_type="score_progression", title="Score progression", reason="Shows the trajectory of both innings with collapse/turning-point highlights."),
            VisualizationRecommendation(spec_type="chase_pressure", title="Chase pressure", reason="Shows how the required rate evolved during the chase."),
        ],
        match_story=explanation,
    )
