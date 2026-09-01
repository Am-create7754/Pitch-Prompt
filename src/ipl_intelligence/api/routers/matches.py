"""`/api/matches/*` -- search, full match detail (reuses Phase 8's
`MatchIntelligence` + chart specs directly, one response, no N+1 requests -- this
phase's requirement 38), match investigation (Phase 9), and match story (Phase 10).
"""

from __future__ import annotations

import duckdb
from fastapi import APIRouter, Depends, Query

from ipl_intelligence.api.dependencies import get_connection
from ipl_intelligence.api.models import EntityHit, InvestigationRequestBody, InvestigationResponse, MatchDetailResponse, StoryResponse
from ipl_intelligence.api.search import search_matches
from ipl_intelligence.investigation.models import InvestigationType
from ipl_intelligence.investigation.planner import investigate
from ipl_intelligence.match_intelligence.match import build_match_intelligence
from ipl_intelligence.story.models import AnswerDepth, StoryType
from ipl_intelligence.story.planner import answer_story_request
from ipl_intelligence.story.visual_narrative import build_match_story_visualizations
from ipl_intelligence.visualization.builders import (
    build_chase_pressure_spec,
    build_collapse_highlight_spec,
    build_over_by_over_runs_spec,
    build_partnerships_spec,
    build_phase_comparison_spec,
    build_score_progression_spec,
)

router = APIRouter()


@router.get("/matches/search", response_model=list[EntityHit])
def search(q: str = Query(min_length=1, max_length=60), connection: duckdb.DuckDBPyConnection = Depends(get_connection)) -> list[EntityHit]:
    return search_matches(q, connection)


def _build_match_visualizations(mi) -> dict:
    specs = {
        "score_progression": build_score_progression_spec(mi, highlight_collapses=True),
        "over_by_over_runs": build_over_by_over_runs_spec(mi),
        "partnerships": build_partnerships_spec(mi),
    }
    if mi.collapses:
        specs["collapse_highlight"] = build_collapse_highlight_spec(mi)
    if mi.chase_pressure:
        specs["chase_pressure"] = build_chase_pressure_spec(mi)
    for innings in mi.innings:
        specs[f"phase_comparison_innings_{innings.innings_number}"] = build_phase_comparison_spec(
            f"{innings.batting_team} — phase breakdown",
            {"powerplay": innings.powerplay_runs, "middle": innings.middle_runs, "death": innings.death_runs},
        )
    return specs


@router.get("/matches/{match_id}", response_model=MatchDetailResponse)
def detail(match_id: str, connection: duckdb.DuckDBPyConnection = Depends(get_connection)) -> MatchDetailResponse:
    mi = build_match_intelligence(match_id, connection=connection)
    return MatchDetailResponse(match=mi, visualizations=_build_match_visualizations(mi))


@router.post("/matches/{match_id}/investigate", response_model=InvestigationResponse)
def investigate_match(
    match_id: str, body: InvestigationRequestBody, connection: duckdb.DuckDBPyConnection = Depends(get_connection)
) -> InvestigationResponse:
    result = investigate(match_id, body.investigation_type, connection, team_focus_text=body.team_focus)
    mi = build_match_intelligence(match_id, connection=connection)
    return InvestigationResponse(investigation=result, visualizations=_build_match_visualizations(mi))


@router.get("/matches/{match_id}/investigate", response_model=InvestigationResponse)
def investigate_match_get(
    match_id: str, investigation_type: InvestigationType = InvestigationType.MATCH_EXPLANATION,
    team_focus: str | None = Query(default=None, max_length=200), connection: duckdb.DuckDBPyConnection = Depends(get_connection),
) -> InvestigationResponse:
    result = investigate(match_id, investigation_type, connection, team_focus_text=team_focus)
    mi = build_match_intelligence(match_id, connection=connection)
    return InvestigationResponse(investigation=result, visualizations=_build_match_visualizations(mi))


@router.get("/matches/{match_id}/story", response_model=StoryResponse)
def match_story(
    match_id: str, depth: AnswerDepth = AnswerDepth.ANALYSIS, connection: duckdb.DuckDBPyConnection = Depends(get_connection)
) -> StoryResponse:
    story = answer_story_request(StoryType.MATCH_STORY, connection, match_id=match_id, depth=depth)
    visualizations = build_match_story_visualizations(match_id, connection)
    return StoryResponse(story=story, visualizations=visualizations)
