"""Leaderboard stories (this phase's requirement 36): transform a qualified
leaderboard into an analytical explanation -- qualification, gap from #2, sample
size, season/phase context -- rather than just a bare ranked list. Deliberately does
NOT over-narrate a straightforward leaderboard (requirement 36's explicit warning);
one claim per notable gap, not one per row.
"""

from __future__ import annotations

import duckdb

from ipl_intelligence.analytics.batting import batting_leaderboard
from ipl_intelligence.analytics.bowling import bowling_leaderboard
from ipl_intelligence.analytics.filters import AnalyticsFilters
from ipl_intelligence.analytics.qualification import DEFAULT_QUALIFICATIONS, NO_QUALIFICATION, Qualification
from ipl_intelligence.match_intelligence.models import VisualizationRecommendation
from ipl_intelligence.story.claims import make_claim
from ipl_intelligence.story.evidence import EvidenceCollector
from ipl_intelligence.story.models import AnswerDepth, StoryResult, StorySection, StoryType


def build_leaderboard_story(
    metric: str,
    role: str,
    question: str,
    connection: duckdb.DuckDBPyConnection,
    *,
    filters: AnalyticsFilters | None = None,
    qualification: Qualification | None = None,
    limit: int = 10,
    depth: AnswerDepth = AnswerDepth.ANALYSIS,
) -> StoryResult:
    is_batting = role == "batting"
    qualification = qualification if qualification is not None else DEFAULT_QUALIFICATIONS.get(metric, NO_QUALIFICATION)
    rows = (
        batting_leaderboard(metric, filters=filters, qualification=qualification, limit=limit, connection=connection)
        if is_batting else bowling_leaderboard(metric, filters=filters, qualification=qualification, limit=limit, connection=connection)
    )
    collector = EvidenceCollector()
    claims = []
    title = f"{'Batting' if is_batting else 'Bowling'} leaderboard — {metric.replace('_', ' ')}"

    if not rows:
        conclusion = f"No player meets the qualification ({qualification.describe()}) for this leaderboard under the given filters."
        return StoryResult(
            story_type=StoryType.LEADERBOARD_STORY, depth=depth, question=question, headline=title, conclusion=conclusion,
            sections=[StorySection(kind="headline", body=conclusion)], claims=[], evidence=[],
            limitations=[conclusion],
        )

    values = [getattr(r, metric) for r in rows]
    gap_to_second = None
    if len(values) >= 2 and isinstance(values[0], (int, float)) and isinstance(values[1], (int, float)):
        gap_to_second = round(abs(values[0] - values[1]), 2)
    top3_spread = None
    if len(values) >= 3 and isinstance(values[0], (int, float)):
        tail_value = values[min(2, len(values) - 1)]
        top3_spread = round(abs(values[0] - tail_value), 2)

    leaderboard_item = collector.add(
        "LEADERBOARD", entities=[r.display_name for r in rows],
        values={
            "metric": metric, "rows": {r.display_name: getattr(r, metric) for r in rows}, "qualification": qualification.describe(),
            "gap_to_second": gap_to_second, "top3_spread": top3_spread,
        },
        source_tool="analytics.batting.batting_leaderboard" if is_batting else "analytics.bowling.bowling_leaderboard",
        significance=f"Top {len(rows)} by {metric.replace('_', ' ')} under {qualification.describe()}.",
        sample_size=len(rows), qualification_met=True,
    )

    leader = rows[0]
    from ipl_intelligence.story.comparison import _display_number as num

    shown = lambda v: num(v) if isinstance(v, (int, float)) else str(v)  # noqa: E731
    gap_statement = (f"{leader.display_name} leads on {metric.replace('_', ' ')} with {shown(values[0])}, "
                     f"qualified under {qualification.describe_words()}.")
    if gap_to_second is not None:
        gap_statement += f" That is {shown(gap_to_second)} ahead of #2, {rows[1].display_name} ({shown(values[1])})."
    make_claim(claims, gap_statement, [leaderboard_item.evidence_id])

    sections = [
        StorySection(kind="headline", title="Verdict", body=gap_statement, claim_ids=[claims[-1].claim_id]),
        StorySection(kind="evidence", title="Leaderboard", evidence_ids=[leaderboard_item.evidence_id], visualization_ref="leaderboard"),
    ]

    if depth != AnswerDepth.QUICK and top3_spread is not None:
        tail_value = values[min(2, len(values) - 1)]
        spread_statement = (
            f"The gap from #1 ({shown(values[0])}) to #{min(3, len(values))} ({shown(tail_value)}) is "
            f"{shown(top3_spread)} -- the field is "
            + ("tightly bunched near the top." if top3_spread < 0.15 * abs(values[0] or 1) else "led by a clearer margin at the top.")
        )
        make_claim(claims, spread_statement, [leaderboard_item.evidence_id])
        sections.append(StorySection(kind="finding", title="Field spread", claim_ids=[claims[-1].claim_id], evidence_ids=[leaderboard_item.evidence_id]))

    methodology = [
        f"Ranking from analytics.{'batting' if is_batting else 'bowling'}.{'batting_leaderboard' if is_batting else 'bowling_leaderboard'} -- a single grouped aggregate query, not a per-player loop.",
        f"Qualification: {qualification.describe()} (from analytics.qualification.DEFAULT_QUALIFICATIONS unless overridden).",
    ]
    sections.append(StorySection(kind="methodology", title="Methodology", body=" ".join(methodology)))

    return StoryResult(
        story_type=StoryType.LEADERBOARD_STORY, depth=depth, question=question, headline=title, conclusion=gap_statement,
        sections=sections, claims=claims, evidence=collector.items, methodology=methodology,
        visualization_recommendations=[VisualizationRecommendation(spec_type="leaderboard", title="Ranking bars", reason="A horizontal ranking chart is the standard, readable shape for a qualified leaderboard.")],
    )
