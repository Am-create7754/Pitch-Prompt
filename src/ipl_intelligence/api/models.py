"""Stable HTTP request/response contracts (this phase's requirement 5: "API contract
first... avoid sending arbitrary Python dictionaries"). Wherever an existing Phase
3-10 Pydantic model already IS the right shape (`BattingStats`, `BowlingStats`,
`Matchup`, `MatchIntelligence`, `InvestigationResult`, `StoryResult`,
`VisualizationSpec`), it's reused directly as a response field -- never re-modeled --
so there is exactly one contract to keep synchronized, not two. Models defined here
are the THIN adapter layer: request validation, and the few response envelopes that
combine more than one existing model (e.g. a story plus its resolved chart specs).
"""

from __future__ import annotations

from enum import Enum
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

_EntityText = Annotated[str, StringConstraints(min_length=1, max_length=200)]
"""Free-text entity reference (player/team/venue name as typed by a user) -- bounded
so a request body can't carry an arbitrarily large string into entity resolution
(Phase 12 security review: "bounded input sizes"). 200 chars is generously above any
real player/team/venue name; `/api/*/search`'s `q` query param already had this same
discipline (`Query(min_length=1, max_length=60)`) -- this brings POST bodies in line."""
_SeasonText = Annotated[str, StringConstraints(max_length=20)]

from ipl_intelligence.analytics.models import BattingStats, BowlingStats, Matchup
from ipl_intelligence.investigation.models import InvestigationResult, InvestigationType
from ipl_intelligence.match_intelligence.models import MatchIntelligence
from ipl_intelligence.story.models import AnswerDepth, StoryResult
from ipl_intelligence.visualization.spec import VisualizationSpec


class EntityHit(BaseModel):
    """One autocomplete/search result -- `id` is the canonical id the frontend must
    send back on the next request; `display_name` is for showing to the user."""

    id: str
    display_name: str


class ApiError(BaseModel):
    """The structured error body every 4xx/5xx response from this API returns (this
    phase's requirement 35: "do not display raw Python stack traces in the browser;
    preserve useful backend error semantics")."""

    code: Literal[
        "not_found", "ambiguous", "unsupported", "validation_error", "data_not_ready", "internal_error",
    ]
    message: str
    candidates: list[EntityHit] = Field(default_factory=list)
    """Populated for `code == "ambiguous"` -- every plausible match, so the frontend
    can ask the user to pick one instead of guessing."""


class MetaResponse(BaseModel):
    """Product metadata (this phase's requirement 52) -- dataset coverage and scale,
    shown unobtrusively to build trust without ever implying live/current coverage."""

    season_min: str | None
    season_max: str | None
    match_count: int
    delivery_count: int
    player_count: int
    data_source: str = "Cricsheet (historical ball-by-ball IPL data)"
    ai_provider: str | None
    """"openai" | "anthropic" | `None` if no key is configured."""
    ai_configured: bool


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    session_id: str | None = None
    ai_enabled: bool = True
    debug: bool = False

    @field_validator("question")
    @classmethod
    def _strip(cls, v: str) -> str:
        stripped = v.strip()
        if not stripped:
            raise ValueError("question must not be blank")
        return stripped


class AskMetadata(BaseModel):
    route: str
    iterations: int
    duration_ms: float
    tool_count: int
    ai_enabled: bool
    ai_used: bool
    """True only for `route == "ai"` -- distinguishes "AI was allowed" from "AI was
    actually needed/called" (this phase's requirement 39)."""
    model_calls: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    """Phase 12: OpenAI/Anthropic token usage for this turn, when the provider's SDK
    response reported it -- `None`, not `0`, when unavailable (e.g. deterministic
    routes, or `FakeProvider`). Debug-only in spirit (never chain-of-thought/prompt
    text), always cheap to include."""


class AskResponse(BaseModel):
    session_id: str
    question: str
    route: str
    answer: str
    warnings: list[str] = Field(default_factory=list)
    investigation: InvestigationResult | None = None
    story: StoryResult | None = None
    simple_result: dict | None = None
    """Set for a plain Phase 5/6 deterministic answer (a single stat lookup,
    matchup, or comparison) that isn't an investigation or a story -- a JSON-safe
    `.model_dump()` of whatever `analytics` result answered it, never a raw
    unstructured dict built ad hoc."""
    visualizations: dict[str, VisualizationSpec] = Field(default_factory=dict)
    metadata: AskMetadata


class CompareRequest(BaseModel):
    players: list[_EntityText] = Field(min_length=2, max_length=2, description="Two player names, as typed by the user.")
    role: Literal["batting", "bowling"] = "batting"
    season: _SeasonText | None = None
    phase: Literal["powerplay", "middle", "death"] | None = None
    venue: _EntityText | None = None
    opponent_team: _EntityText | None = None
    depth: AnswerDepth = AnswerDepth.ANALYSIS
    weights: dict[str, float] | None = Field(default=None, description="Optional dimension->weight profile, must sum to ~1.0.")


class MatchupRequest(BaseModel):
    batter: _EntityText
    bowler: _EntityText
    season: _SeasonText | None = None
    phase: Literal["powerplay", "middle", "death"] | None = None
    depth: AnswerDepth = AnswerDepth.ANALYSIS


class StoryResponse(BaseModel):
    """The envelope every story-producing endpoint (`/api/compare`, matchup,
    leaderboard, player/match story) returns -- the `StoryResult` contract plus the
    resolved chart specs its sections reference, keyed by `visualization_ref`."""

    story: StoryResult
    visualizations: dict[str, VisualizationSpec] = Field(default_factory=dict)


class InvestigationRequestBody(BaseModel):
    investigation_type: InvestigationType
    team_focus: _EntityText | None = None


class InvestigationResponse(BaseModel):
    investigation: InvestigationResult
    visualizations: dict[str, VisualizationSpec] = Field(default_factory=dict)


class MatchDetailResponse(BaseModel):
    match: MatchIntelligence
    visualizations: dict[str, VisualizationSpec] = Field(default_factory=dict)


class PlayerRole(str, Enum):
    BATTER = "batter"
    BOWLER = "bowler"
    ALL_ROUNDER = "all_rounder"


class PlayerProfileResponse(BaseModel):
    player_id: str
    display_name: str
    role: PlayerRole
    career_batting: BattingStats | None = None
    career_bowling: BowlingStats | None = None
    phase_batting: dict[str, BattingStats] = Field(default_factory=dict)
    """"powerplay"/"middle"/"death" -> BattingStats, only for phases with recorded balls faced."""
    phase_bowling: dict[str, BowlingStats] = Field(default_factory=dict)
    visualizations: dict[str, VisualizationSpec] = Field(default_factory=dict)


class LeaderboardRequest(BaseModel):
    metric: str
    role: Literal["batting", "bowling"] = "batting"
    season: str | None = None
    phase: Literal["powerplay", "middle", "death"] | None = None
    limit: int = Field(default=10, ge=1, le=50)


class MatchupLookupResponse(BaseModel):
    matchup: Matchup
    visualizations: dict[str, VisualizationSpec] = Field(default_factory=dict)
