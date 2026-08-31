"""The investigation entry point: `investigate(match_id, investigation_type, ...)`.

Deliberately thin -- builds the match's `MatchIntelligence` once (Phase 8, reused for
every template rather than reconstructed per-call, this phase's performance
requirement), resolves an optional team-focus reference through Phase 5's REAL
resolver (never a second one -- CLAUDE.md rule 13/the established "do NOT build a
second player/team/venue resolver" precedent from Phase 6), and dispatches to the
matching deterministic template (`templates.TEMPLATES`). This is what both the
NLU-routed deterministic path (`ai.agent`) and the AI-facing `investigate` tool
(`ai.investigation_tools`) call -- one investigation engine, not two.
"""

from __future__ import annotations

import duckdb

from ipl_intelligence.investigation.models import InvestigationResult, InvestigationType
from ipl_intelligence.investigation.templates import TEMPLATES
from ipl_intelligence.match_intelligence.match import build_match_intelligence
from ipl_intelligence.query_engine.resolution import ResolutionStatus, resolve_team


class InvestigationError(Exception):
    """Raised instead of guessing when a team-focus reference is ambiguous, unknown,
    or refers to a team that didn't play in this match -- callers (the agent) relay
    `message`/`candidates` exactly like a Phase 5 `QueryError`, never silently pick
    one (this phase's "ambiguous cases are not guessed" requirement)."""

    def __init__(self, message: str, candidates: list[str] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.candidates = candidates or []


def investigate(
    match_id: str,
    investigation_type: InvestigationType,
    connection: duckdb.DuckDBPyConnection,
    *,
    team_focus_text: str | None = None,
    innings_focus: int | None = None,
    question: str = "",
) -> InvestigationResult:
    """Raises `match_intelligence.match.MatchNotFoundError` for an unknown match_id
    (propagated unchanged, same contract as every other Phase 8 entry point) and
    `InvestigationError` for an unresolvable/inapplicable team focus."""
    mi = build_match_intelligence(match_id, connection=connection)

    team_focus: str | None = None
    if team_focus_text:
        resolution = resolve_team(team_focus_text, connection)
        if resolution.status == ResolutionStatus.AMBIGUOUS:
            # Narrow using the match's own (deterministic) participant list --
            # e.g. "RCB" is genuinely ambiguous globally (Bangalore-era vs.
            # Bengaluru-era team_id), but if only ONE of the candidates actually
            # played in THIS match, that's honest disambiguation from real match
            # data, not a guess. Still raises ambiguous if more than one candidate
            # (or zero) actually played here.
            in_match = [c.display_name for c in resolution.candidates if c.display_name in mi.teams]
            if len(in_match) == 1:
                team_focus = in_match[0]
            else:
                raise InvestigationError(
                    f"{team_focus_text!r} is ambiguous -- it could mean: "
                    f"{', '.join(c.display_name for c in resolution.candidates)}.",
                    candidates=[c.display_name for c in resolution.candidates],
                )
        elif resolution.status == ResolutionStatus.NOT_FOUND:
            raise InvestigationError(f"{team_focus_text!r} does not resolve to a known team.")
        else:
            team_focus = resolution.resolved.display_name

        if team_focus not in mi.teams:
            raise InvestigationError(f"{team_focus} did not play in match {match_id} (teams: {', '.join(mi.teams)}).")

    template = TEMPLATES[investigation_type]
    return template(mi, question, team_focus=team_focus, innings_focus=innings_focus)
