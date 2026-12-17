"""Batter-vs-bowler matchup stories (this phase's requirement 37): present the raw
head-to-head record, then explain the relationship CAUTIOUSLY -- a claim like "the
bowler has dismissed the batter frequently while also suppressing scoring" requires
evidence for BOTH halves, never just the more dramatic one.
"""

from __future__ import annotations

import duckdb

from ipl_intelligence.analytics.filters import AnalyticsFilters
from ipl_intelligence.analytics.matchups import get_matchup
from ipl_intelligence.analytics.models import Matchup
from ipl_intelligence.match_intelligence.models import VisualizationRecommendation
from ipl_intelligence.story.claims import make_claim
from ipl_intelligence.story.evidence import EvidenceCollector
from ipl_intelligence.story.models import AnswerDepth, StoryResult, StorySection, StoryType

_SMALL_SAMPLE_BALLS = 12
"""Below this many balls, any claim about the matchup is explicitly weakened
(requirement 13's worked example: "...but the matchup contains only 11 balls, so the
evidence is limited.")."""


def build_matchup_story(
    batter_id: str,
    bowler_id: str,
    question: str,
    connection: duckdb.DuckDBPyConnection,
    *,
    filters: AnalyticsFilters | None = None,
    depth: AnswerDepth = AnswerDepth.ANALYSIS,
) -> StoryResult:
    matchup: Matchup = get_matchup(batter_id, bowler_id, filters, connection)
    collector = EvidenceCollector()
    claims = []

    headline = f"{matchup.batter_display_name} vs {matchup.bowler_display_name}"
    if matchup.balls == 0:
        conclusion = f"{matchup.batter_display_name} and {matchup.bowler_display_name} have never faced each other under these filters -- a proven empty result, not missing data."
        return StoryResult(
            story_type=StoryType.MATCHUP_STORY, depth=depth, question=question, headline=headline, conclusion=conclusion,
            sections=[StorySection(kind="headline", body=conclusion)], claims=[], evidence=[],
        )

    small_sample = matchup.balls < _SMALL_SAMPLE_BALLS
    record_item = collector.add(
        "MATCHUP_RECORD", entities=[matchup.batter_display_name, matchup.bowler_display_name],
        values={
            "runs": matchup.runs, "balls": matchup.balls, "strike_rate": matchup.strike_rate,
            "dismissals": matchup.dismissals, "dot_balls": matchup.dot_balls, "dot_ball_percentage": matchup.dot_ball_percentage,
            "fours": matchup.fours, "sixes": matchup.sixes, "matches": matchup.matches,
        },
        source_tool="analytics.matchups.get_matchup",
        significance=f"{matchup.matches} match(es), {matchup.balls} balls: {matchup.runs} runs, {matchup.dismissals} dismissal(s).",
        sample_size=matchup.balls, qualification_met=not small_sample,
    )

    sections = [
        StorySection(kind="evidence", title="Head-to-head record", evidence_ids=[record_item.evidence_id], visualization_ref="matchup"),
    ]

    record_statement = (
        f"Across {matchup.balls} ball(s) in {matchup.matches} match(es), {matchup.batter_display_name} has scored "
        f"{matchup.runs} run(s) off {matchup.bowler_display_name}"
        + (f" at a strike rate of {matchup.strike_rate}" if matchup.strike_rate is not None else "")
        + f", and been dismissed {matchup.dismissals} time(s)."
    )
    limitations = [f"Sample size is only {matchup.balls} balls -- treat any pattern here as suggestive, not conclusive."] if small_sample else []
    strength_override = "limited" if small_sample else None
    record_claim = make_claim(claims, record_statement, [record_item.evidence_id], limitations=limitations, strength_override=strength_override)

    bowler_suppresses = matchup.strike_rate is not None and matchup.strike_rate < 100 and (matchup.dot_ball_percentage or 0) >= 40
    bowler_dismisses_often = matchup.dismissals >= 3 and matchup.balls > 0 and (matchup.dismissals / max(matchup.matches, 1)) >= 0.5
    if bowler_suppresses and bowler_dismisses_often:
        relationship_statement = (
            f"{matchup.bowler_display_name} has both suppressed {matchup.batter_display_name}'s scoring "
            f"(strike rate {matchup.strike_rate}, {matchup.dot_ball_percentage}% dot balls) AND dismissed him "
            f"{matchup.dismissals} time(s) -- evidence supports both halves of a 'troubling matchup' claim."
        )
        make_claim(claims, relationship_statement, [record_item.evidence_id], strength_override="limited" if small_sample else "moderate")
    elif bowler_suppresses:
        make_claim(
            claims,
            f"{matchup.bowler_display_name} has kept {matchup.batter_display_name}'s scoring down (strike rate {matchup.strike_rate}) "
            f"but has not dismissed him often ({matchup.dismissals} time(s)) -- only the scoring-suppression half of the evidence holds.",
            [record_item.evidence_id], strength_override="limited" if small_sample else None,
        )
    elif bowler_dismisses_often:
        make_claim(
            claims,
            f"{matchup.bowler_display_name} has dismissed {matchup.batter_display_name} {matchup.dismissals} time(s) "
            f"but has not suppressed his scoring rate (strike rate {matchup.strike_rate}) -- only the dismissal half of the evidence holds.",
            [record_item.evidence_id], strength_override="limited" if small_sample else None,
        )
    else:
        make_claim(
            claims,
            f"The evidence does not support a clear advantage for either {matchup.batter_display_name} or {matchup.bowler_display_name} in this matchup.",
            [record_item.evidence_id], strength_override="limited",
        )

    sections.append(StorySection(kind="finding", title="Relationship", evidence_ids=[record_item.evidence_id], claim_ids=[c.claim_id for c in claims]))
    methodology = [
        "Matchup figures from analytics.matchups.get_matchup -- ball-by-ball, not derived from separate batting/bowling totals.",
        f"A matchup is treated as a small sample below {_SMALL_SAMPLE_BALLS} balls; claims are explicitly weakened, never hidden.",
        "A combined 'troubling matchup' claim requires evidence for BOTH suppressed scoring (strike rate < 100 and dot% >= 40) AND frequent dismissals -- never asserted from one half alone.",
    ]
    sections.append(StorySection(kind="methodology", title="Methodology", body=" ".join(methodology)))

    conclusion = record_claim.statement + " " + claims[-1].statement
    return StoryResult(
        story_type=StoryType.MATCHUP_STORY, depth=depth, question=question, headline=headline, conclusion=conclusion,
        sections=sections, claims=claims, evidence=collector.items, methodology=methodology,
        visualization_recommendations=[VisualizationRecommendation(spec_type="matchup", title="Matchup comparison", reason="A compact bar chart of the head-to-head metrics, with sample size shown.")],
    )
