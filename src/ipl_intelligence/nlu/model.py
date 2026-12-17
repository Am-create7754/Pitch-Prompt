"""Result types for the NLU layer -- kept separate from `query_engine.model` because
these describe *how a question was interpreted*, not a query to execute. A
`ParsedQuery` is always inspectable (`docs/QUERY_ENGINE_SPEC.md` "Phase 6:
explainability") independent of whether parsing succeeded.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel

from ipl_intelligence.investigation.models import InvestigationType
from ipl_intelligence.query_engine.model import QueryIntent, QueryResult, StructuredQuery
from ipl_intelligence.story.models import AnswerDepth, StoryType


class ParseStatus(str, Enum):
    """First-class outcomes of parsing -- kept distinct so a caller (or test) never
    has to guess which failure mode occurred from a message string alone. Distinct
    from `query_engine`'s `QueryStatus`/`QueryErrorCode`, which describe failures
    *after* a `StructuredQuery` was successfully built (entity ambiguity, invalid
    season, etc. -- see `ask.AskResult`)."""

    PARSED = "parsed"
    """A `StructuredQuery` was built with reasonable confidence. Whether it actually
    resolves/validates/executes is Phase 5's job -- PARSED only means "the wording
    matched a known question shape.\""""
    AMBIGUOUS_INTENT = "ambiguous_intent"
    """The wording is recognized but plausibly names more than one operation, and no
    deterministic rule (including consulting entity resolution) can pick one --
    e.g. neither team nor player resolution succeeds for a "X vs Y" clause."""
    UNSUPPORTED = "unsupported"
    """The wording names a real cricket concept this engine has no deterministic
    definition for (e.g. "clutch", "turning point", "why did X lose") -- distinct
    from a malformed question: this one was understood, just not implemented."""
    MALFORMED = "malformed"
    """No recognizable question shape at all (empty input, or text matching none of
    the known patterns and no unsupported-concept keyword either)."""


class MatchIntelligenceRequest(BaseModel):
    """A recognized Phase 8 match-intelligence question -- deliberately NOT a
    `StructuredQuery`: a match-id lookup has no player/team/venue entity to resolve
    through `query_engine`, so it's carried separately and routed straight to
    `ai.match_tools.execute_match_tool` (still fully deterministic, no AI call). See
    `rules.py`'s "match_intelligence" family and docs/QUERY_ENGINE_SPEC.md "Phase 8"."""

    match_id: str
    capability: str
    """"inspect" | "turning_points" | "partnerships" | "chase_analysis" -- which
    `ai.match_tools` tool this routes to."""


class InvestigationRequest(BaseModel):
    """A recognized Phase 9 investigation question -- "why did X lose?", "where did
    the chase go wrong?", "what changed the game?", etc. Like
    `MatchIntelligenceRequest`, this is deliberately NOT a `StructuredQuery` (no
    query_engine entity to resolve) and `match_id` may be `None` (a follow-up
    question relying on the session's last-investigated match -- see
    `ai.agent._try_investigation_followup`). `team_focus` is raw text, resolved later
    through Phase 5's real `resolve_team` inside `investigation.planner.investigate`
    -- never a second resolver."""

    match_id: str | None
    investigation_type: InvestigationType
    team_focus: str | None = None


class StoryRequest(BaseModel):
    """A recognized Phase 10 analytical-story question -- "compare X and Y deeply",
    "tell me X's career story", "story of match X", etc. Like `InvestigationRequest`,
    this is deliberately NOT a `StructuredQuery` (entity text is resolved later,
    inside `story.planner.answer_story_request`, through Phase 5's real
    `resolve_player` -- never a second resolver)."""

    story_type: StoryType
    depth: AnswerDepth = AnswerDepth.ANALYSIS
    players: list[str] | None = None
    role: str = "batting"
    batter: str | None = None
    bowler: str | None = None
    match_id: str | None = None
    metric: str | None = None


