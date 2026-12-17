"""`/api/health` and `/api/meta` -- liveness plus the dataset-trust metadata this
phase's requirement 52 asks for (coverage, scale, AI configuration state)."""

from __future__ import annotations

import duckdb
from fastapi import APIRouter, Depends

from ipl_intelligence.ai import config as ai_config
from ipl_intelligence.ai.agent import Agent
from ipl_intelligence.api.dependencies import get_agent, get_connection
from ipl_intelligence.api.models import MetaResponse

router = APIRouter()


@router.get("/health")
def health() -> dict:
    return {"status": "ok"}


@router.get("/meta", response_model=MetaResponse)
def meta(connection: duckdb.DuckDBPyConnection = Depends(get_connection), agent: Agent | None = Depends(get_agent)) -> MetaResponse:
    # The raw season codes of the first and last match ("2007/08", "2026") -- so a client
    # shows them through `season_labels` as the IPL years they're known by (2008-2026);
    # the start year alone ("2007") can't be translated and misdates the first season.
    season_row = connection.execute("SELECT arg_min(season_raw, start_date), arg_max(season_raw, start_date) FROM matches").fetchone()
    season_min = str(season_row[0]) if season_row and season_row[0] is not None else None
    season_max = str(season_row[1]) if season_row and season_row[1] is not None else None
    match_count = connection.execute("SELECT COUNT(*) FROM matches").fetchone()[0]
    delivery_count = connection.execute("SELECT COUNT(*) FROM deliveries_resolved").fetchone()[0]
    player_count = connection.execute("SELECT COUNT(*) FROM players").fetchone()[0]

    season_labels = {
        raw: str(first)
        for raw, first, last in connection.execute(
            "SELECT season_raw, MIN(year(CAST(start_date AS DATE))), MAX(year(CAST(start_date AS DATE))) FROM matches GROUP BY season_raw"
        ).fetchall()
        if first is not None and first == last
    }
    team_labels = dict(connection.execute("SELECT team_id, raw_name FROM teams WHERE team_id IS NOT NULL").fetchall())
    venue_labels = dict(connection.execute("SELECT venue_id, display_name FROM venues WHERE venue_id IS NOT NULL").fetchall())
    provider_choice = ai_config.resolve_provider_choice()
    return MetaResponse(
        season_min=season_min, season_max=season_max, match_count=match_count,
        delivery_count=delivery_count, player_count=player_count,
        ai_provider=provider_choice, ai_configured=provider_choice is not None, season_labels=season_labels,
        team_labels=team_labels, venue_labels=venue_labels,
        ai_unavailable_reason=getattr(agent.provider, "unavailable_reason", None) if agent is not None and agent.provider is not None else None,
    )
