"""The Comparative Intelligence Engine (this phase's requirement 6): given 2+ players,
composes Phase 3/4's already-computed `BattingStats`/`BowlingStats` into evidence-backed
`DimensionResult`s and `Claim`s. Never recalculates a statistic -- every dimension is
either a direct `BattingStats`/`BowlingStats` field or simple arithmetic over already-
computed fields (e.g. boundary percentage from `fours`/`sixes`/`balls_faced`).

Section 7's rule is structural here, not just documented: `_compose_conclusion` counts
dimension leadership and explicitly states a split/no-clear-winner outcome rather than
forcing one -- see its docstring.
"""

from __future__ import annotations

from dataclasses import replace

import duckdb

from ipl_intelligence.analytics.comparisons import batting_by_season, bowling_by_season, compare_batting, compare_bowling
from ipl_intelligence.analytics.filters import AnalyticsFilters
from ipl_intelligence.analytics.models import BattingStats, BowlingStats
from ipl_intelligence.analytics.qualification import DEFAULT_QUALIFICATIONS, Qualification
from ipl_intelligence.story.claims import make_claim
from ipl_intelligence.story.directions import batting_direction, bowling_direction
from ipl_intelligence.story.evidence import EvidenceCollector
from ipl_intelligence.story.models import (
    AnswerDepth,
    Claim,
    DimensionResult,
    Evidence,
    MetricCard,
    StoryResult,
    StorySection,
    StoryType,
    WeightProfile,
)
from ipl_intelligence.story.weighting import compute_weighted_score, validate_weight_profile
from ipl_intelligence.match_intelligence.models import VisualizationRecommendation

_BATTING_QUALIFICATION_KEYS = {"average": "batting_average", "strike_rate": "strike_rate"}
_BOWLING_QUALIFICATION_KEYS = {"average": "bowling_average", "strike_rate": "bowling_strike_rate", "economy": "economy"}


def _qualifies(stats: BattingStats | BowlingStats, qualification: Qualification | None) -> bool | None:
    if qualification is None:
        return None
    if isinstance(stats, BattingStats):
        if qualification.min_innings is not None and stats.innings < qualification.min_innings:
            return False
        if qualification.min_balls_faced is not None and stats.balls_faced < qualification.min_balls_faced:
            return False
        return True
    if qualification.min_legal_balls_bowled is not None and stats.legal_balls < qualification.min_legal_balls_bowled:
        return False
    if qualification.min_wickets is not None and stats.wickets < qualification.min_wickets:
        return False
    return True


def _sample_size(stats: BattingStats | BowlingStats) -> int:
    return stats.balls_faced if isinstance(stats, BattingStats) else stats.legal_balls


def _metric_dimension(
    collector: EvidenceCollector,
    stats_list: list[BattingStats | BowlingStats],
    metric: str,
    *,
    dimension_name: str,
    definition: str,
    direction: str,
    qualification_key: str | None,
    is_batting: bool,
) -> DimensionResult:
    qualification = DEFAULT_QUALIFICATIONS.get(qualification_key) if qualification_key else None
    metric_values = {s.display_name: getattr(s, metric) for s in stats_list}
    sample_sizes = {s.display_name: _sample_size(s) for s in stats_list}
    qualification_met = {s.display_name: _qualifies(s, qualification) for s in stats_list}

    defined = {k: v for k, v in metric_values.items() if v is not None}
    leader = None
    delta = None
    if len(defined) >= 2:
        ordered = sorted(defined.items(), key=lambda kv: kv[1], reverse=(direction == "higher_better"))
        best_value = ordered[0][1]
        tied_leaders = [name for name, v in ordered if v == best_value]
        leader = tied_leaders[0] if len(tied_leaders) == 1 else None
        if len(defined) == 2:
            values = list(defined.values())
            delta = abs(round(float(values[0]) - float(values[1]), 4))

    evidence_item = collector.add(
        "DIMENSION",
        entities=[s.display_name for s in stats_list],
        values={"metric": metric, "values": metric_values, "leader": leader, "delta": delta},
        source_tool="analytics.comparisons.compare_batting" if is_batting else "analytics.comparisons.compare_bowling",
        significance=f"{definition} -- {', '.join(f'{k}={v}' for k, v in metric_values.items())}",
        sample_size=min(sample_sizes.values()) if sample_sizes else None,
        qualification_met=all(v for v in qualification_met.values() if v is not None) if any(v is not None for v in qualification_met.values()) else None,
    )
    return DimensionResult(
        dimension=dimension_name, definition=definition, direction=direction, metric_values=metric_values,
        leader=leader, delta=delta, sample_sizes=sample_sizes, qualification_met={k: v for k, v in qualification_met.items() if v is not None},
        evidence_ids=[evidence_item.evidence_id],
    )


