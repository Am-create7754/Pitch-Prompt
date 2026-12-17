"""`POST /api/ask` -- the main intelligence endpoint (this phase's requirement 7).
Routes through the EXACT same `ai.agent.Agent.ask` deterministic-first pipeline
every other surface (CLI, tests) uses -- this router adapts `AgentResponse` into a
stable, structured HTTP contract; it never re-implements routing logic.
"""

from __future__ import annotations

import time

import duckdb
from fastapi import APIRouter, Depends

from ipl_intelligence.ai.agent import Agent
from ipl_intelligence.ai.model import Route
from ipl_intelligence.api import sessions
from ipl_intelligence.api.dependencies import get_agent, get_connection
from ipl_intelligence.api.models import AskMetadata, AskRequest, AskResponse
from ipl_intelligence.api.visualization_helpers import build_investigation_visualizations, build_story_visualizations
from ipl_intelligence.query_engine.model import QueryIntent, QueryStatus
from ipl_intelligence.query_engine.registry import _ranking_limit
from ipl_intelligence.dna.service import player_dna
from ipl_intelligence.visualization.builders import (
    build_archetype_factor_spec, build_dna_profile_spec, build_leaderboard_spec, build_matchup_spec, build_phase_profile_spec,
    build_player_comparison_spec,
)
from ipl_intelligence.visualization.spec import VisualizationSpec

router = APIRouter()


def _safe_dump(obj: object) -> object:
    if isinstance(obj, list):
        return [_safe_dump(item) for item in obj]
    return obj.model_dump(mode="json") if hasattr(obj, "model_dump") else obj


def _simple_visualizations(canonical_query, data, connection: duckdb.DuckDBPyConnection) -> dict[str, VisualizationSpec]:
    """Builds a chart directly from data the agent ALREADY fetched wherever
    possible (matchup, compare_players, leaderboard); only issues one extra cheap
    query for a player's own season trend, since that's high-value and explicitly
    called out by this phase's brief. Never recomputes anything -- see
    `visualization.builders`."""
    if canonical_query is None or data is None:
        return {}
    intent = canonical_query.intent
    try:
        if intent == QueryIntent.MATCHUP and hasattr(data, "batter_id"):
            return {"matchup": build_matchup_spec(data)}
        if intent == QueryIntent.COMPARE_PLAYERS and isinstance(data, list) and data:
            return {"player_comparison": build_player_comparison_spec(data)}
        if intent == QueryIntent.LEADERBOARD and isinstance(data, list) and data:
            metric = canonical_query.ranking.metric if canonical_query.ranking else "runs"
            return {"leaderboard": build_leaderboard_spec(metric, data)}
        if intent == QueryIntent.PLAYER_STATS and canonical_query.player_id and canonical_query.season is None:
            from ipl_intelligence.analytics.comparisons import batting_by_season, bowling_by_season
            from ipl_intelligence.visualization.builders import build_season_trend_spec

            is_batting = canonical_query.stat_type is not None and canonical_query.stat_type.value == "batting"
            by_season = (
                batting_by_season(canonical_query.player_id, connection=connection) if is_batting
                else bowling_by_season(canonical_query.player_id, connection=connection)
            )
            if by_season:
                metric = "strike_rate" if is_batting else "economy"
                return {"season_trend": build_season_trend_spec(data.display_name, metric, by_season)}
    except Exception:
        # Visualization is a value-add for the /ask endpoint, never a reason to
        # fail an otherwise-successful answer -- degrade to no chart instead.
        return {}
    return {}


_CAPPED_INTENTS = frozenset({QueryIntent.LEADERBOARD, QueryIntent.MATCHUP_DISCOVERY, QueryIntent.RECORD_SEARCH})


def _result_context(canonical_query) -> dict | None:
    """What the engine actually executed, so a client can present the rows correctly
    (a comparison vs. a leaderboard, the ranking metric, the phase/season scope)
    without guessing from the data's shape."""
    if canonical_query is None:
        return None
    return {
        "intent": canonical_query.intent.value,
        "stat_type": canonical_query.stat_type.value if canonical_query.stat_type else None,
        "metric": canonical_query.ranking.metric if canonical_query.ranking else canonical_query.metric,
        "phase": canonical_query.phase,
        "season": canonical_query.season,
        # The row cap the engine applied, so a client can say "first 10 shown" instead
        # of implying a capped list is everything that matched.
        "limit": _ranking_limit(canonical_query) if canonical_query.intent in _CAPPED_INTENTS else None,
    }


