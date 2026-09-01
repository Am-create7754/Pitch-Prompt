"""`/api/leaderboards` -- Phase 10's leaderboard story (this phase's requirement 28):
qualification, gap-to-#2, and a ranking chart, never a bare unqualified top-N list."""

from __future__ import annotations

import duckdb
from fastapi import APIRouter, Depends, Query

from ipl_intelligence.analytics.filters import AnalyticsFilters
from ipl_intelligence.api.dependencies import get_connection
from ipl_intelligence.api.models import StoryResponse
from ipl_intelligence.story.models import AnswerDepth, StoryType
from ipl_intelligence.story.planner import answer_story_request
from ipl_intelligence.story.visual_narrative import build_leaderboard_visualizations

router = APIRouter()


@router.get("/leaderboards", response_model=StoryResponse)
def leaderboard(
    metric: str = Query(max_length=40), role: str = Query(default="batting", pattern="^(batting|bowling)$"),
    season: str | None = Query(default=None, max_length=20), phase: str | None = Query(default=None, pattern="^(powerplay|middle|death)$"),
    limit: int = Query(default=10, ge=1, le=50), depth: AnswerDepth = AnswerDepth.ANALYSIS,
    connection: duckdb.DuckDBPyConnection = Depends(get_connection),
) -> StoryResponse:
    filters = AnalyticsFilters(season=season, phase=phase)
    story = answer_story_request(StoryType.LEADERBOARD_STORY, connection, metric=metric, role=role, filters=filters, depth=depth)
    visualizations = build_leaderboard_visualizations(metric, role, connection, filters=filters, limit=limit)
    return StoryResponse(story=story, visualizations=visualizations)
