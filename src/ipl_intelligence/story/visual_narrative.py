"""The Visual Story Engine (this phase's requirements 24-26): selects and builds the
`VisualizationSpec`s a story's sections reference, reusing Phase 8's builders/renderer
wherever the existing contract already fits (`player_comparison`, `season_trend`,
`matchup`, `leaderboard`, and every match-intelligence chart) and adding exactly ONE
new spec shape -- a multi-entity phase comparison -- where the existing single-entity
`build_phase_comparison_spec` doesn't fit a comparison story. Every value plotted here
comes from an `analytics`/`match_intelligence` function already called elsewhere in
`story/` -- this module never invents a chart number (CLAUDE.md rule 16/AI_BOUNDARIES).
"""

from __future__ import annotations

import duckdb

from ipl_intelligence.analytics.comparisons import batting_by_season, bowling_by_season, compare_batting, compare_bowling
from ipl_intelligence.analytics.filters import AnalyticsFilters
from ipl_intelligence.analytics.matchups import get_matchup
from ipl_intelligence.analytics.models import BattingStats, BowlingStats
from ipl_intelligence.match_intelligence.match import build_match_intelligence
from ipl_intelligence.visualization.builders import (
    build_chase_pressure_spec,
    build_collapse_highlight_spec,
    build_leaderboard_spec,
    build_matchup_spec,
    build_over_by_over_runs_spec,
    build_partnerships_spec,
    build_player_comparison_spec,
    build_score_progression_spec,
    build_season_trend_spec,
)
from ipl_intelligence.visualization.spec import DataSeries, SeriesPoint, VisualizationSpec, unsupported_spec


def build_multi_entity_season_trend_spec(metric: str, values_by_entity_and_season: dict[str, dict[str, float | None]]) -> VisualizationSpec:
    """One line series per entity, sharing a season x-axis -- the multi-entity
    counterpart of `visualization.builders.build_season_trend_spec` (that function is
    single-entity). A season absent for an entity is simply absent from that
    entity's series (never interpolated/zero-filled), matching the single-entity
    builder's own documented rule."""
    all_seasons = sorted({s for by_season in values_by_entity_and_season.values() for s in by_season})
    series = [
        DataSeries(
            kind="line", name=entity,
            points=[SeriesPoint(x=s, y=by_season[s]) for s in all_seasons if by_season.get(s) is not None],
        )
        for entity, by_season in values_by_entity_and_season.items()
    ]
    return VisualizationSpec(
        spec_type="season_trend", title=f"Season progression — {metric.replace('_', ' ').title()}",
        x_label="Season", y_label=metric.replace("_", " ").title(), series=series, category_labels=all_seasons,
    )


def build_multi_entity_phase_comparison_spec(phase_metric: str, values_by_entity_and_phase: dict[str, dict[str, float | None]]) -> VisualizationSpec:
    """One bar series per entity, grouped by phase (powerplay/middle/death) -- the
    multi-entity counterpart of `visualization.builders.build_phase_comparison_spec`
    (that function is single-entity: runs by phase for one player/team). Built from
    values the caller already computed (per-phase `compare_batting`/`compare_bowling`
    calls) -- never derived here."""
    phases = ["powerplay", "middle", "death"]
    series = [
        DataSeries(kind="bar", name=entity, points=[SeriesPoint(x=p, y=values_by_entity_and_phase[entity].get(p)) for p in phases])
        for entity in values_by_entity_and_phase
    ]
    return VisualizationSpec(
        spec_type="phase_comparison", title=f"Phase comparison — {phase_metric.replace('_', ' ')}",
        x_label="Phase", y_label=phase_metric.replace("_", " ").title(), series=series, category_labels=phases,
    )