def _comparison_differences(canonical_query, data) -> dict | None:
    """Player A minus Player B per statistic for a two-player comparison, computed
    here (Python) -- never in the browser (CLAUDE.md rule 1)."""
    from ipl_intelligence.analytics.comparisons import metric_differences

    if canonical_query is None or canonical_query.intent != QueryIntent.COMPARE_PLAYERS or not isinstance(data, list) or len(data) != 2:
        return None
    try:
        return metric_differences(data[0], data[1])
    except ValueError:
        return None


@router.post("/ask", response_model=AskResponse)
def ask(
    req: AskRequest, agent: Agent | None = Depends(get_agent), connection: duckdb.DuckDBPyConnection = Depends(get_connection),
) -> AskResponse:
    session_id, session = sessions.get_or_create(req.session_id)
    start = time.monotonic()

    if agent is None:
        return AskResponse(
            session_id=session_id, question=req.question, route=Route.BLOCKED.value,
            answer="The analytics dataset is not built yet on this server -- run the ingestion/rules/analytics pipeline first.",
            metadata=AskMetadata(route=Route.BLOCKED.value, iterations=0, duration_ms=0.0, tool_count=0, ai_enabled=req.ai_enabled, ai_used=False),
        )

    effective_agent = agent if req.ai_enabled else Agent(connection=connection, provider=None, max_iterations=agent.max_iterations)
    response = effective_agent.ask(req.question, session)
    duration_ms = (time.monotonic() - start) * 1000

    simple_result = None
    visualizations: dict[str, VisualizationSpec] = {}
    if response.investigation is not None:
        visualizations = build_investigation_visualizations(response.investigation, connection)
    elif response.research is not None:
        visualizations = dict(response.research_visualizations)
    elif response.weakness_report is not None or response.archetype_catalogs:
        if response.weakness_report is not None and response.weakness_report.eligible:
            wr = response.weakness_report
            dna = player_dna(wr.player_id, wr.role, connection)
            if dna is not None:
                visualizations = {f"phase_profile_{wr.role}": build_phase_profile_spec(dna)}
        elif response.archetype_catalogs:
            visualizations = {f"archetype_factors_{c.role}": build_archetype_factor_spec(c) for c in response.archetype_catalogs}
    elif response.dna_report is not None or response.dna_comparison is not None:
        if response.dna_report is not None:
            visualizations = {f"dna_{role}": build_dna_profile_spec([d]) for role, d in response.dna_report.dna.items() if d.eligible}
        elif response.dna_comparison.a.eligible and response.dna_comparison.b.eligible:
            cmp = response.dna_comparison
            visualizations = {f"dna_{cmp.role}_compare": build_dna_profile_spec([cmp.a, cmp.b])}
    elif response.story is not None:
        visualizations = build_story_visualizations(response.story, connection)
    elif response.search is not None:
        visualizations = {k: VisualizationSpec.model_validate(v) for k, v in (response.search.get("visualizations") or {}).items()}
    else:
        last_tool = response.tools_executed[-1] if response.tools_executed else None
        if last_tool is not None and last_tool.query_result is not None:
            qr = last_tool.query_result
            if qr.status == QueryStatus.SUCCESS and qr.data is not None:
                simple_result = {"result": _safe_dump(qr.data), "context": _result_context(qr.canonical_query)}
                differences = _comparison_differences(qr.canonical_query, qr.data)
                if differences is not None:
                    simple_result["differences"] = differences
                visualizations = _simple_visualizations(qr.canonical_query, qr.data, connection)

    return AskResponse(
        session_id=session_id, question=req.question, route=response.route.value, answer=response.answer,
        warnings=response.warnings, investigation=response.investigation, story=response.story, search=response.search,
        simple_result=simple_result, visualizations=visualizations, interpretation=response.interpretation,
        dna_report=response.dna_report, dna_comparison=response.dna_comparison,
        weakness_report=response.weakness_report, stronger_search=response.stronger_search, archetype_catalogs=response.archetype_catalogs,
        research=response.research,
        metadata=AskMetadata(
            route=response.route.value, iterations=response.iterations, duration_ms=duration_ms,
            tool_count=len(response.tools_executed), ai_enabled=req.ai_enabled, ai_used=response.route == Route.AI,
            model_calls=response.model_calls, input_tokens=response.input_tokens, output_tokens=response.output_tokens,
        ),
    )
