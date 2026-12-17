"""Player career stories (this phase's requirements 20-21): season-by-season
evidence composed into peak-season analysis and a career trajectory description.
Never forces every career into the same "rise, peak, decline" template (requirement
20) -- a career with too little season data to characterize a trend says so honestly
(CLAUDE.md rule 12, sample-size honesty) rather than inventing a narrative.
"""

from __future__ import annotations

from dataclasses import replace

import duckdb

from ipl_intelligence.analytics.comparisons import batting_by_season, bowling_by_season
from ipl_intelligence.analytics.db import resolve_display_name
from ipl_intelligence.analytics.filters import AnalyticsFilters
from ipl_intelligence.analytics.qualification import Qualification
from ipl_intelligence.match_intelligence.models import VisualizationRecommendation
from ipl_intelligence.story.claims import make_claim
from ipl_intelligence.story.evidence import EvidenceCollector
from ipl_intelligence.story.models import AnswerDepth, Claim, StoryResult, StorySection, StoryType

_SEASON_RATE_QUALIFICATION_BATTING = Qualification(min_balls_faced=60)
_SEASON_RATE_QUALIFICATION_BOWLING = Qualification(min_legal_balls_bowled=60)
"""Season-scaled qualification for "best rate season" (this phase's requirement 21) --
deliberately much lower than `analytics.qualification.DEFAULT_QUALIFICATIONS`'
career-level thresholds (200 balls faced / 300 legal balls), since a single IPL
season has far fewer deliveries than a whole career. Documented here, applied
consistently, and always surfaced in evidence/methodology -- never a silent
invention. See docs/ANALYTICS_SPEC.md "Phase 10: peak analysis"."""


def _rate_qualifies(stats, qualification: Qualification, *, is_batting: bool) -> bool:
    if is_batting:
        return qualification.min_balls_faced is None or stats.balls_faced >= qualification.min_balls_faced
    return qualification.min_legal_balls_bowled is None or stats.legal_balls >= qualification.min_legal_balls_bowled