def _boundary_percentage(stats: BattingStats) -> float | None:
    if stats.balls_faced == 0:
        return None
    return round((stats.fours + stats.sixes) / stats.balls_faced * 100, 2)


_SCOPE_LABELS = (
    ("season", "season"), ("phase", "phase"), ("team_id", "team"), ("opponent_team_id", "against"),
    ("venue_id", "venue"), ("match_id", "match"), ("date_from", "from"), ("date_to", "to"),
)


def _describe_scope(filters: AnalyticsFilters) -> str:
    """The filters a comparison ran under, as a reader-facing phrase ("all IPL matches"
    or "season 2016, phase death") -- never the dataclass repr."""
    parts = [f"{label} {str(getattr(filters, field)).replace('_', ' ')}" for field, label in _SCOPE_LABELS if getattr(filters, field) is not None]
    overs = "Super Overs included" if filters.include_super_overs else "Super Overs excluded"
    return f"{', '.join(parts) if parts else 'all IPL matches'} ({overs})"


def _display_number(value: float | int) -> str:
    """A metric value as a reader sees it in a claim sentence: whole numbers exact
    (9336, not 9336.0), everything else to 2 decimals (40.42, not 40.41558441558441).
    Display only -- the unrounded values stay in the evidence (`dim.metric_values`)."""
    if isinstance(value, float) and not value.is_integer():
        return f"{value:.2f}"
    return str(int(value))


def _dimension_claim(claims: list[Claim], dim: DimensionResult) -> Claim:
    pretty = dim.dimension.replace("_", " ")
    if dim.leader is None:
        others = [n for n, v in dim.metric_values.items() if v is None]
        if others and len(others) == len(dim.metric_values):
            statement = f"No evidence is available for {pretty} for any compared player."
        else:
            statement = f"No single player has a clear edge in {pretty} ({dim.definition})."
        return make_claim(claims, statement, dim.evidence_ids, strength_override="limited")

    values_desc = " vs ".join(f"{k} {_display_number(v)}" for k, v in dim.metric_values.items() if v is not None)
    delta_note = f" (difference: {_display_number(dim.delta)})" if dim.delta is not None else ""
    unqualified = [k for k, v in dim.qualification_met.items() if v is False]
    limitations = [f"{k} does not meet the default qualification threshold for this metric" for k in unqualified]
    small_sample = [k for k, v in dim.sample_sizes.items() if v < 30]
    if small_sample:
        limitations.append(f"small sample for: {', '.join(small_sample)} ({dim.sample_sizes})")

    statement = f"{dim.leader} leads in {pretty} ({dim.definition}): {values_desc}{delta_note}."
    strength_override = "limited" if (unqualified or small_sample) else None
    return make_claim(claims, statement, dim.evidence_ids, limitations=limitations, strength_override=strength_override)


def _compose_conclusion(entities: list[str], dims: list[DimensionResult]) -> str:
    """Never forces a winner (this phase's requirement 7): counts which entity leads
    each dimension with a defined leader and reports a split explicitly when leaders
    differ, instead of picking one to declare "better" overall."""
    leadership: dict[str, list[str]] = {name: [] for name in entities}
    no_clear_leader: list[str] = []
    for dim in dims:
        if dim.leader is not None:
            leadership.setdefault(dim.leader, []).append(dim.dimension.replace("_", " "))
        else:
            no_clear_leader.append(dim.dimension.replace("_", " "))

    leading_entities = [name for name, dims_led in leadership.items() if dims_led]
    if len(leading_entities) <= 1:
        if len(leading_entities) == 1:
            name = leading_entities[0]
            return f"{name} leads across every measured dimension with a clear result in this comparison ({', '.join(leadership[name])})."
        return "The evidence does not support a clear leader in any measured dimension of this comparison."

    parts = [f"{name} leads in {', '.join(dims_led)}" for name, dims_led in leadership.items() if dims_led]
    tail = f"; no clear leader in {', '.join(no_clear_leader)}" if no_clear_leader else ""
    return (
        "; while ".join(parts) + tail
        + ". The evidence does not support a single overall leader without an explicit weighting of what matters most."
    )