class DnaRequest(BaseModel):
    """A recognized Phase 15 Player DNA question -- "players similar to X", "X's
    batting DNA", "how similar are X and Y". Like `StoryRequest`, NOT a
    `StructuredQuery`: names are raw text, resolved later through Phase 5's real
    `resolve_player` (never a second resolver)."""

    players: list[str]
    role: str | None = None
    """"batting" / "bowling" when the question names one; else the player's
    primary role decides."""
    mode: str = "dna"
    """Phase 16: "dna" | "weaknesses" (archetype + strengths/weaknesses) | "stronger"
    (similar players stronger in the player's weakest / a named area) | "archetypes"
    (the discovered archetypes of a role; `players` empty)."""
    area: str | None = None
    """"stronger" mode: the area text as written ("the death overs"); None = the
    player's weakest area."""


class ParsedQuery(BaseModel):
    """Everything about how one question was interpreted -- the debug/explainability
    contract this phase requires. Always present regardless of `status`."""

    status: ParseStatus
    raw_text: str
    normalized_text: str
    query: StructuredQuery | None = None
    """Set only when `status == PARSED` AND this is a Phase 5/6 query. Mutually
    exclusive with `match_intelligence_request` (a Phase 8 request is also
    `status == PARSED`, but carries no `StructuredQuery` since there's no
    query_engine entity to resolve)."""
    match_intelligence_request: MatchIntelligenceRequest | None = None
    """Set only when `status == PARSED` and the question was recognized as a Phase 8
    match-intelligence request (see `rules.py`'s "match_intelligence" family)."""
    investigation_request: InvestigationRequest | None = None
    """Set only when `status == PARSED` and the question was recognized as a Phase 9
    investigation request (see `rules.py`'s "investigation" family) -- mutually
    exclusive with `query`/`match_intelligence_request`."""
    story_request: StoryRequest | None = None
    """Set only when `status == PARSED` and the question was recognized as a Phase 10
    analytical-story request (see `rules.py`'s "story" family) -- mutually exclusive
    with every other request field."""
    dna_request: DnaRequest | None = None
    """Set only when `status == PARSED` and the question was recognized as a Phase
    15 Player DNA request (see `rules.py`'s "dna" family)."""
    intent_candidates: list[QueryIntent] | None = None
    """Set only when `status == AMBIGUOUS_INTENT` -- every operation the wording could
    plausibly mean."""
    unsupported_concept: str | None = None
    """Set only when `status == UNSUPPORTED` -- the specific controlled-vocabulary
    concept name that was recognized but isn't implemented (e.g. "clutch")."""
    reason: str | None = None
    """Human-readable explanation, set for every non-PARSED status."""
    matched_rule: str | None = None
    """Which named rule in `rules.py` matched (debug only) -- set only when PARSED."""
    extracted: dict[str, str] = {}
    """Raw text spans/values pulled out during parsing before entity resolution ran
    (e.g. {"batter": "Kohli", "bowler": "Rabada", "phase": "death"}) -- debug only,
    lets a caller see what the parser *thought* it read regardless of whether Phase 5
    later resolved those spans successfully."""


class AskResult(BaseModel):
    """The full `ask()` response: how the question was parsed, plus the Phase 5
    execution result when parsing succeeded. Kept as two separate sub-objects
    (rather than flattening) so entity ambiguity (`result.error.code ==
    AMBIGUOUS_PLAYER`, from Phase 5) is never confused with intent ambiguity
    (`parse.status == AMBIGUOUS_INTENT`, from Phase 6) -- see
    docs/QUERY_ENGINE_SPEC.md "Phase 6: ambiguity stays distinguishable\""""

    model_config = {"arbitrary_types_allowed": True}

    parse: ParsedQuery
    result: QueryResult | None = None
    """Set only when `parse.status == ParseStatus.PARSED` -- the Phase 5
    `execute_query` outcome for `parse.query` (itself possibly `QueryStatus.ERROR`,
    e.g. an ambiguous/not-found entity or invalid season -- that is Phase 5's
    business, not re-interpreted here)."""
