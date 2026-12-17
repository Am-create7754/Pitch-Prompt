"""Phase 13 -- Universal Search + Cricket Detective endpoints (brief section 24).
Routes straight into `search.service.run_search` -- the exact same function
`ai.agent.Agent`'s `/api/ask` routing hook uses, so the API never re-implements
search logic (this project's "no parallel analytics systems" rule).

Request body: EITHER `{"question": "..."}` (natural language) OR `{"query": {...}}`
(a full `CricketQuery` -- the frontend's "edit search" flow resubmits the structured
AST directly rather than re-parsing text). FastAPI validates the body shape (422 on
a malformed one); `validator.validate_query` inside `run_search` then applies the
same semantic checks an AI-produced query gets.
"""

from __future__ import annotations

import duckdb
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator, model_validator

from ipl_intelligence.ai.agent import Agent
from ipl_intelligence.api.dependencies import get_agent, get_connection
from ipl_intelligence.search.model import CricketQuery, SearchError, SearchResponse, SearchWarningCode
from ipl_intelligence.search.patterns import DEFAULT_THRESHOLDS, PATTERN_DEFINITIONS, PatternThresholds
from ipl_intelligence.search.registry import describe_capabilities
from ipl_intelligence.search.service import run_search

router = APIRouter()

EXAMPLE_SEARCHES = (
    "Find successful 180+ chases",
    "Find successful chases where 3 wickets fell before 50",
    "Find death bowlers with economy below 8",
    "Find innings with at least 100 runs in 2016",
    "Find batters with strike rate above 200 and at least 50 runs",
    "Find century partnerships for RCB",
    "Find matches where 4 wickets fell before 50",
    "Find Virat Kohli innings where he was below 100 strike rate after 20 balls but finished above 150",
    "Find bowlers who dismissed Virat Kohli 5 or more times",
    "Find chases that needed 50+ off the last 4 overs and won",
)
EXAMPLE_DETECTIVE = (
    "Find matches where a team collapsed but recovered and won",
    "Find chases with a partnership rescue",
    "Find close finishes after 2020",
    "Find RCB collapses in 2019",
    "Find matches with a late collapse",
    "Find comeback wins since 2018",
)


class SearchRequest(BaseModel):
    question: str | None = Field(default=None, min_length=1, max_length=500)
    query: CricketQuery | None = None
    use_ai: bool = True
    """False forces deterministic parsing only (the AI-assisted parser is never
    consulted, even when a provider is configured)."""

    @field_validator("question")
    @classmethod
    def _strip(cls, v: str | None) -> str | None:
        if v is None:
            return v
        stripped = v.strip()
        if not stripped:
            raise ValueError("question must not be blank")
        return stripped

    @model_validator(mode="after")
    def _exactly_one(self) -> SearchRequest:
        if (self.question is None) == (self.query is None):
            raise ValueError("provide exactly one of `question` or `query`")
        return self


def _run(req: SearchRequest, agent: Agent | None, connection) -> SearchResponse:
    provider = agent.provider if (agent is not None and req.use_ai) else None
    if req.query is not None:
        return run_search(query=req.query, connection=connection, provider=provider)
    return run_search(question=req.question, connection=connection, provider=provider)


@router.post("/search", response_model=SearchResponse)
def search(req: SearchRequest, agent: Agent | None = Depends(get_agent), connection: duckdb.DuckDBPyConnection = Depends(get_connection)) -> SearchResponse:
    return _run(req, agent, connection)


def _pattern_catalog() -> list[dict]:
    fields = PatternThresholds.model_fields
    return [
        {
            "pattern": d.pattern.value, "name": d.name, "description": d.description, "definition": d.definition,
            "strength": d.strength, "phrases": list(d.phrases),
            "thresholds": [
                {"name": t, "default": getattr(DEFAULT_THRESHOLDS, t), "description": fields[t].description} for t in d.thresholds
            ],
        }
        for d in PATTERN_DEFINITIONS.values()
    ]


class RefineRequest(BaseModel):
    query: CricketQuery
    text: str = Field(min_length=1, max_length=200)


@router.post("/search/refine", response_model=SearchResponse)
def refine(req: RefineRequest, connection: duckdb.DuckDBPyConnection = Depends(get_connection)) -> SearchResponse:
    """Applies a terse follow-up ("Only after 2020", "Only RCB", "Where 3 wickets
    fell before 50") to an existing structured query -- `parser.parse_refinement`,
    the same function `/api/ask` uses for search follow-ups. Never calls AI."""
    from ipl_intelligence.search.parser import parse_refinement

    refined = parse_refinement(req.text, req.query)
    if refined is None:
        response = run_search(query=req.query, connection=connection)
        response.errors.insert(0, SearchError(
            code=SearchWarningCode.INVALID_QUERY,
            message=f"Couldn't apply {req.text!r} as a refinement -- try e.g. \"only after 2020\", \"only RCB\", \"where 3 wickets fell before 50\", \"top 5\".",
        ))
        response.items, response.evidence, response.visualizations = [], {}, {}
        response.result_count = response.total_count = 0
        return response
    return run_search(query=refined, connection=connection)


@router.get("/search/capabilities")
def search_capabilities() -> dict:
    caps = describe_capabilities()
    caps["patterns"] = _pattern_catalog()
    caps["examples"] = {"search": list(EXAMPLE_SEARCHES), "detective": list(EXAMPLE_DETECTIVE)}
    return caps


@router.post("/detective", response_model=SearchResponse)
def detective(req: SearchRequest, agent: Agent | None = Depends(get_agent), connection: duckdb.DuckDBPyConnection = Depends(get_connection)) -> SearchResponse:
    """Same engine as `/search`, for the Detective flow: the request must resolve
    to a Detective pattern -- a plain search is reported as an error here rather
    than silently answered as something else."""
    response = _run(req, agent, connection)
    if not response.errors and response.query.pattern is None:
        response.errors.append(SearchError(
            code=SearchWarningCode.INVALID_QUERY,
            message="This isn't a Detective pattern search -- name a pattern (see /api/detective/patterns) or use /api/search.",
        ))
        response.items, response.evidence, response.visualizations = [], {}, {}
        response.result_count = response.total_count = 0
    return response


@router.get("/detective/patterns")
def detective_patterns() -> dict:
    return {"patterns": _pattern_catalog(), "examples": list(EXAMPLE_DETECTIVE)}
