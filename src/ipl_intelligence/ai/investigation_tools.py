"""The Phase 9 `investigate` tool -- ONE high-level tool the AI can call to run a
full deterministic investigation and get back compact, grounded evidence to explain
(this phase's explicit "prefer a small number of high-level Phase 8 investigation
tools rather than hundreds of low-level calls" requirement). Like
`ai/match_tools.py`, this looks up a match_id directly (an optional team-focus phrase
is resolved through Phase 5's real `resolve_team`, never a second resolver), so it
executes against `investigation.planner.investigate` rather than `query_engine.
pipeline.execute_query` -- see `ToolResult.investigation_result`.
"""

from __future__ import annotations

import time

import duckdb
from pydantic import BaseModel, ValidationError

from ipl_intelligence.ai.execution import ToolResult
from ipl_intelligence.ai.provider import ToolSchema
from ipl_intelligence.analytics.matches import MatchNotFoundError
from ipl_intelligence.investigation.models import InvestigationType
from ipl_intelligence.investigation.planner import InvestigationError, investigate


class InvestigateArgs(BaseModel):
    """Runs a full deterministic Phase 9 investigation for one match and returns
    grounded evidence, findings, and a conclusion -- use this instead of trying to
    reason from `inspect_match`'s raw evidence yourself whenever the question fits one
    of the investigation types (loss analysis, chase analysis, collapse analysis,
    partnership analysis, turning-point analysis, innings comparison, or a general
    match explanation)."""

    match_id: str
    investigation_type: InvestigationType
    team_focus: str | None = None
    """Optional team name/abbreviation this investigation should focus on (e.g. for
    loss_analysis, which team lost) -- resolved against the real dataset; leave unset
    to let the investigation infer it (e.g. loss_analysis infers the losing team from
    the match result automatically)."""


INVESTIGATE_TOOL_NAME = "investigate"


def investigate_tool_schema() -> ToolSchema:
    return ToolSchema(
        name=INVESTIGATE_TOOL_NAME,
        description=InvestigateArgs.__doc__.strip(),
        parameters=InvestigateArgs.model_json_schema(),
    )


def execute_investigate_tool(raw_arguments: dict, connection: duckdb.DuckDBPyConnection) -> ToolResult:
    start = time.monotonic()
    try:
        args = InvestigateArgs.model_validate(raw_arguments)
    except ValidationError as exc:
        return ToolResult(tool=INVESTIGATE_TOOL_NAME, arguments=raw_arguments, ok=False, argument_error=str(exc), duration_seconds=time.monotonic() - start)

    try:
        result = investigate(
            args.match_id, args.investigation_type, connection,
            team_focus_text=args.team_focus, question="",
        )
    except MatchNotFoundError as exc:
        return ToolResult(tool=INVESTIGATE_TOOL_NAME, arguments=raw_arguments, ok=False, argument_error=str(exc), duration_seconds=time.monotonic() - start)
    except InvestigationError as exc:
        return ToolResult(tool=INVESTIGATE_TOOL_NAME, arguments=raw_arguments, ok=False, argument_error=exc.message, duration_seconds=time.monotonic() - start)

    return ToolResult(tool=INVESTIGATE_TOOL_NAME, arguments=raw_arguments, ok=True, investigation_result=result, duration_seconds=time.monotonic() - start)
