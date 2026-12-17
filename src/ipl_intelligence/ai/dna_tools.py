"""The Phase 15 `player_dna` tool -- the AI's only path to Player DNA. The model gets
the deterministic DNA / similarity results (values rounded to 2 decimals, trait and
explanation sentences already written) and may only describe them; it never computes
a dimension, a percentile or a similarity itself. Mirrors `ai/story_tools.py`."""

from __future__ import annotations

import time

import duckdb
from pydantic import BaseModel, Field, ValidationError

from ipl_intelligence.ai.execution import ToolResult
from ipl_intelligence.ai.provider import ToolSchema
from ipl_intelligence.dna.intel import answer as intel_answer
from ipl_intelligence.dna.service import DnaError
from ipl_intelligence.query_engine.resolution import ResolutionStatus, resolve_player


class DnaArgs(BaseModel):
    """Returns a player's Player DNA -- normalized, data-derived playing-style
    dimensions (scoring tempo, boundary profile, consistency, phase profile, usage;
    or for bowlers control, wicket-taking, phase economy, usage), each with its value,
    unit and percentile among qualified players -- plus the most similar qualified
    players of the same role with WHY they are similar. With `compare_with`, returns
    the two players' DNA side by side and their explained similarity. Other modes:
    the player's data-discovered archetype, strengths and statistically meaningful
    weaknesses (each with its numbers, sample and test); similar players stronger in
    the player's weakest area; the catalog of archetypes. Use this for "who plays like
    X", "players similar to X", "X's playing style / DNA / archetype / weaknesses".
    Never compute or estimate a similarity, percentile or weakness yourself, never add
    a cause the data doesn't show; describe what this tool returns."""

    player: str | None = Field(default=None, description="Player name as written by the user (not needed for mode='archetypes').")
    compare_with: str | None = Field(default=None, description="A second player, to compare the two players' DNA (mode='dna').")
    role: str | None = Field(default=None, description="'batting' or 'bowling'; default: the player's primary role.")
    mode: str = Field(default="dna", description="'dna' (profile + similar players), 'weaknesses' (archetype, strengths and "
                      "statistically meaningful weaknesses), 'stronger' (similar players stronger in the player's weakest area, or in "
                      "`area`), or 'archetypes' (the data-discovered archetypes of a role).")
    area: str | None = Field(default=None, description="mode='stronger' only: the area to be stronger in, e.g. 'the death overs'.")


DNA_TOOL_NAME = "player_dna"


def dna_tool_schema() -> ToolSchema:
    return ToolSchema(name=DNA_TOOL_NAME, description=DnaArgs.__doc__.strip(), parameters=DnaArgs.model_json_schema())


def _resolve(name: str, connection) -> str:
    res = resolve_player(name, connection)
    if res.status == ResolutionStatus.RESOLVED:
        return res.resolved.id
    if res.status == ResolutionStatus.AMBIGUOUS:
        raise DnaError(f"'{name}' matches more than one player: {', '.join(c.display_name for c in (res.candidates or [])[:6])}")
    raise DnaError(f"No player found matching '{name}'")


def execute_dna_tool(raw_arguments: dict, connection: duckdb.DuckDBPyConnection) -> ToolResult:
    start = time.monotonic()
    try:
        args = DnaArgs.model_validate(raw_arguments)
        if args.role not in (None, "batting", "bowling"):
            raise DnaError("role must be 'batting' or 'bowling'")
        ids = [] if args.mode == "archetypes" else [_resolve(args.player or "", connection)]
        if args.compare_with and args.mode == "dna":
            ids.append(_resolve(args.compare_with, connection))
        _, extra = intel_answer(args.mode, ids, args.role, args.area, connection)
        result = next(iter(extra.values()))
    except ValidationError as exc:
        return ToolResult(tool=DNA_TOOL_NAME, arguments=raw_arguments, ok=False, argument_error=str(exc), duration_seconds=time.monotonic() - start)
    except DnaError as exc:
        return ToolResult(tool=DNA_TOOL_NAME, arguments=raw_arguments, ok=False, argument_error=str(exc), duration_seconds=time.monotonic() - start)
    return ToolResult(tool=DNA_TOOL_NAME, arguments=raw_arguments, ok=True, dna_result=result, duration_seconds=time.monotonic() - start)