def _career_trend(by_season: dict, metric: str) -> dict | None:
    """Splits the chronologically-ordered seasons with a defined `metric` value into
    an early third and a late third and compares their means -- see module docstring.
    Returns `None` if fewer than 3 seasons have a defined value (too little data to
    characterize any trend honestly)."""
    ordered = [(s, getattr(by_season[s], metric)) for s in by_season if getattr(by_season[s], metric) is not None]
    if len(ordered) < 3:
        return None
    n = len(ordered)
    split = max(1, n // 3)
    early = ordered[:split]
    late = ordered[-split:]
    early_mean = sum(v for _, v in early) / len(early)
    late_mean = sum(v for _, v in late) / len(late)
    return {
        "early_seasons": [s for s, _ in early], "late_seasons": [s for s, _ in late],
        "early_mean": round(early_mean, 2), "late_mean": round(late_mean, 2),
        "delta": round(late_mean - early_mean, 2), "n_seasons": n,
    }


def build_career_story(
    player_id: str,
    role: str,
    question: str,
    connection: duckdb.DuckDBPyConnection,
    *,
    depth: AnswerDepth = AnswerDepth.ANALYSIS,
) -> StoryResult:
    """`role` is "batting" or "bowling". Builds a career story from season-by-season
    figures only -- no cross-match/delivery-level recomputation."""
    is_batting = role == "batting"
    display_name = resolve_display_name(connection, player_id)
    by_season = batting_by_season(player_id, connection=connection) if is_batting else bowling_by_season(player_id, connection=connection)
    volume_metric = "runs" if is_batting else "wickets"
    rate_metric = "strike_rate" if is_batting else "economy"
    rate_qualification = _SEASON_RATE_QUALIFICATION_BATTING if is_batting else _SEASON_RATE_QUALIFICATION_BOWLING

    collector = EvidenceCollector()
    claims: list[Claim] = []
    sections: list[StorySection] = []

    if not by_season:
        conclusion = f"No season-level data is available for {display_name} in this dataset."
        return StoryResult(
            story_type=StoryType.PLAYER_CAREER, depth=depth, question=question, headline=f"{display_name} — career story",
            conclusion=conclusion, sections=[StorySection(kind="headline", body=conclusion)], claims=[], evidence=[],
            limitations=["No season data found for this player."], subject_player_ids=[player_id],
        )

    season_series = {s: getattr(st, volume_metric) for s, st in by_season.items()}
    season_item = collector.add(
        "SEASON_PROGRESSION", entities=[display_name], values={"metric": volume_metric, "by_season": season_series},
        source_tool="analytics.comparisons.batting_by_season" if is_batting else "analytics.comparisons.bowling_by_season",
        significance=f"{display_name} has recorded {volume_metric} figures across {len(by_season)} season(s): {list(by_season)}.",
        sample_size=len(by_season),
    )
    sections.append(
        StorySection(
            kind="chart", title="Season progression", evidence_ids=[season_item.evidence_id], visualization_ref="season_trend",
            body=f"{volume_metric.title()} by season, {list(by_season)[0]}–{list(by_season)[-1]}.",
        )
    )

    # --- Peak analysis (requirement 21): two independent, explicit definitions. ---
    volume_season = max(by_season, key=lambda s: getattr(by_season[s], volume_metric))
    volume_value = getattr(by_season[volume_season], volume_metric)
    volume_evidence = collector.add(
        "PEAK_SEASON", entities=[display_name],
        values={
            "definition": f"best season by {volume_metric}", "season": volume_season, "value": volume_value,
            "rate_qualification_threshold": rate_qualification.describe(),
        },
        source_tool="story.career._career_trend", significance=f"{display_name}'s best season by {volume_metric} was {volume_season} ({volume_value}).",
    )

    qualified_seasons = {s: st for s, st in by_season.items() if getattr(st, rate_metric) is not None and _rate_qualifies(st, rate_qualification, is_batting=is_batting)}
    rate_season = None
    rate_evidence = None
    if qualified_seasons:
        rate_season = (min if not is_batting else max)(qualified_seasons, key=lambda s: getattr(qualified_seasons[s], rate_metric))
        rate_value = getattr(qualified_seasons[rate_season], rate_metric)
        rate_evidence = collector.add(
            "PEAK_SEASON", entities=[display_name],
            values={"definition": f"best qualified season by {rate_metric}", "season": rate_season, "value": rate_value, "qualification": rate_qualification.describe()},
            source_tool="story.career._career_trend",
            significance=f"Among seasons meeting {rate_qualification.describe()}, {display_name}'s best {rate_metric} season was {rate_season} ({rate_value}).",
        )

    if rate_season is None:
        peak_statement = f"{display_name}'s best season by {volume_metric} was {volume_season} ({volume_value}); no season meets the qualification threshold ({rate_qualification.describe()}) for a qualified {rate_metric} peak."
        make_claim(claims, peak_statement, [volume_evidence.evidence_id], strength_override="limited")
    elif rate_season == volume_season:
        peak_statement = f"{display_name}'s peak season was {volume_season} by both {volume_metric} ({volume_value}) and qualified {rate_metric} ({getattr(qualified_seasons[rate_season], rate_metric)})."
        make_claim(claims, peak_statement, [volume_evidence.evidence_id, rate_evidence.evidence_id])
    else:
        peak_statement = (
            f"{display_name}'s best season by {volume_metric} was {volume_season} ({volume_value}), while the best "
            f"qualified {rate_metric} season was {rate_season} ({getattr(qualified_seasons[rate_season], rate_metric)}) -- "
            "these differ, so 'peak' depends on which definition is used."
        )
        make_claim(claims, peak_statement, [volume_evidence.evidence_id, rate_evidence.evidence_id])

    sections.append(
        StorySection(
            kind="finding", title="Peak season",
            evidence_ids=[volume_evidence.evidence_id] + ([rate_evidence.evidence_id] if rate_evidence else []),
            claim_ids=[claims[-1].claim_id],
        )
    )

    # --- Career trend (requirement 20/32) ---
    trend = None
    if depth != AnswerDepth.QUICK:
        trend = _career_trend(by_season, rate_metric)
        if trend is None:
            trend_statement = f"{display_name} has too few seasons with recorded {rate_metric} data to characterize a career trend."
            trend_evidence_ids = []
            make_claim(claims, trend_statement, [season_item.evidence_id], strength_override="limited")
        else:
            trend_item = collector.add(
                "CAREER_TREND", entities=[display_name],
                values={"metric": rate_metric, **trend},
                source_tool="story.career._career_trend",
                significance=(
                    f"{display_name}'s {rate_metric} averaged {trend['early_mean']} across the early seasons "
                    f"{trend['early_seasons']} and {trend['late_mean']} across the late seasons {trend['late_seasons']}."
                ),
                sample_size=trend["n_seasons"],
            )
            trend_evidence_ids = [trend_item.evidence_id]
            if rate_metric == "economy":
                direction_word = "improved (lower economy)" if trend["delta"] < 0 else "worsened (higher economy)" if trend["delta"] > 0 else "stayed about the same"
            else:
                direction_word = "increased" if trend["delta"] > 0 else "decreased" if trend["delta"] < 0 else "stayed about the same"
            trend_statement = (
                f"{display_name}'s {rate_metric} {direction_word} from {trend['early_mean']} (early seasons: {trend['early_seasons']}) "
                f"to {trend['late_mean']} (late seasons: {trend['late_seasons']}), a change of {trend['delta']}."
            )
            make_claim(claims, trend_statement, trend_evidence_ids, strength_override="moderate" if trend["n_seasons"] < 6 else None)
        sections.append(StorySection(kind="finding", title="Career trend", evidence_ids=trend_evidence_ids, claim_ids=[claims[-1].claim_id]))

    # --- Deep dive: phase evolution across the career ---
    if depth == AnswerDepth.DEEP_DIVE:
        phase_metric = "strike_rate" if is_batting else "economy"
        for phase in ("powerplay", "middle", "death"):
            phase_by_season = (
                batting_by_season(player_id, filters=AnalyticsFilters(phase=phase), connection=connection)
                if is_batting else bowling_by_season(player_id, filters=AnalyticsFilters(phase=phase), connection=connection)
            )
            series = {s: getattr(st, phase_metric) for s, st in phase_by_season.items() if getattr(st, phase_metric) is not None}
            if not series:
                continue
            item = collector.add(
                f"PHASE_SEASON_PROGRESSION", entities=[display_name], values={"phase": phase, "metric": phase_metric, "by_season": series},
                source_tool="analytics.comparisons.batting_by_season" if is_batting else "analytics.comparisons.bowling_by_season",
                significance=f"{display_name}'s {phase} {phase_metric.replace('_', ' ')} across seasons with data: {series}.",
                sample_size=len(series),
            )
            sections.append(StorySection(kind="chart", title=f"{phase.title()} evolution", evidence_ids=[item.evidence_id], visualization_ref=f"season_trend_{phase}"))

    conclusion = claims[0].statement if len(claims) == 1 else " ".join(c.statement for c in claims[:2])
    methodology = [
        f"Season-by-season figures from analytics.comparisons.{'batting_by_season' if is_batting else 'bowling_by_season'} -- no career-level recomputation.",
        f"'Best qualified {rate_metric} season' requires {rate_qualification.describe()} within that single season -- deliberately lower than the career-level default qualification (analytics.qualification.DEFAULT_QUALIFICATIONS), since one season has far fewer deliveries than a career.",
        "Career trend compares the mean of the first third and last third of seasons with data for this metric -- a season with no recorded balls/overs for this metric is excluded, never treated as zero.",
    ]
    sections.append(StorySection(kind="methodology", title="Methodology", body=" ".join(methodology)))

    return StoryResult(
        story_type=StoryType.PLAYER_CAREER, depth=depth, question=question, headline=f"{display_name} — {role} career story",
        conclusion=conclusion, sections=sections, claims=claims, evidence=collector.items, methodology=methodology,
        visualization_recommendations=[VisualizationRecommendation(spec_type="season_trend", title="Season progression", reason="Shows the player's trajectory across seasons.")],
        subject_player_ids=[player_id],
    )
