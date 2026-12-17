"""Executes one tool call end to end: validate arguments -> build a `StructuredQuery`
-> `query_engine.pipeline.execute_query` (Phase 5's real resolution/validation/
routing) -> a structured `ToolResult` the agent can both act on and report as evidence
(this phase's "structured agent response that preserves evidence" requirement).

This is the ONLY place a tool call reaches Phase 5 -- there is no path from here to
raw SQL, `analytics` internals, the filesystem, or an arbitrary Python callable.
"""

from __future__ import annotations

import time

import duckdb
from pydantic import BaseModel, ValidationError

from ipl_intelligence.ai.tools import TOOLS
from ipl_intelligence.query_engine.model import QueryResult, StructuredQuery
from ipl_intelligence.query_engine.pipeline import execute_query


class ToolResult(BaseModel):
    """Evidence for one tool call -- what was asked, what it resolved to, and what
    came back. `model_config` allows `QueryResult`'s own `arbitrary_types_allowed`
    payload types to nest here unchanged."""

    model_config = {"arbitrary_types_allowed": True}

    tool: str
    arguments: dict
    ok: bool
    query_result: QueryResult | None = None
    """Set when the tool reached Phase 5 (valid arguments) -- may itself be
    `QueryStatus.SUCCESS` or `QueryStatus.ERROR` (an entity/validation error is still
    evidence, not a crash)."""
    match_intelligence_result: object | None = None
    """Set instead of `query_result` for Phase 8 match-intelligence tools
    (`ai/match_tools.py`) -- these look up a match_id directly and never resolve a
    player/team entity, so they don't route through `query_engine.pipeline.
    execute_query`. Holds a `match_intelligence` Pydantic model (or list of one)."""
    investigation_result: object | None = None
    """Set instead of `query_result`/`match_intelligence_result` for the Phase 9
    `investigate` tool (`ai/investigation_tools.py`). Holds an `investigation.
    InvestigationResult`."""
    story_result: object | None = None
    """Set instead of every other result field for the Phase 10 `story` tool
    (`ai/story_tools.py`). Holds a `story.models.StoryResult`."""
    dna_result: object | None = None
    """Set for the Phase 15 `player_dna` tool (`ai/dna_tools.py`). Holds a
    `dna.model.DnaReport` or `dna.model.DnaComparison`."""
    argument_error: str | None = None
    """Set only when Pydantic argument validation itself failed, before Phase 5 was
    ever reached (unknown tool, wrong types, missing required field)."""
    duration_seconds: float = 0.0
    """Observability metadata (this phase's requirement 17) -- how long this one call
    took, from argument validation through Phase 5 execution."""


def execute_tool(name: str, raw_arguments: dict, connection: duckdb.DuckDBPyConnection) -> ToolResult:
    start = time.monotonic()
    spec = TOOLS.get(name)
    if spec is None:
        return ToolResult(
            tool=name, arguments=raw_arguments, ok=False, argument_error=f"Unknown tool {name!r}",
            duration_seconds=time.monotonic() - start,
        )

    try:
        args = spec.args_model.model_validate(raw_arguments)
    except ValidationError as exc:
        return ToolResult(
            tool=name, arguments=raw_arguments, ok=False, argument_error=str(exc),
            duration_seconds=time.monotonic() - start,
        )

    query: StructuredQuery = spec.build_query(args)
    result = execute_query(query, connection=connection)
    return ToolResult(
        tool=name, arguments=raw_arguments, ok=result.status.value == "success", query_result=result,
        duration_seconds=time.monotonic() - start,
    )
