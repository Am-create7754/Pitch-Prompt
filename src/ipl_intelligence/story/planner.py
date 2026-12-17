"""The Phase 10 planner -- `answer_story_request` is the single entry point both the
deterministic CLI/`nlu` route and the AI-facing `story` tool call (`ai/story_tools.py`)
use, exactly mirroring `investigation.planner.investigate`'s "one engine, two entry
points" design (docs/DECISIONS.md). Resolves raw player-name text through Phase 5's
real `resolve_player` -- never a second resolver, never a guess on ambiguity.
"""

from __future__ import annotations

import duckdb

from ipl_intelligence.analytics.filters import AnalyticsFilters
from ipl_intelligence.query_engine.resolution import ResolutionStatus, resolve_player
from ipl_intelligence.story.career import build_career_story
from ipl_intelligence.story.comparison import build_comparison_story
from ipl_intelligence.story.leaderboard_story import build_leaderboard_story
from ipl_intelligence.story.match_story import build_match_story
from ipl_intelligence.story.matchup_story import build_matchup_story
from ipl_intelligence.story.models import AnswerDepth, StoryResult, StoryType, WeightProfile


class StoryError(Exception):
    """Raised for a request that can't be honestly answered -- an unresolved/ambiguous
    player reference, or an invalid weight profile. Never silently guessed."""

    def __init__(self, message: str, candidates: list[str] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.candidates = candidates or []


def _resolve_player_or_raise(text: str, connection: duckdb.DuckDBPyConnection) -> str:
    resolution = resolve_player(text, connection)
    if resolution.status == ResolutionStatus.RESOLVED:
        return resolution.resolved.id
    if resolution.status == ResolutionStatus.AMBIGUOUS:
        names = [c.display_name for c in resolution.candidates]
        raise StoryError(f"{text!r} is ambiguous -- it could mean: {', '.join(names)}.", candidates=names)
    raise StoryError(f"{text!r} does not resolve to a known player.")


def answer_story_request(
    story_type: StoryType,
    connection: duckdb.DuckDBPyConnection,
    *,
    question: str = "",
    players: list[str] | None = None,
    player_ids: list[str] | None = None,
    role: str = "batting",
    batter: str | None = None,
    bowler: str | None = None,
    batter_id: str | None = None,
    bowler_id: str | None = None,
    match_id: str | None = None,
    metric: str | None = None,
    filters: AnalyticsFilters | None = None,
    depth: AnswerDepth = AnswerDepth.ANALYSIS,
    weight_profile: WeightProfile | None = None,
) -> StoryResult:
    """Dispatches by `story_type`. Entity arguments are accepted as either raw text
    (`players`/`batter`/`bowler`, resolved here) or already-resolved ids
    (`player_ids`/`batter_id`/`bowler_id`, e.g. from a CLI that already has them) --
    exactly one of each pair should be given per entity."""
    if story_type == StoryType.PLAYER_COMPARISON:
        ids = player_ids or [_resolve_player_or_raise(p, connection) for p in (players or [])]
        if len(ids) < 2:
            raise StoryError("A player comparison requires at least 2 players.")
        return build_comparison_story(ids, role, question, connection, filters=filters, depth=depth, weight_profile=weight_profile)

    if story_type == StoryType.PLAYER_CAREER:
        pid = player_ids[0] if player_ids else _resolve_player_or_raise((players or [None])[0], connection)
        return build_career_story(pid, role, question, connection, depth=depth)

    if story_type == StoryType.MATCHUP_STORY:
        b_id = batter_id or _resolve_player_or_raise(batter, connection)
        bo_id = bowler_id or _resolve_player_or_raise(bowler, connection)
        return build_matchup_story(b_id, bo_id, question, connection, filters=filters, depth=depth)

    if story_type == StoryType.MATCH_STORY:
        if not match_id:
            raise StoryError("A match story requires a match_id.")
        return build_match_story(match_id, question, connection, depth=depth)

    if story_type == StoryType.LEADERBOARD_STORY:
        if not metric:
            raise StoryError("A leaderboard story requires a metric.")
        return build_leaderboard_story(metric, role, question, connection, filters=filters, depth=depth)

    raise StoryError(f"Unsupported story type: {story_type}")