def _season_progression_section(
    collector: EvidenceCollector, player_ids: list[str], names: list[str], connection: duckdb.DuckDBPyConnection, *, role: str
) -> tuple[StorySection | None, list[Evidence]]:
    by_player_season = {}
    for pid, name in zip(player_ids, names):
        by_player_season[name] = (
            batting_by_season(pid, connection=connection) if role == "batting" else bowling_by_season(pid, connection=connection)
        )
    metric = "strike_rate" if role == "batting" else "economy"
    evidence_items = []
    for name, by_season in by_player_season.items():
        seasons_with_data = sorted(s for s, st in by_season.items() if getattr(st, metric) is not None)
        if not seasons_with_data:
            continue
        item = collector.add(
            "SEASON_PROGRESSION", entities=[name],
            values={"metric": metric, "by_season": {s: getattr(by_season[s], metric) for s in seasons_with_data}},
            source_tool="analytics.comparisons.batting_by_season" if role == "batting" else "analytics.comparisons.bowling_by_season",
            significance=f"{name} played across {len(seasons_with_data)} season(s) with recorded {metric.replace('_', ' ')}.",
            sample_size=len(seasons_with_data),
        )
        evidence_items.append(item)
    section = StorySection(
        kind="chart", title="Season progression",
        body="Season-by-season " + metric.replace("_", " ") + " for each player, plotted only over seasons they actually have data for.",
        evidence_ids=[i.evidence_id for i in evidence_items], visualization_ref="season_trend",
    )
    return section, evidence_items


