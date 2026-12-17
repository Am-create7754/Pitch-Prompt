"""Lightweight, session-local conversation context -- enough for a useful follow-up
("Kohli vs Rabada" then "what about at the death?"), deliberately not a persistence
layer: no database, no vector memory, no cross-session history. A `ConversationSession`
lives exactly as long as one CLI process (or one test).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ipl_intelligence.query_engine.model import QueryResult, StructuredQuery


@dataclass
class Turn:
    question: str
    answer: str


@dataclass
class ConversationSession:
    last_query: StructuredQuery | None = None
    """The raw-text query that was last successfully resolved and executed -- reused
    by `agent._try_followup` to patch in a new filter without re-stating every
    entity."""
    last_result: QueryResult | None = None
    last_match_id: str | None = None
    """The match_id of the last successfully investigated/inspected match -- reused
    by `agent._try_investigation_followup` so a follow-up ("Where did RCB lose
    control?") doesn't need to repeat "in match X" (this phase's requirement 29).
    Set by any successful Phase 8/9 match-id-keyed request, not just investigations."""
    last_team_focus: str | None = None
    """The team focus of the last investigation, if any -- reused the same way as
    `last_match_id` so "Show me that part graphically" style follow-ups (Phase 10+)
    can stay scoped to the same team without re-stating it."""
    last_cricket_query: object = None
    """The last successfully-executed Phase 13 `search.model.CricketQuery` -- reused
    by `agent._try_search_followup` so "Only after 2020." can refine a Universal
    Search/Detective search without repeating it (brief section 30). Typed `object`
    (not `search.model.CricketQuery`) to avoid this low-level module importing
    Phase 13's package -- `ai.agent` imports the real type where it's used."""
    history: list[Turn] = field(default_factory=list)
    """Capped short transcript (see `agent.MAX_HISTORY_TURNS`) -- passed to the AI
    route as a compact structured note, never as raw growing chat history."""

    def record(self, question: str, answer: str, query: StructuredQuery | None, result: QueryResult | None) -> None:
        self.history.append(Turn(question=question, answer=answer))
        # Any recorded answer ends the "refine the last search" context; a Universal
        # Search handler re-sets `last_cricket_query` right after calling this, so a
        # later terse follow-up ("in 2019") after an unrelated question can never be
        # mistaken for a refinement of a stale search.
        self.last_cricket_query = None
        if query is not None:
            self.last_query = query
        if result is not None:
            self.last_result = result

    def record_match_context(self, match_id: str | None, team_focus: str | None = None) -> None:
        """Called separately from `record` (which only tracks Phase 5/6
        `StructuredQuery` context) by any Phase 8/9 handler that resolved a
        match_id/team_focus -- so a later plain `record(...)` call for an unrelated
        Phase 5/6 question never has to know about match-intelligence state."""
        if match_id is not None:
            self.last_match_id = match_id
        if team_focus is not None:
            self.last_team_focus = team_focus
