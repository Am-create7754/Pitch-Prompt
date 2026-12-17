"""Runs a research plan's steps under a hard budget. Steps may reference an earlier
step's output (`{"$match_ids": "S1"}`); a step whose dependency failed or was skipped
is skipped too; the budget (tool calls, wall time, match rebuilds) is checked before
every call, and anything past it is marked `skipped_budget`, never silently run."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import duckdb

from ipl_intelligence.research.model import PlanStep, ResearchBudget
from ipl_intelligence.research.tools import TOOLS, ToolError, ToolOutput, run_tool


@dataclass
class ExecutionState:
    budget: ResearchBudget
    started: float = field(default_factory=time.perf_counter)
    outputs: dict[str, ToolOutput] = field(default_factory=dict)
    tool_calls: int = 0
    failed: int = 0
    expensive: int = 0
    matches_rebuilt: int = 0
    exhausted: bool = False

    def elapsed(self) -> float:
        return time.perf_counter() - self.started


def _resolve(value, state: ExecutionState):
    """References to earlier outputs. Only these forms exist -- a step can't smuggle
    anything else into a tool call."""
    if isinstance(value, dict) and set(value) == {"$match_ids"}:
        rows = state.outputs[value["$match_ids"]].data
        return list(dict.fromkeys(r["match_id"] for r in rows))
    return value


def run_steps(steps: list[PlanStep], state: ExecutionState, connection: duckdb.DuckDBPyConnection) -> None:
    for step in steps:
        if step.status != "planned":
            continue
        blocked = [d for d in step.depends_on if d not in state.outputs]
        if blocked:
            step.status = "skipped_dependency"
            step.error = f"needs {', '.join(blocked)}"
            continue
        if state.tool_calls >= state.budget.max_tool_calls or state.elapsed() > state.budget.max_seconds:
            step.status = "skipped_budget"
            state.exhausted = True
            continue
        arguments = {k: _resolve(v, state) for k, v in step.arguments.items()}
        if TOOLS.get(step.tool) is not None and TOOLS[step.tool].expensive and "match_ids" in arguments:
            from ipl_intelligence.search.patterns import uncached_match_count

            pending = uncached_match_count(arguments["match_ids"], connection)
            if state.matches_rebuilt + pending > state.budget.max_uncached_matches:
                step.status = "skipped_budget"
                step.error = f"would rebuild {pending} matches (budget {state.budget.max_uncached_matches - state.matches_rebuilt})"
                state.exhausted = True
                continue
        state.tool_calls += 1
        try:
            out, ms = run_tool(step.tool, arguments, connection)
        except ToolError as exc:
            step.status = "failed"
            step.error = str(exc)
            state.failed += 1
            continue
        step.status = "done"
        step.duration_ms = round(ms, 1)
        step.output_summary = out.summary
        if out.matches_rebuilt:
            state.expensive += 1
            state.matches_rebuilt += out.matches_rebuilt
        state.outputs[step.id] = out
