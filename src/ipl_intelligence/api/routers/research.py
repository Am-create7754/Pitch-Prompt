"""`POST /api/research` -- Phase 17's autonomous research agent as its own endpoint.
The same `research.service.run_research` the Ask route uses; this router only adapts
the request (bounded question, optional AI, a tool-call budget) and returns the
structured report plus the charts it references. See docs/RESEARCH_AGENT.md."""

from __future__ import annotations

import duckdb
from fastapi import APIRouter, Depends

from ipl_intelligence.ai.agent import Agent
from ipl_intelligence.api.dependencies import get_agent, get_connection
from ipl_intelligence.api.models import ResearchRequest, ResearchResponse
from ipl_intelligence.research.model import ResearchBudget
from ipl_intelligence.research.service import run_research

router = APIRouter()


@router.post("/research", response_model=ResearchResponse)
def research(
    req: ResearchRequest, agent: Agent | None = Depends(get_agent), connection: duckdb.DuckDBPyConnection = Depends(get_connection),
) -> ResearchResponse:
    provider = agent.provider if (req.ai_enabled and agent is not None) else None
    report, charts = run_research(req.question.strip(), connection, provider=provider, budget=ResearchBudget(max_tool_calls=req.max_tool_calls))
    return ResearchResponse(report=report, visualizations=charts)