def build_comparison_visualizations(
    player_ids: list[str], role: str, connection: duckdb.DuckDBPyConnection, *, filters: AnalyticsFilters | None = None
) -> dict[str, VisualizationSpec]:
    is_batting = role == "batting"
    base_filters = filters or AnalyticsFilters()
    stats: list[BattingStats] | list[BowlingStats] = (
        compare_batting(player_ids, base_filters, connection) if is_batting else compare_bowling(player_ids, base_filters, connection)
    )
    specs = {"player_comparison": build_player_comparison_spec(stats)}

    phase_metric = "strike_rate" if is_batting else "economy"
    from dataclasses import replace

    phase_values: dict[str, dict[str, float | None]] = {s.display_name: {} for s in stats}
    for phase in ("powerplay", "middle", "death"):
        phase_stats = (
            compare_batting(player_ids, replace(base_filters, phase=phase), connection)
            if is_batting else compare_bowling(player_ids, replace(base_filters, phase=phase), connection)
        )
        for s in phase_stats:
            phase_values[s.display_name][phase] = getattr(s, phase_metric)
    specs["phase_comparison"] = build_multi_entity_phase_comparison_spec(phase_metric, phase_values)

    volume_metric = "runs" if is_batting else "wickets"
    season_values: dict[str, dict[str, float | None]] = {}
    for pid, s in zip(player_ids, stats):
        by_season = batting_by_season(pid, connection=connection) if is_batting else bowling_by_season(pid, connection=connection)
        season_values[s.display_name] = {season: getattr(st, volume_metric) for season, st in by_season.items()}
    specs["season_trend"] = build_multi_entity_season_trend_spec(volume_metric, season_values)

    return specs


def build_career_visualizations(player_id: str, role: str, connection: duckdb.DuckDBPyConnection) -> dict[str, VisualizationSpec]:
    """Keys: "season_trend" (career-wide volume) and, when DEEP_DIVE phase-evolution
    data exists, "season_trend_powerplay"/"season_trend_middle"/"season_trend_death"
    -- matching `story.career.build_career_story`'s per-phase `visualization_ref`s
    exactly, so each phase section renders its OWN chart rather than all three
    silently sharing the career-wide one (a real bug caught by visually inspecting a
    generated report -- see docs/DECISIONS.md "Phase 10: per-phase career evolution
    charts must not share one visualization_ref")."""
    is_batting = role == "batting"
    by_season = batting_by_season(player_id, connection=connection) if is_batting else bowling_by_season(player_id, connection=connection)
    if not by_season:
        return {"season_trend": unsupported_spec("season_trend", "No season data available for this player.")}
    display_name = next(iter(by_season.values())).display_name
    volume_metric = "runs" if is_batting else "wickets"
    specs = {"season_trend": build_season_trend_spec(display_name, volume_metric, by_season)}

    phase_metric = "strike_rate" if is_batting else "economy"
    for phase in ("powerplay", "middle", "death"):
        phase_by_season = (
            batting_by_season(player_id, filters=AnalyticsFilters(phase=phase), connection=connection)
            if is_batting else bowling_by_season(player_id, filters=AnalyticsFilters(phase=phase), connection=connection)
        )
        if any(getattr(st, phase_metric) is not None for st in phase_by_season.values()):
            specs[f"season_trend_{phase}"] = build_season_trend_spec(display_name, phase_metric, phase_by_season)
    return specs


def build_matchup_visualizations(
    batter_id: str, bowler_id: str, connection: duckdb.DuckDBPyConnection, *, filters: AnalyticsFilters | None = None
) -> dict[str, VisualizationSpec]:
    matchup = get_matchup(batter_id, bowler_id, filters, connection)
    return {"matchup": build_matchup_spec(matchup)}


def build_leaderboard_visualizations(
    metric: str, role: str, connection: duckdb.DuckDBPyConnection, *, filters=None, qualification=None, limit: int = 10
) -> dict[str, VisualizationSpec]:
    from ipl_intelligence.analytics.batting import batting_leaderboard
    from ipl_intelligence.analytics.bowling import bowling_leaderboard

    rows = (
        batting_leaderboard(metric, filters=filters, qualification=qualification, limit=limit, connection=connection)
        if role == "batting" else bowling_leaderboard(metric, filters=filters, qualification=qualification, limit=limit, connection=connection)
    )
    return {"leaderboard": build_leaderboard_spec(metric, rows)}


def build_match_story_visualizations(match_id: str, connection: duckdb.DuckDBPyConnection) -> dict[str, VisualizationSpec]:
    """Reuses Phase 8's match-intelligence builders directly -- a match story never
    builds its own chart primitives from raw deliveries."""
    mi = build_match_intelligence(match_id, connection=connection)
    specs = {
        "score_progression": build_score_progression_spec(mi, highlight_collapses=True),
        "over_by_over_runs": build_over_by_over_runs_spec(mi),
        "partnerships": build_partnerships_spec(mi),
    }
    if mi.collapses:
        specs["collapse_highlight"] = build_collapse_highlight_spec(mi)
    if mi.chase_pressure:
        specs["chase_pressure"] = build_chase_pressure_spec(mi)
    return specs
