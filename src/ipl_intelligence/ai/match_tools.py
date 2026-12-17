"""Phase 8 match-intelligence tools -- `inspect_match`, `get_match_turning_points`,
`get_match_partnerships`, `get_chase_analysis`. These look up a `match_id` directly
(no player/team entity to resolve), so they execute against
`match_intelligence.build_match_intelligence` rather than `query_engine.pipeline.
execute_query` -- see `ai/execution.py`'s `ToolResult.match_intelligence_result`.

Still fully validated (typed Pydantic argument models) and still expose no SQL,
filesystem, or arbitrary-Python capability -- the only thing a tool call here can do
is build a `MatchIntelligence` object and read from it (this phase's requirement 30's
"do not expose visualization rendering as unrestricted filesystem execution" --
these tools never write a file).
"""

from __future__ import annotations

import time

import duckdb
from pydantic import BaseModel, ValidationError

from ipl_intelligence.ai.execution import ToolResult
from ipl_intelligence.ai.provider import ToolSchema
from ipl_intelligence.analytics.matches import MatchNotFoundError
from ipl_intelligence.match_intelligence.match import build_match_intelligence


class InspectMatchArgs(BaseModel):
    """Full match intelligence: metadata, innings summaries, partnerships, collapses,
    swings, chase pressure, and turning-point candidates for one match."""

    match_id: str


class MatchTurningPointsArgs(BaseModel):
    """Deterministic turning-point candidates for one match, with evidence."""

    match_id: str


class MatchPartnershipsArgs(BaseModel):
    """Reconstructed batting partnerships for one match, optionally one innings."""

    match_id: str
    innings_number: int | None = None


class ChaseAnalysisArgs(BaseModel):
    """Over-by-over chase-pressure evidence (run rate, required rate, wickets
    remaining) for a match's run chase, if it had one."""

    match_id: str


_MATCH_TOOL_SCHEMAS: dict[str, tuple[str, type[BaseModel]]] = {
    "inspect_match": ("Full match intelligence for one match -- metadata, innings, partnerships, collapses, swings, chase pressure, turning points.", InspectMatchArgs),
    "get_match_turning_points": ("Deterministic turning-point candidates (with evidence) for one match.", MatchTurningPointsArgs),
    "get_match_partnerships": ("Reconstructed batting partnerships for one match.", MatchPartnershipsArgs),
    "get_chase_analysis": ("Over-by-over chase-pressure evidence for one match's run chase.", ChaseAnalysisArgs),
}

MATCH_TOOL_NAMES = frozenset(_MATCH_TOOL_SCHEMAS)


def match_tool_schemas() -> list[ToolSchema]:
    return [ToolSchema(name=name, description=desc, parameters=model.model_json_schema()) for name, (desc, model) in _MATCH_TOOL_SCHEMAS.items()]


def execute_match_tool(name: str, raw_arguments: dict, connection: duckdb.DuckDBPyConnection) -> ToolResult:
    start = time.monotonic()
    entry = _MATCH_TOOL_SCHEMAS.get(name)
    if entry is None:
        return ToolResult(tool=name, arguments=raw_arguments, ok=False, argument_error=f"Unknown tool {name!r}", duration_seconds=time.monotonic() - start)
    _, args_model = entry

    try:
        args = args_model.model_validate(raw_arguments)
    except ValidationError as exc:
        return ToolResult(tool=name, arguments=raw_arguments, ok=False, argument_error=str(exc), duration_seconds=time.monotonic() - start)

    try:
        mi = build_match_intelligence(args.match_id, connection=connection)
    except MatchNotFoundError as exc:
        return ToolResult(tool=name, arguments=raw_arguments, ok=False, argument_error=str(exc), duration_seconds=time.monotonic() - start)

    if name == "inspect_match":
        data = mi
    elif name == "get_match_turning_points":
        data = mi.turning_points
    elif name == "get_match_partnerships":
        innings_number = getattr(args, "innings_number", None)
        data = [p for p in mi.partnerships if innings_number is None or p.innings_number == innings_number]
    else:  # get_chase_analysis
        data = mi.chase_pressure

    return ToolResult(tool=name, arguments=raw_arguments, ok=True, match_intelligence_result=data, duration_seconds=time.monotonic() - start)
