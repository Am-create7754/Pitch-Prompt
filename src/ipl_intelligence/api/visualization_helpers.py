"""Builds the `visualizations` dict for an `/api/ask` response when the agent
routed to Phase 9 (investigation) or Phase 10 (story) -- those routes don't carry
chart specs themselves (`InvestigationResult`/`StoryResult` only carry
`visualization_recommendations`, spec TYPE suggestions, never actual chart data --
see docs/AI_BOUNDARIES.md "Phase 8"/"Phase 10"). This module resolves the same
entities the story/investigation already identified (by display name, through the
same `query_engine.resolution.resolve_player` every other module uses) and calls
the existing `story.visual_narrative`/`match_intelligence` builders -- it never
invents a chart or recomputes a statistic. Best-effort: returns `{}` rather than
raising if a spec can't be confidently reconstructed, since a chart is a value-add
for `/ask`, never a reason to fail an otherwise-successful answer.
"""

from __future__ import annotations

import duckdb

from ipl_intelligence.investigation.models import InvestigationResult
from ipl_intelligence.match_intelligence.match import build_match_intelligence
from ipl_intelligence.query_engine.resolution import ResolutionStatus, resolve_player
from ipl_intelligence.story.models import StoryResult, StoryType
from ipl_intelligence.story.visual_narrative import (
    build_career_visualizations,
    build_comparison_visualizations,
    build_leaderboard_visualizations,
    build_match_story_visualizations,
    build_matchup_visualizations,
)
from ipl_intelligence.visualization.builders import (
    build_chase_pressure_spec,
    build_over_by_over_runs_spec,
    build_partnerships_spec,
    build_score_progression_spec,
)
from ipl_intelligence.visualization.spec import VisualizationSpec


def _role_from_dimensions(story: StoryResult) -> str:
    bowling_only = {"wickets", "economy"}
    if any(d.dimension in bowling_only for d in story.dimension_results):
        return "bowling"
    return "batting"


def _resolve(name: str, connection: duckdb.DuckDBPyConnection) -> str | None:
    resolution = resolve_player(name, connection)
    return resolution.resolved.id if resolution.status == ResolutionStatus.RESOLVED else None


def build_investigation_visualizations(investigation: InvestigationResult, connection: duckdb.DuckDBPyConnection) -> dict[str, VisualizationSpec]:
    try:
        mi = build_match_intelligence(investigation.match_id, connection=connection)
    except Exception:
        return {}
    # "score_progression" already highlights collapses (highlight_collapses=True) --
    # a separate "collapse_highlight" entry would just be the same chart again under
    # a second key (`build_collapse_highlight_spec` literally calls
    # `build_score_progression_spec` internally), so it's deliberately omitted here
    # even though a recommendation for it may exist (a real duplicate-chart bug
    # caught by visual inspection -- see docs/DECISIONS.md "Phase 11").
    specs = {
        "score_progression": build_score_progression_spec(mi, highlight_collapses=True),
        "over_by_over_runs": build_over_by_over_runs_spec(mi),
        "partnerships": build_partnerships_spec(mi),
    }
    if mi.chase_pressure:
        specs["chase_pressure"] = build_chase_pressure_spec(mi)
    return specs


def build_story_visualizations(story: StoryResult, connection: duckdb.DuckDBPyConnection) -> dict[str, VisualizationSpec]:
    try:
        if story.story_type == StoryType.MATCH_STORY and story.match_story is not None:
            return build_match_story_visualizations(story.match_story.match_id, connection)

        if story.story_type == StoryType.PLAYER_CAREER:
            entities = {e for item in story.evidence for e in item.entities}
            if len(entities) != 1:
                return {}
            player_id = _resolve(next(iter(entities)), connection)
            if player_id is None:
                return {}
            return build_career_visualizations(player_id, _role_from_dimensions(story), connection)

        if story.story_type == StoryType.PLAYER_COMPARISON:
            names = list({e for d in story.dimension_results for e in d.metric_values})
            ids = [pid for pid in (_resolve(n, connection) for n in names) if pid is not None]
            if len(ids) != 2:
                return {}
            return build_comparison_visualizations(ids, _role_from_dimensions(story), connection)

        if story.story_type == StoryType.MATCHUP_STORY:
            matchup_evidence = next((e for e in story.evidence if e.evidence_type == "MATCHUP_RECORD"), None)
            if matchup_evidence is None or len(matchup_evidence.entities) != 2:
                return {}
            batter_id = _resolve(matchup_evidence.entities[0], connection)
            bowler_id = _resolve(matchup_evidence.entities[1], connection)
            if batter_id is None or bowler_id is None:
                return {}
            return build_matchup_visualizations(batter_id, bowler_id, connection)

        if story.story_type == StoryType.LEADERBOARD_STORY:
            leaderboard_evidence = next((e for e in story.evidence if e.evidence_type == "LEADERBOARD"), None)
            if leaderboard_evidence is None:
                return {}
            metric = leaderboard_evidence.values.get("metric")
            role = "bowling" if metric in ("wickets", "economy") else "batting"
            return build_leaderboard_visualizations(metric, role, connection)
    except Exception:
        return {}
    return {}
