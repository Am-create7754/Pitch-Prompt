"""`/api/compare` and `/api/matchup` -- Phase 10's Comparative Intelligence Engine
and matchup stories, exposed as one request each (this phase's requirement 16:
"Comparison Lab" is a major feature). Player-name resolution happens inside
`story.planner.answer_story_request` (Phase 5's real `resolve_player`) -- this
router never resolves an entity itself.
"""

from __future__ import annotations

import duckdb
from fastapi import APIRouter, Depends

from ipl_intelligence.analytics.filters import AnalyticsFilters
from ipl_intelligence.api.dependencies import get_connection
from ipl_intelligence.api.models import CompareRequest, MatchupRequest, StoryResponse
from ipl_intelligence.story.models import StoryType, WeightProfile
from ipl_intelligence.story.planner import answer_story_request
from ipl_intelligence.story.visual_narrative import build_comparison_visualizations, build_matchup_visualizations
from ipl_intelligence.query_engine.resolution import ResolutionStatus, resolve_player

router = APIRouter()


def _filters(req: CompareRequest | MatchupRequest, connection: duckdb.DuckDBPyConnection):
    opponent_id = None
    if getattr(req, "opponent_team", None):
        from ipl_intelligence.query_engine.resolution import resolve_team

        resolution = resolve_team(req.opponent_team, connection)
        if resolution.status == ResolutionStatus.RESOLVED:
            opponent_id = resolution.resolved.id
    return AnalyticsFilters(
        season=req.season, phase=req.phase,
        opponent_team_id=opponent_id if getattr(req, "opponent_team", None) else None,
    )


@router.post("/compare", response_model=StoryResponse)
def compare(req: CompareRequest, connection: duckdb.DuckDBPyConnection = Depends(get_connection)) -> StoryResponse:
    weight_profile = WeightProfile(name="user-selected", weights=req.weights) if req.weights else None
    filters = _filters(req, connection)
    story = answer_story_request(
        StoryType.PLAYER_COMPARISON, connection, players=req.players, role=req.role,
        filters=filters, depth=req.depth, weight_profile=weight_profile,
    )

    player_ids = []
    for name in req.players:
        resolution = resolve_player(name, connection)
        if resolution.status == ResolutionStatus.RESOLVED:
            player_ids.append(resolution.resolved.id)
    visualizations = build_comparison_visualizations(player_ids, req.role, connection, filters=filters) if len(player_ids) == 2 else {}
    return StoryResponse(story=story, visualizations=visualizations)


@router.post("/matchup", response_model=StoryResponse)
def matchup(req: MatchupRequest, connection: duckdb.DuckDBPyConnection = Depends(get_connection)) -> StoryResponse:
    filters = AnalyticsFilters(season=req.season, phase=req.phase)
    story = answer_story_request(
        StoryType.MATCHUP_STORY, connection, batter=req.batter, bowler=req.bowler, filters=filters, depth=req.depth,
    )
    batter_res = resolve_player(req.batter, connection)
    bowler_res = resolve_player(req.bowler, connection)
    visualizations = {}
    if batter_res.status == ResolutionStatus.RESOLVED and bowler_res.status == ResolutionStatus.RESOLVED:
        visualizations = build_matchup_visualizations(batter_res.resolved.id, bowler_res.resolved.id, connection, filters=filters)
    return StoryResponse(story=story, visualizations=visualizations)
