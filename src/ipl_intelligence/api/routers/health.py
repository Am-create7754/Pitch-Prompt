"""`/api/health` and `/api/meta` -- liveness plus the dataset-trust metadata this
phase's requirement 52 asks for (coverage, scale, AI configuration state)."""

from __future__ import annotations

import duckdb
from fastapi import APIRouter, Depends

from ipl_intelligence.ai import config as ai_config
from ipl_intelligence.api.dependencies import get_connection
from ipl_intelligence.api.models import MetaResponse

router = APIRouter()


@router.get("/health")
def health() -> dict:
    return {"status": "ok"}


@router.get("/meta", response_model=MetaResponse)
def meta(connection: duckdb.DuckDBPyConnection = Depends(get_connection)) -> MetaResponse:
    season_row = connection.execute("SELECT MIN(season_start_year), MAX(season_start_year) FROM matches").fetchone()
    season_min = str(season_row[0]) if season_row and season_row[0] is not None else None
    season_max = str(season_row[1]) if season_row and season_row[1] is not None else None
    match_count = connection.execute("SELECT COUNT(*) FROM matches").fetchone()[0]
    delivery_count = connection.execute("SELECT COUNT(*) FROM deliveries_resolved").fetchone()[0]
    player_count = connection.execute("SELECT COUNT(*) FROM players").fetchone()[0]

    provider_choice = ai_config.resolve_provider_choice()
    return MetaResponse(
        season_min=season_min, season_max=season_max, match_count=match_count,
        delivery_count=delivery_count, player_count=player_count,
        ai_provider=provider_choice, ai_configured=provider_choice is not None,
    )
