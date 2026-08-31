"""The Phase 10 `story` tool -- ONE high-level tool the AI can call to run a full
deterministic analytical story (comparison, career, matchup, match, or leaderboard)
and get back compact, evidence-cited findings to narrate. Mirrors `ai/
investigation_tools.py` exactly: this is the sole path from the AI provider to
`story.planner.answer_story_request`, so the model never becomes a source of a
cricket statistic or a chart number (this phase's "OpenAI organizes/explains, never
generates statistics or chart data" requirement).
"""

from __future__ import annotations

import time

import duckdb
from pydantic import BaseModel, Field, ValidationError

from ipl_intelligence.ai.execution import ToolResult
from ipl_intelligence.ai.provider import ToolSchema
from ipl_intelligence.story.models import AnswerDepth, StoryType, WeightProfile
from ipl_intelligence.story.planner import StoryError, answer_story_request
from ipl_intelligence.story.weighting import WeightProfileError


class StoryArgs(BaseModel):
    """Runs a full deterministic Phase 10 analytical story and returns grounded
    dimensions, evidence-cited claims, and a conclusion that never forces a single
    winner unless the evidence actually supports one. Use this for player
    comparisons, career stories, batter-vs-bowler matchup stories, match stories, and
    leaderboard stories -- never try to compose this kind of multi-dimensional,
    evidence-cited analysis yourself from lower-level tools."""

    story_type: StoryType
    depth: AnswerDepth = AnswerDepth.ANALYSIS
    players: list[str] | None = Field(default=None, description="Player names, as written by the user -- PLAYER_COMPARISON (2+) or PLAYER_CAREER (1).")
    role: str = Field(default="batting", description="'batting' or 'bowling' -- which side of the game this story concerns.")
    batter: str | None = Field(default=None, description="MATCHUP_STORY only.")
    bowler: str | None = Field(default=None, description="MATCHUP_STORY only.")
    match_id: str | None = Field(default=None, description="MATCH_STORY only.")
    metric: str | None = Field(default=None, description="LEADERBOARD_STORY only, e.g. 'strike_rate' or 'economy'.")
    weights: dict[str, float] | None = Field(
        default=None,
        description="Optional PLAYER_COMPARISON weight profile (dimension name -> weight, must sum to ~1.0) -- only pass this if the user explicitly asked for an overall/weighted verdict.",
    )


STORY_TOOL_NAME = "story"


def story_tool_schema() -> ToolSchema:
    return ToolSchema(name=STORY_TOOL_NAME, description=StoryArgs.__doc__.strip(), parameters=StoryArgs.model_json_schema())


def execute_story_tool(raw_arguments: dict, connection: duckdb.DuckDBPyConnection) -> ToolResult:
    start = time.monotonic()
    try:
        args = StoryArgs.model_validate(raw_arguments)
    except ValidationError as exc:
        return ToolResult(tool=STORY_TOOL_NAME, arguments=raw_arguments, ok=False, argument_error=str(exc), duration_seconds=time.monotonic() - start)

    weight_profile = WeightProfile(name="user-requested", weights=args.weights) if args.weights else None

    try:
        result = answer_story_request(
            args.story_type, connection, question="", players=args.players, role=args.role,
            batter=args.batter, bowler=args.bowler, match_id=args.match_id, metric=args.metric,
            depth=args.depth, weight_profile=weight_profile,
        )
    except StoryError as exc:
        return ToolResult(tool=STORY_TOOL_NAME, arguments=raw_arguments, ok=False, argument_error=exc.message, duration_seconds=time.monotonic() - start)
    except WeightProfileError as exc:
        return ToolResult(tool=STORY_TOOL_NAME, arguments=raw_arguments, ok=False, argument_error=str(exc), duration_seconds=time.monotonic() - start)

    return ToolResult(tool=STORY_TOOL_NAME, arguments=raw_arguments, ok=True, story_result=result, duration_seconds=time.monotonic() - start)
