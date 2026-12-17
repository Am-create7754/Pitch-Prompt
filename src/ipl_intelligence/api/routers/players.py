"""`/api/players/*` -- search/autocomplete, career+phase profile, and career story
(Phase 10). Never a separate frontend-maintained player list (this phase's
requirement 15) -- every name comes from `players`/`analytics` directly.
"""

from __future__ import annotations

import duckdb
from fastapi import APIRouter, Depends, Query

from ipl_intelligence.analytics.db import resolve_display_name
from ipl_intelligence.analytics.filters import AnalyticsFilters
from ipl_intelligence.api.dependencies import get_connection
from ipl_intelligence.api.models import (
    ArchetypesResponse, DnaCompareResponse, DnaResponse, EntityHit, PlayerProfileResponse, PlayerRole, StoryResponse,
    StrongerResponse, WeaknessResponse,
)
from ipl_intelligence.api.search import search_players
from ipl_intelligence.story.models import AnswerDepth, StoryType
from ipl_intelligence.story.planner import answer_story_request
from ipl_intelligence.story.visual_narrative import build_career_visualizations
from ipl_intelligence.dna.crossquery import stronger_search
from ipl_intelligence.dna.service import DnaError, archetype_catalog, compare_dna, dna_report
from ipl_intelligence.dna.service import player_dna as build_player_dna
from ipl_intelligence.dna.weakness import weakness_report
from ipl_intelligence.visualization.builders import (
    build_archetype_factor_spec, build_dna_profile_spec, build_phase_comparison_spec, build_phase_profile_spec,
)

router = APIRouter()


@router.get("/players/search", response_model=list[EntityHit])
def search(q: str = Query(min_length=1, max_length=60), connection: duckdb.DuckDBPyConnection = Depends(get_connection)) -> list[EntityHit]:
    return search_players(q, connection)


@router.get("/players/{player_id}", response_model=PlayerProfileResponse)
def profile(player_id: str, connection: duckdb.DuckDBPyConnection = Depends(get_connection)) -> PlayerProfileResponse:
    from ipl_intelligence.analytics.batting import get_batting_stats
    from ipl_intelligence.analytics.bowling import get_bowling_stats

    display_name = resolve_display_name(connection, player_id)
    career_batting = get_batting_stats(AnalyticsFilters(player_id=player_id), connection=connection)
    career_bowling = get_bowling_stats(AnalyticsFilters(player_id=player_id), connection=connection)

    is_batter = career_batting.balls_faced > 0
    is_bowler = career_bowling.legal_balls > 0
    role = PlayerRole.ALL_ROUNDER if (is_batter and is_bowler) else (PlayerRole.BOWLER if is_bowler else PlayerRole.BATTER)

    phase_batting, phase_bowling = {}, {}
    for phase in ("powerplay", "middle", "death"):
        if is_batter:
            stats = get_batting_stats(AnalyticsFilters(player_id=player_id, phase=phase), connection=connection)
            if stats.balls_faced > 0:
                phase_batting[phase] = stats
        if is_bowler:
            stats = get_bowling_stats(AnalyticsFilters(player_id=player_id, phase=phase), connection=connection)
            if stats.legal_balls > 0:
                phase_bowling[phase] = stats

    visualizations = {}
    if is_batter:
        visualizations.update(build_career_visualizations(player_id, "batting", connection))
        if phase_batting:
            visualizations["phase_comparison_batting"] = build_phase_comparison_spec(
                f"{display_name} — batting by phase",
                {p: s.runs for p, s in phase_batting.items()},
                {p: s.strike_rate for p, s in phase_batting.items()},
            )
    if is_bowler:
        bowling_specs = build_career_visualizations(player_id, "bowling", connection)
        visualizations.update({f"bowling_{k}": v for k, v in bowling_specs.items()})
        if phase_bowling:
            visualizations["phase_comparison_bowling"] = build_phase_comparison_spec(
                f"{display_name} — bowling by phase",
                {p: s.wickets for p, s in phase_bowling.items()},
                {p: s.economy for p, s in phase_bowling.items()},
            )

    return PlayerProfileResponse(
        player_id=player_id, display_name=display_name, role=role,
        career_batting=career_batting if is_batter else None,
        career_bowling=career_bowling if is_bowler else None,
        phase_batting=phase_batting, phase_bowling=phase_bowling, visualizations=visualizations,
    )