def build_comparison_story(
    player_ids: list[str],
    role: str,
    question: str,
    connection: duckdb.DuckDBPyConnection,
    *,
    filters: AnalyticsFilters | None = None,
    depth: AnswerDepth = AnswerDepth.ANALYSIS,
    weight_profile: WeightProfile | None = None,
) -> StoryResult:
    """`role` is "batting" or "bowling". Builds a full evidence-backed comparison
    story (this phase's requirements 6-11) for 2+ players under the SAME `filters`
    (apples-to-apples, `analytics.comparisons.compare_batting`/`compare_bowling`'s own
    contract)."""
    if len(player_ids) < 2:
        raise ValueError("A comparison requires at least 2 players.")
    is_batting = role == "batting"
    base_filters = filters or AnalyticsFilters()
    stats_list: list[BattingStats] | list[BowlingStats] = (
        compare_batting(player_ids, base_filters, connection) if is_batting else compare_bowling(player_ids, base_filters, connection)
    )
    names = [s.display_name for s in stats_list]

    collector = EvidenceCollector()
    dims: list[DimensionResult] = []

    core_metrics = ["runs", "average", "strike_rate"] if is_batting else ["wickets", "economy", "average"]
    qual_keys = _BATTING_QUALIFICATION_KEYS if is_batting else _BOWLING_QUALIFICATION_KEYS
    for metric in core_metrics:
        direction = batting_direction(metric) if is_batting else bowling_direction(metric)
        dims.append(
            _metric_dimension(
                collector, stats_list, metric, dimension_name=metric, definition=metric.replace("_", " "),
                direction=direction, qualification_key=qual_keys.get(metric), is_batting=is_batting,
            )
        )

    if depth != AnswerDepth.QUICK:
        # dot-ball control dimension (direct field on both BattingStats/BowlingStats)
        dims.append(
            _metric_dimension(
                collector, stats_list, "dot_ball_percentage", dimension_name="dot_ball_percentage",
                definition="percentage of balls faced with no run scored" if is_batting else "percentage of legal balls bowled with no run conceded",
                direction=batting_direction("dot_ball_percentage") if is_batting else bowling_direction("dot_ball_percentage"),
                qualification_key=None, is_batting=is_batting,
            )
        )
        if is_batting:
            boundary_pct = {s.display_name: _boundary_percentage(s) for s in stats_list}
            defined = {k: v for k, v in boundary_pct.items() if v is not None}
            leader = None
            if len(defined) >= 2:
                best = max(defined.values())
                leaders = [k for k, v in defined.items() if v == best]
                leader = leaders[0] if len(leaders) == 1 else None
            delta = abs(round(float(list(defined.values())[0]) - float(list(defined.values())[1]), 2)) if len(defined) == 2 else None
            evidence_item = collector.add(
                "DIMENSION", entities=names, values={"metric": "boundary_percentage", "values": boundary_pct, "leader": leader, "delta": delta},
                source_tool="story.comparison._boundary_percentage",
                significance="Percentage of balls faced that went for a four or six -- derived from BattingStats.fours/sixes/balls_faced.",
                sample_size=min((s.balls_faced for s in stats_list), default=None),
            )
            dims.append(
                DimensionResult(
                    dimension="boundary_percentage", definition="% of balls faced hit for four or six",
                    direction="higher_better", metric_values=boundary_pct, leader=leader, delta=delta,
                    sample_sizes={s.display_name: s.balls_faced for s in stats_list}, evidence_ids=[evidence_item.evidence_id],
                )
            )

        # Phase performance -- one dimension per phase, same core rate metric.
        phase_metric = "strike_rate" if is_batting else "economy"
        for phase in ("powerplay", "middle", "death"):
            phase_filters = replace(base_filters, phase=phase)
            phase_stats = compare_batting(player_ids, phase_filters, connection) if is_batting else compare_bowling(player_ids, phase_filters, connection)
            direction = batting_direction(phase_metric) if is_batting else bowling_direction(phase_metric)
            dims.append(
                _metric_dimension(
                    collector, phase_stats, phase_metric, dimension_name=f"{phase}_{phase_metric}",
                    definition=f"{phase} {phase_metric.replace('_', ' ')}", direction=direction,
                    qualification_key=None, is_batting=is_batting,
                )
            )

    claims: list[Claim] = []
    for dim in dims:
        _dimension_claim(claims, dim)
    conclusion = _compose_conclusion(names, dims)
    thin_dims = [d for d in dims if d.sample_sizes and min(d.sample_sizes.values()) < 20]
    overall_strength = "limited" if thin_dims else None
    overall_limitations = [f"sample size is small for: {d.dimension}" for d in thin_dims]
    make_claim(
        claims, conclusion, [eid for dim in dims for eid in dim.evidence_ids],
        strength_override=overall_strength, limitations=overall_limitations,
    )

    weighted_score = None
    if weight_profile is not None:
        validate_weight_profile(weight_profile, {d.dimension for d in dims})
        weighted_score = compute_weighted_score(dims, weight_profile)

    sections: list[StorySection] = [
        StorySection(kind="headline", title="Verdict", body=conclusion, claim_ids=[claims[-1].claim_id]),
    ]
    phase_dims = [d for d in dims if d.dimension.split("_")[0] in ("powerplay", "middle", "death")]
    metric_dims = [d for d in dims if d not in phase_dims]
    # Metric cards, not a combined bar chart: runs/average/strike_rate/etc. sit on
    # wildly different scales (e.g. runs in the thousands vs. strike rate ~100-200) --
    # a single shared-axis bar chart across them visually erases the smaller-scale
    # metrics rather than clarifying anything (caught by visually inspecting a real
    # generated report -- this phase's requirement 54 -- see docs/DECISIONS.md
    # "Phase 10: core metrics are shown as cards, not a mixed-scale bar chart").
    def _display_value(v: float | int | None) -> float | int | None:
        return round(v, 2) if isinstance(v, float) else v

    core_card = MetricCard(
        title="Core metrics",
        entity_values={
            name: {d.dimension.replace("_", " "): _display_value(d.metric_values.get(name)) for d in metric_dims}
            for name in names
        },
    )
    sections.append(
        StorySection(
            kind="evidence", title="Core metrics",
            evidence_ids=[eid for d in metric_dims for eid in d.evidence_ids],
            claim_ids=[c.claim_id for c in claims[:-1]],
            metric_cards=[core_card],
        )
    )
    if phase_dims:
        sections.append(
            StorySection(
                kind="chart", title="Phase performance", evidence_ids=[eid for d in phase_dims for eid in d.evidence_ids],
                visualization_ref="phase_comparison",
            )
        )

    season_evidence: list[Evidence] = []
    if depth == AnswerDepth.DEEP_DIVE:
        season_section, season_evidence = _season_progression_section(collector, player_ids, names, connection, role=role)
        if season_section is not None:
            sections.append(season_section)

    limitations = []
    if any(dim.qualification_met and False in dim.qualification_met.values() for dim in dims):
        limitations.append("Some rate-based metrics fall below the default qualification threshold for at least one player -- see per-dimension notes.")
    if weight_profile is None:
        limitations.append("No overall weighting was applied -- dimensions are reported independently; pass a weight_profile for a single weighted score.")

    methodology = [
        f"Comparison scope: {_describe_scope(base_filters)}.",
        "Every dimension is a direct field (or simple arithmetic over fields) from analytics.comparisons.compare_batting/compare_bowling -- never independently recomputed.",
        "Qualification thresholds follow analytics.qualification.DEFAULT_QUALIFICATIONS.",
    ]
    if weighted_score is not None:
        methodology.append(weighted_score.normalization_note)
        sections.append(
            StorySection(
                kind="methodology", title=f"Weighted score ({weight_profile.name})",
                body=", ".join(f"{k}: {v:.3f}" for k, v in weighted_score.scores.items()),
            )
        )
    sections.append(StorySection(kind="methodology", title="Methodology", body=" ".join(methodology)))

    viz_recs = []
    if phase_dims:
        viz_recs.append(VisualizationRecommendation(spec_type="phase_comparison", title="Phase performance", reason="Shows where each player's performance diverges by phase."))
    if depth == AnswerDepth.DEEP_DIVE:
        viz_recs.append(VisualizationRecommendation(spec_type="season_trend", title="Season progression", reason="Shows each player's trajectory across seasons."))

    headline = f"{' vs '.join(names)} — {role} comparison"
    return StoryResult(
        story_type=StoryType.PLAYER_COMPARISON, depth=depth, question=question, headline=headline, conclusion=conclusion,
        sections=sections, claims=claims, evidence=collector.items, dimension_results=dims, weighted_score=weighted_score,
        visualization_recommendations=viz_recs, methodology=methodology, limitations=limitations,
    )