@router.get("/players/{player_id}/story", response_model=StoryResponse)
def career_story(
    player_id: str, role: str = Query(default="batting", pattern="^(batting|bowling)$"),
    depth: AnswerDepth = AnswerDepth.ANALYSIS, connection: duckdb.DuckDBPyConnection = Depends(get_connection),
) -> StoryResponse:
    story = answer_story_request(StoryType.PLAYER_CAREER, connection, player_ids=[player_id], role=role, depth=depth)
    visualizations = build_career_visualizations(player_id, role, connection)
    return StoryResponse(story=story, visualizations=visualizations)


@router.get("/players/{player_id}/dna", response_model=DnaResponse)
def player_dna(
    player_id: str, limit: int = Query(default=5, ge=1, le=10), connection: duckdb.DuckDBPyConnection = Depends(get_connection),
) -> DnaResponse:
    """Phase 15: the player's batting and/or bowling DNA and most similar players."""
    resolve_display_name(connection, player_id)  # 404 for an unknown id
    report = dna_report(player_id, connection, limit=limit)
    visualizations = {f"dna_{role}": build_dna_profile_spec([dna]) for role, dna in report.dna.items() if dna.eligible}
    return DnaResponse(report=report, visualizations=visualizations)


@router.get("/players/{player_id}/dna/compare/{other_id}", response_model=DnaCompareResponse)
def player_dna_compare(
    player_id: str, other_id: str, role: str = Query(default="batting", pattern="^(batting|bowling)$"),
    connection: duckdb.DuckDBPyConnection = Depends(get_connection),
) -> DnaCompareResponse:
    """Phase 15: two players' DNA of the same role side by side, with the explained
    similarity."""
    resolve_display_name(connection, player_id)
    resolve_display_name(connection, other_id)
    comparison = compare_dna(player_id, other_id, role, connection)
    visualizations = {}
    if comparison.a.eligible and comparison.b.eligible:
        visualizations[f"dna_{role}_compare"] = build_dna_profile_spec([comparison.a, comparison.b])
    return DnaCompareResponse(comparison=comparison, visualizations=visualizations)


_ROLE = Query(default=None, pattern="^(batting|bowling)$")


def _role_for(player_id: str, role: str | None, connection) -> str:
    """The requested role, else the player's primary role (Phase 15), else batting."""
    return role or dna_report(player_id, connection).primary_role or "batting"


@router.get("/players/{player_id}/weaknesses", response_model=WeaknessResponse)
def player_weaknesses(player_id: str, role: str | None = _ROLE, connection: duckdb.DuckDBPyConnection = Depends(get_connection)) -> WeaknessResponse:
    """Phase 16: archetype, strengths and statistically meaningful weaknesses."""
    resolve_display_name(connection, player_id)
    role = _role_for(player_id, role, connection)
    report = weakness_report(player_id, role, connection)
    if report is None:
        raise DnaError(f"This player has no {role} record in the dataset.")
    visualizations = {}
    dna = build_player_dna(player_id, role, connection)
    if report.eligible and dna is not None:
        visualizations[f"phase_profile_{role}"] = build_phase_profile_spec(dna)
    return WeaknessResponse(report=report, visualizations=visualizations)


@router.get("/players/{player_id}/similar-stronger", response_model=StrongerResponse)
def player_similar_stronger(
    player_id: str, role: str | None = _ROLE, dimension: str | None = Query(default=None, max_length=40),
    connection: duckdb.DuckDBPyConnection = Depends(get_connection),
) -> StrongerResponse:
    """Phase 16: similar players (Phase 15) who are stronger in this player's weakest
    area -- or in `dimension`, a DNA dimension key such as "death_strike_rate"."""
    resolve_display_name(connection, player_id)
    role = _role_for(player_id, role, connection)
    search = stronger_search(player_id, role, connection, dimension)
    if search is None:
        raise DnaError(f"This player has no {role} record in the dataset.")
    return StrongerResponse(search=search)


@router.get("/archetypes", response_model=ArchetypesResponse)
def archetypes(role: str = Query(default="batting", pattern="^(batting|bowling)$"), connection: duckdb.DuckDBPyConnection = Depends(get_connection)) -> ArchetypesResponse:
    """Phase 16: the data-discovered archetypes for a role, with what defines each."""
    catalog = archetype_catalog(role, connection)
    return ArchetypesResponse(catalog=catalog, visualizations={f"archetype_factors_{role}": build_archetype_factor_spec(catalog)})
