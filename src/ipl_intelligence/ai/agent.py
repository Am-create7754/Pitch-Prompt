"""The Phase 7 agent: deterministic-first routing between Phase 6's parser and a
bounded AI tool-orchestration loop, always grounded in Phase 5/3/4's structured
results. See docs/ARCHITECTURE.md "Phase 7" for the full routing diagram.

    Question
      -> Phase 6 parse: PARSED?            -> execute via Phase 5, done (DETERMINISTIC)
                        UNSUPPORTED?        -> relay the named limitation, done (BLOCKED)
                        AMBIGUOUS_INTENT?   -> relay candidates, done (BLOCKED)
                        MALFORMED?          -> try a deterministic follow-up merge
                                               against the session's last query
                                               -> matched?  execute, done (CONTEXT)
                                               -> no match, no provider? explain, done (BLOCKED)
                                               -> no match, provider available -> AI loop (AI)
"""

from __future__ import annotations

import json
import re
import time

import duckdb

from ipl_intelligence.ai import config
from ipl_intelligence.ai.execution import ToolResult, execute_tool
from ipl_intelligence.ai.dna_tools import DNA_TOOL_NAME, dna_tool_schema, execute_dna_tool
from ipl_intelligence.ai.investigation_tools import INVESTIGATE_TOOL_NAME, execute_investigate_tool, investigate_tool_schema
from ipl_intelligence.ai.match_tools import MATCH_TOOL_NAMES, execute_match_tool, match_tool_schemas
from ipl_intelligence.ai.model import AgentResponse, Route
from ipl_intelligence.ai.provider import AIProvider, GuardedProvider, ProviderMessage, UnavailableProvider, describe_provider_error
from ipl_intelligence.ai.prompts import build_system_prompt
from ipl_intelligence.ai.session import ConversationSession
from ipl_intelligence.ai.story_tools import STORY_TOOL_NAME, execute_story_tool, story_tool_schema
from ipl_intelligence.ai.tools import tool_schemas
from ipl_intelligence.analytics.matches import MatchNotFoundError
from ipl_intelligence.investigation.models import InvestigationResult
from ipl_intelligence.investigation.planner import InvestigationError, investigate
from ipl_intelligence.dna.model import DnaComparison, DnaReport, StrongerSearch, WeaknessReport
from ipl_intelligence.dna.intel import answer as intel_answer
from ipl_intelligence.dna.service import DnaError, compact_for_ai
from ipl_intelligence.nlu.model import DnaRequest, InvestigationRequest, ParseStatus, StoryRequest
from ipl_intelligence.nlu.rules import parse as parse_question
from ipl_intelligence.nlu.slots import collapse_whitespace, extract_limit, extract_phase, extract_season
from ipl_intelligence.query_engine.model import QueryErrorCode, QueryResult, QueryStatus, StructuredQuery
from ipl_intelligence.query_engine.pipeline import execute_query
from ipl_intelligence.query_engine.resolution import ResolutionStatus, resolve_player
from ipl_intelligence.story.models import StoryResult, StoryType
from ipl_intelligence.understanding.interpret import apply_replacements, disambiguate_names, query_player_names, understand
from ipl_intelligence.understanding.model import Confidence, Interpretation, InterpretationOption
from ipl_intelligence.story.planner import StoryError, answer_story_request
from ipl_intelligence.story.weighting import WeightProfileError

MAX_HISTORY_TURNS = 6
_NOT_FOUND_CODES = frozenset({QueryErrorCode.PLAYER_NOT_FOUND, QueryErrorCode.TEAM_NOT_FOUND, QueryErrorCode.VENUE_NOT_FOUND})
_FOLLOWUP_FILLERS = frozenset({"what", "about", "and", "how", "then", "also", "now", "in", "at", "the", "?"})
_NUMBER_RE = re.compile(r"\b\d{2,}\b")


class Agent:
    def __init__(
        self,
        connection: duckdb.DuckDBPyConnection,
        provider: AIProvider | None,
        max_iterations: int,
    ) -> None:
        self.connection = connection
        self.provider = provider
        self.max_iterations = max_iterations
        season_min, season_max = _dataset_coverage(connection)
        self.dataset_coverage = (season_min, season_max)
        self.system_prompt = build_system_prompt(season_min, season_max)

    def ask(self, question: str, session: ConversationSession | None = None) -> AgentResponse:
        session = session if session is not None else ConversationSession()
        start = time.monotonic()
        self._last_understanding = None

        # Tried before the full Phase 6 parse: a terse phase/season/limit-only
        # follow-up ("what about at the death?") would otherwise be swallowed by
        # Phase 6's own "remaining text looks like a short name" fallback rule (see
        # nlu.rules._try_player_stats_fallback) and misparsed as a literal player
        # named "what about". `_try_followup` only ever fires when the ENTIRE
        # question reduces to nothing but a recognized slot phrase plus filler words,
        # so a genuinely fresh full question (which always leaves real content behind)
        # is never intercepted here -- see its docstring.
        merged = _try_followup(question, session)
        if merged is not None:
            result = execute_query(merged, connection=self.connection)
            answer = render_result(result)
            tool_result = ToolResult(tool="followup_context", arguments={}, ok=result.status == QueryStatus.SUCCESS, query_result=result)
            response = AgentResponse(
                question=question, route=Route.CONTEXT, answer=answer, tools_executed=[tool_result],
                duration_seconds=time.monotonic() - start,
            )
            session.record(question, answer, merged, result)
            return response

        # Phase 13: a terse refinement of the LAST Universal Search/Detective search
        # ("Only after 2020.") -- tried before the Phase 6 parse for the same reason
        # `_try_followup` is: it would otherwise be misparsed as a fresh, unrelated
        # question. Only fires when a search was actually the last thing asked.
        search_followup = self._try_search_followup(question, session, start)
        if search_followup is not None:
            return search_followup

        # Phase 17: a multi-part research question ("why did CSK struggle in chases
        # after 2020?") goes to the research agent -- tried before the Phase 6 parse,
        # whose "why did ..." rule would otherwise answer "not implemented".
        researched = self._try_research(question, session, start)
        if researched is not None:
            return researched

        parsed = parse_question(question, self.connection)

        # Phase 13 (deterministic-only, never AI here): Phase 6 keeps every question
        # it confidently recognizes with a REAL rule -- existing behavior never moves
        # (e.g. "show successful chases above 180" stays a Phase 4 record search).
        # Universal Search takes a question only when Phase 6 did NOT recognize it,
        # or matched it only through its last-resort "remaining text looks like a
        # short name" rule (nlu.rules._try_player_stats_fallback), which would
        # otherwise turn a novel search into a doomed player-name guess. No leading
        # "find/show" is required here: the search grammar itself needs a target noun
        # and must explain every word, so it can't claim a real player question.
        phase6_confident = parsed.status == ParseStatus.PARSED and parsed.matched_rule not in (None, "player_stats_fallback")
        if not phase6_confident:
            early_search = self._try_universal_search(question, session, start, deterministic_only=True, require_command=False)
            if early_search is not None:
                return early_search
            # Query understanding: a loosely-worded question ("how did bumrah do in
            # the end overs") mapped onto the same validated AST -- executed when one
            # reading is grounded (HIGH/MEDIUM), clarified when several fit (LOW), and
            # explained when none does. See ipl_intelligence.understanding.
            understood = self._try_understanding(question, session, start, parsed)
            if understood is not None:
                return understood

        if parsed.status == ParseStatus.UNSUPPORTED:
            # No second (AI-assisted) Universal Search attempt here, deliberately:
            # Phase 13's deterministic parser already had its chance just above,
            # BEFORE Phase 6 ran -- a second identical deterministic attempt would
            # be redundant, and trying the AI-assisted search parser here would
            # mean a question Phase 6 explicitly flagged as an unsupported CONCEPT
            # (e.g. "who is the most clutch player ever?" -- a subjective-judgment
            # question, not a parsing gap) reaches the AI provider, breaking this
            # project's "a genuinely unsupported concept never reaches AI" guarantee
            # (see test_ai_agent_routing.py::test_unsupported_concept_never_reaches_ai).
            # AI-assisted Universal Search parsing is still fully available via the
            # dedicated `/api/search` endpoint, where invoking it is an explicit,
            # deliberate choice, not a blanket chat-fallback.
            return self._finish_blocked(
                question, session, start,
                f"This isn't something the system currently computes: {parsed.reason}", [parsed.reason or ""],
            )

        if parsed.status == ParseStatus.PARSED and parsed.dna_request is not None:
            return self._run_dna(question, session, start, parsed.dna_request)

        if parsed.status == ParseStatus.PARSED and parsed.story_request is not None:
            return self._run_story(question, session, start, parsed.story_request)

        if parsed.status == ParseStatus.PARSED and parsed.investigation_request is not None:
            return self._run_investigation(question, session, start, parsed.investigation_request)

        if parsed.status == ParseStatus.PARSED and parsed.match_intelligence_request is not None:
            # Phase 8: a recognized match-intelligence question routes straight to
            # `ai.match_tools` -- fully deterministic, no AI call, exactly like a
            # normal Phase 6 PARSED question (see nlu/rules.py's "match_intelligence"
            # family docstring for why this isn't a `StructuredQuery`).
            request = parsed.match_intelligence_request
            match_tool_name = {
                "inspect": "inspect_match", "turning_points": "get_match_turning_points",
                "partnerships": "get_match_partnerships", "chase_analysis": "get_chase_analysis",
            }[request.capability]
            tool_result = execute_match_tool(match_tool_name, {"match_id": request.match_id}, self.connection)
            answer = render_match_tool_result(tool_result)
            response = AgentResponse(
                question=question, route=Route.DETERMINISTIC, answer=answer, tools_executed=[tool_result],
                duration_seconds=time.monotonic() - start,
            )
            session.record(question, answer, None, None)
            session.record_match_context(request.match_id)
            return response

        if parsed.status == ParseStatus.PARSED:
            query = parsed.query
            interpretation = None
            # An ambiguous player name ("compare kohli and rohit"): use the candidate
            # with by far the most IPL appearances and say so (MEDIUM), or ask.
            names = query_player_names(query)
            resolved = disambiguate_names(question, names, self.connection) if names else None
            if resolved is not None:
                replacements, interpretation = resolved
                if replacements is None:
                    return self._clarify(question, session, start, interpretation)
                query = apply_replacements(query, replacements)
            result = execute_query(query, connection=self.connection)
            if result.status == QueryStatus.ERROR and result.error is not None and result.error.code in _NOT_FOUND_CODES:
                # A confident parse whose entity text doesn't exist ("rohit fare" from
                # "how does rohit fare against narine"): the understanding layer can
                # often ground the question properly -- or explain what didn't match.
                understanding = understand(question, self.connection, session.last_query)
                if understanding.interpretation.confidence in (Confidence.HIGH, Confidence.MEDIUM) and understanding.frame is not None:
                    return self._run_frame(question, session, start, understanding)
                if understanding.interpretation.options or understanding.interpretation.needed:
                    return self._clarify(question, session, start, understanding.interpretation)
            answer = render_result(result)
            tool_result = ToolResult(tool="phase6_parser", arguments={}, ok=result.status == QueryStatus.SUCCESS, query_result=result)
            response = AgentResponse(
                question=question, route=Route.DETERMINISTIC, answer=answer, tools_executed=[tool_result],
                duration_seconds=time.monotonic() - start, interpretation=interpretation,
            )
            session.record(question, answer, query, result)
            return response

        if parsed.status == ParseStatus.AMBIGUOUS_INTENT:
            candidates = ", ".join(i.value for i in (parsed.intent_candidates or []))
            answer = f"This could mean more than one thing ({candidates}) and I can't tell which deterministically: {parsed.reason}"
            return self._finish_blocked(question, session, start, answer, [parsed.reason or ""])

        needed = self._last_understanding.interpretation if self._last_understanding is not None else None
        if self.provider is None:
            return self._finish_blocked(
                question, session, start, _ai_unavailable_answer("no AI provider is configured"), ["no AI provider configured"], interpretation=needed,
            )

        unavailable = getattr(self.provider, "unavailable_reason", None)
        if unavailable:
            # A recent provider failure tripped the breaker (see ai.provider.GuardedProvider):
            # answer immediately instead of waiting several seconds for the same error.
            return self._finish_blocked(question, session, start, _ai_unavailable_answer(unavailable), ["AI provider unavailable"], interpretation=needed)

        return self._run_ai(question, session, start)

    def _try_research(self, question: str, session: ConversationSession, start: float) -> AgentResponse | None:
        from ipl_intelligence.research.planner import detect
        from ipl_intelligence.research.service import run_research

        if not detect(question):
            return None
        # The deterministic planner routed it here; the provider (if usable) is only
        # asked for the optional grounded summary -- see research.service.
        report, charts = run_research(question, self.connection, provider=self.provider, allow_ai_planning=False)
        if report.status == "unsupported":
            return None
        if report.status == "needs_input":
            interp = Interpretation(confidence=Confidence.UNCLEAR, needed=report.executive_finding,
                                    options=[InterpretationOption(question=q, label=q) for q in report.suggestions[:3]])
            return self._clarify(question, session, start, interp)
        answer = render_research(report)
        response = AgentResponse(
            question=question, route=Route.DETERMINISTIC, answer=answer, duration_seconds=time.monotonic() - start,
            research=report, research_visualizations=charts, model_calls=report.metrics.llm_calls if report.metrics else 0,
        )
        session.record(question, answer, None, None)
        return response

    def _try_understanding(self, question: str, session: ConversationSession, start: float, parsed) -> AgentResponse | None:
        """Returns None to leave the question to the existing flow unchanged: a named
        unsupported concept (which must keep its answer and never reach AI), or a
        last-resort player-name parse that genuinely resolves ("head stats") when the
        understanding layer found nothing better."""
        if parsed.status == ParseStatus.UNSUPPORTED:
            return None
        understanding = understand(question, self.connection, session.last_query)
        interp = understanding.interpretation
        self._last_understanding = understanding
        provider_usable = self.provider is not None and not getattr(self.provider, "unavailable_reason", None)
        # Words the lexicon couldn't place ("... at their peaks", "a full breakdown with
        # evidence") may carry meaning a grounded reading would drop: an available AI
        # provider gets the question, with what was retrieved. It can still only call
        # the same validated tools. Never for a question hinging on data the dataset
        # doesn't have, and never for an intent the parser already flagged ambiguous.
        ai_may_help = (
            provider_usable and not understanding.hard_unavailable and parsed.status != ParseStatus.AMBIGUOUS_INTENT
            and (understanding.unknown_words or interp.confidence == Confidence.UNCLEAR)
        )
        if interp.confidence in (Confidence.HIGH, Confidence.MEDIUM) and understanding.frame is not None and not (ai_may_help and understanding.unknown_words):
            return self._run_frame(question, session, start, understanding)

        if parsed.status == ParseStatus.PARSED and parsed.query is not None and parsed.query.player:
            if resolve_player(parsed.query.player, self.connection).status == ResolutionStatus.RESOLVED and not understanding.hard_unavailable:
                return None  # e.g. "head stats": the last-resort name rule resolved it
        if ai_may_help:
            return self._run_ai(question, session, start, context=understanding.context)
        if interp.confidence == Confidence.UNCLEAR and not understanding.hard_unavailable and not interp.unavailable:
            # Nothing grounded and no usable AI: the existing "AI unavailable" answer
            # (with deterministic examples) stays, now with what's needed attached.
            return None
        return self._clarify(question, session, start, interp)

    def _run_frame(self, question: str, session: ConversationSession, start: float, understanding) -> AgentResponse:
        frame, interp = understanding.frame, understanding.interpretation
        if frame.story is not None:
            response = self._run_story(question, session, start, frame.story)
            if response.interpretation is None and response.route != Route.BLOCKED:
                response.interpretation = interp
            return response
        result = execute_query(frame.query, connection=self.connection)
        answer = render_result(result)
        tool_result = ToolResult(tool="understanding", arguments={"question": frame.question}, ok=result.status == QueryStatus.SUCCESS, query_result=result)
        response = AgentResponse(
            question=question, route=Route.DETERMINISTIC, answer=answer, tools_executed=[tool_result],
            duration_seconds=time.monotonic() - start, interpretation=interp,
        )
        session.record(question, answer, frame.query, result)
        return response

    def _clarify(self, question: str, session: ConversationSession, start: float, interp: Interpretation) -> AgentResponse:
        answer = render_interpretation(interp)
        response = AgentResponse(
            question=question, route=Route.CLARIFY, answer=answer, interpretation=interp, duration_seconds=time.monotonic() - start,
        )
        session.record(question, answer, None, None)
        return response

    def _finish_blocked(
        self, question: str, session: ConversationSession, start: float, answer: str, warnings: list[str],
        interpretation: Interpretation | None = None,
    ) -> AgentResponse:
        response = AgentResponse(
            question=question, route=Route.BLOCKED, answer=answer, warnings=[w for w in warnings if w],
            duration_seconds=time.monotonic() - start, interpretation=interpretation,
        )
        session.record(question, answer, None, None)
        return response

    def _try_universal_search(self, question: str, session: ConversationSession, start: float, deterministic_only: bool = True, require_command: bool = True):
        """Phase 13, tried BEFORE the Phase 6 parser -- only acts when
        `search.parser.parse` (deterministic, no AI) recognizes the question
        outright. See the call site in `ask()` for why this must come first rather
        than fall back on `ParseStatus.UNSUPPORTED`: Phase 6's own last-resort
        "remaining text looks like a short name" rule
        (`nlu.rules._try_player_stats_fallback`) would otherwise swallow a novel
        search question as a doomed player-name guess and never reach
        `ParseStatus.UNSUPPORTED` at all.

        Deliberately NEVER passes `self.provider` to `run_search` (`deterministic_only`
        always `True` from this call site) -- the AI-assisted search parser must stay
        reachable only via the dedicated `/api/search` endpoint, an explicit,
        deliberate choice by a caller already using the search feature. Routing it
        through the general chat fallback would mean a question Phase 6 explicitly
        flagged as an unsupported CONCEPT (a subjective-judgment question, not a
        parsing gap -- e.g. "who is the most clutch player ever?") could reach the AI
        provider, breaking this project's "a genuinely unsupported concept never
        reaches AI" guarantee (see
        test_ai_agent_routing.py::test_unsupported_concept_never_reaches_ai).

        Returns `None` (never `AgentResponse`) when nothing recognized the
        question -- the caller falls through to Phase 6's own parser unchanged."""
        from ipl_intelligence.search.parser import parse as search_parse
        from ipl_intelligence.search.service import run_search

        if search_parse(question, require_command=require_command) is None:
            return None
        response = run_search(question=question, connection=self.connection, provider=None)
        answer = render_search_response(response)
        agent_response = AgentResponse(
            question=question, route=Route.DETERMINISTIC, answer=answer, duration_seconds=time.monotonic() - start,
            warnings=[e.message for e in response.errors] + [w.message for w in response.warnings], search=response.model_dump(mode="json"),
        )
        session.record(question, answer, None, None)
        session.last_cricket_query = response.query
        return agent_response

    def _try_search_followup(self, question: str, session: ConversationSession, start: float):
        """Phase 13 brief section 30 -- a terse refinement of the last search."""
        if session.last_cricket_query is None:
            return None
        from ipl_intelligence.search.parser import parse_refinement
        from ipl_intelligence.search.service import run_search

        refined = parse_refinement(question, session.last_cricket_query)
        if refined is None:
            return None
        response = run_search(query=refined, connection=self.connection, provider=self.provider)
        answer = render_search_response(response)
        agent_response = AgentResponse(
            question=question, route=Route.CONTEXT, answer=answer, duration_seconds=time.monotonic() - start,
            warnings=[e.message for e in response.errors] + [w.message for w in response.warnings], search=response.model_dump(mode="json"),
        )
        session.record(question, answer, None, None)
        session.last_cricket_query = response.query
        return agent_response

    def _run_investigation(self, question: str, session: ConversationSession, start: float, request: InvestigationRequest) -> AgentResponse:
        """Phase 9: a recognized investigation question routes straight to
        `investigation.planner.investigate` -- fully deterministic, no AI call,
        exactly like every other Phase 6/8 PARSED question. `request.match_id` may be
        `None` (a follow-up); it's filled in from `session.last_match_id` here, never
        guessed -- if there's no prior match context either, this asks for
        clarification (`Route.BLOCKED`) rather than picking one."""
        match_id = request.match_id or session.last_match_id
        if match_id is None:
            answer = "Which match are you asking about? Please name a match, e.g. \"What happened in match 1082591?\", first."
            return self._finish_blocked(question, session, start, answer, ["no match context available for this investigation"])

        try:
            result: InvestigationResult = investigate(
                match_id, request.investigation_type, self.connection,
                team_focus_text=request.team_focus, question=question,
            )
        except MatchNotFoundError as exc:
            return self._finish_blocked(question, session, start, f"This question could not be answered: {exc}", ["match not found"])
        except InvestigationError as exc:
            answer = f"This question could not be answered: {exc.message}"
            return self._finish_blocked(question, session, start, answer, [exc.message])

        answer = render_investigation_result(result)
        tool_result = ToolResult(tool="investigate", arguments={"match_id": match_id, "investigation_type": request.investigation_type.value}, ok=True, investigation_result=result)
        response = AgentResponse(
            question=question, route=Route.DETERMINISTIC, answer=answer, tools_executed=[tool_result],
            duration_seconds=time.monotonic() - start, investigation=result,
        )
        session.record(question, answer, None, None)
        session.record_match_context(match_id, result.team_focus)
        return response

    def _run_story(self, question: str, session: ConversationSession, start: float, request: StoryRequest) -> AgentResponse:
        """Phase 10: a recognized analytical-story question routes straight to
        `story.planner.answer_story_request` -- fully deterministic, no AI call,
        exactly like every other Phase 6/8/9 PARSED question. `request.match_id` may
        be `None` for a MATCH_STORY follow-up, filled in from `session.last_match_id`
        the same way Phase 9's `_run_investigation` does."""
        match_id = request.match_id
        if request.story_type == StoryType.MATCH_STORY:
            match_id = match_id or session.last_match_id
            if match_id is None:
                answer = "Which match are you asking about? Please name a match, e.g. \"Tell me the story of match 1082591\", first."
                return self._finish_blocked(question, session, start, answer, ["no match context available for this story"])

        interpretation = None
        names = [n for n in [*(request.players or []), request.batter, request.bowler] if n]
        resolved = disambiguate_names(question, names, self.connection) if names else None
        if resolved is not None:
            replacements, interpretation = resolved
            if replacements is None:
                return self._clarify(question, session, start, interpretation)
            request = request.model_copy(update={
                "players": [replacements.get(p, p) for p in request.players] if request.players else request.players,
                "batter": replacements.get(request.batter, request.batter) if request.batter else None,
                "bowler": replacements.get(request.bowler, request.bowler) if request.bowler else None,
            })

        try:
            result: StoryResult = answer_story_request(
                request.story_type, self.connection, question=question, players=request.players, role=request.role,
                batter=request.batter, bowler=request.bowler, match_id=match_id, metric=request.metric, depth=request.depth,
            )
        except (StoryError, WeightProfileError) as exc:
            message = exc.message if isinstance(exc, StoryError) else str(exc)
            return self._finish_blocked(question, session, start, f"This question could not be answered: {message}", [message])

        answer = render_story_result(result)
        tool_result = ToolResult(tool=STORY_TOOL_NAME, arguments={"story_type": request.story_type.value}, ok=True, story_result=result)
        response = AgentResponse(
            question=question, route=Route.DETERMINISTIC, answer=answer, tools_executed=[tool_result],
            duration_seconds=time.monotonic() - start, story=result, interpretation=interpretation,
        )
        session.record(question, answer, None, None)
        if match_id is not None:
            session.record_match_context(match_id)
        return response

    def _run_dna(self, question: str, session: ConversationSession, start: float, request: DnaRequest) -> AgentResponse:
        """Phase 15/16: Player DNA, archetypes, weaknesses and "similar but stronger",
        fully deterministic (`dna.intel.answer`). Names resolve through the Phase 5
        resolver; an ambiguous name is settled (or asked about) exactly as for any
        other question. One player -> their DNA + most similar players; two players ->
        their DNA side by side (role from the question, else the first player's
        primary role, else batting)."""
        names = list(request.players)
        interpretation = None
        resolved = disambiguate_names(question, names, self.connection)
        if resolved is not None:
            replacements, interpretation = resolved
            if replacements is None:
                return self._clarify(question, session, start, interpretation)
            names = [replacements.get(n, n) for n in names]
        ids = []
        for name in names:
            res = resolve_player(name, self.connection)
            if res.status != ResolutionStatus.RESOLVED:
                answer = f"This question could not be answered: No player found matching '{name}'"
                return self._finish_blocked(question, session, start, answer, [answer])
            ids.append(res.resolved.id)
        try:
            answer, extra = intel_answer(request.mode, ids, request.role, request.area, self.connection)
        except DnaError as exc:
            return self._finish_blocked(question, session, start, f"This question could not be answered: {exc}", [str(exc)])
        tool_result = ToolResult(tool=DNA_TOOL_NAME, arguments={"players": names, "role": request.role, "mode": request.mode}, ok=True,
                                 dna_result=next(iter(extra.values())))
        response = AgentResponse(
            question=question, route=Route.DETERMINISTIC, answer=answer, tools_executed=[tool_result],
            duration_seconds=time.monotonic() - start, interpretation=interpretation, **extra,
        )
        session.record(question, answer, None, None)
        return response

    def _run_ai(self, question: str, session: ConversationSession, start: float, context: str = "") -> AgentResponse:
        messages = [ProviderMessage(role="user", content=_build_user_message(question, session, context))]
        schemas = tool_schemas() + match_tool_schemas() + [investigate_tool_schema(), story_tool_schema(), dna_tool_schema()]
        tools_executed: list[ToolResult] = []
        text: str | None = None
        iterations = 0
        model_calls = 0
        input_tokens: int | None = None
        output_tokens: int | None = None

        for _ in range(self.max_iterations):
            iterations += 1
            try:
                response = self.provider.complete(system=self.system_prompt, messages=messages, tools=schemas)
                model_calls += 1
                if response.usage is not None:
                    input_tokens = (input_tokens or 0) + response.usage.input_tokens
                    output_tokens = (output_tokens or 0) + response.usage.output_tokens
            except Exception as exc:
                # A provider call failure (rate limit, auth, network, ...) is an
                # infrastructure problem, not a reason to crash the whole agent --
                # relay it plainly, with whatever evidence was already gathered, the
                # same way a missing provider is relayed rather than raised.
                # Never the raw exception text: it can carry the provider's full
                # response (account/billing URLs, request details).
                answer = _ai_unavailable_answer(describe_provider_error(exc))
                response_obj = AgentResponse(
                    question=question, route=Route.BLOCKED, answer=answer, tools_executed=tools_executed,
                    warnings=["AI provider call failed"], iterations=iterations, duration_seconds=time.monotonic() - start,
                )
                session.record(question, answer, None, None)
                return response_obj
            if not response.tool_calls:
                text = response.text or ""
                break
            messages.append(ProviderMessage(role="assistant", content=response.text, tool_calls=response.tool_calls))
            for call in response.tool_calls:
                if call.name == INVESTIGATE_TOOL_NAME:
                    result = execute_investigate_tool(call.arguments, self.connection)
                elif call.name == STORY_TOOL_NAME:
                    result = execute_story_tool(call.arguments, self.connection)
                elif call.name == DNA_TOOL_NAME:
                    result = execute_dna_tool(call.arguments, self.connection)
                elif call.name in MATCH_TOOL_NAMES:
                    result = execute_match_tool(call.name, call.arguments, self.connection)
                else:
                    result = execute_tool(call.name, call.arguments, self.connection)
                tools_executed.append(result)
                messages.append(
                    ProviderMessage(role="tool", tool_call_id=call.id, tool_name=call.name, content=_summarize_tool_result(result))
                )

        warnings: list[str] = []
        if text is None:
            text = _iteration_limit_message(tools_executed)
            warnings.append("reasoning iteration limit reached before a final answer")
        warnings.extend(_grounding_warnings(text, tools_executed))

        last_query_result = tools_executed[-1].query_result if tools_executed else None
        last_investigation = next(
            (t.investigation_result for t in reversed(tools_executed) if t.investigation_result is not None), None
        )
        last_story = next((t.story_result for t in reversed(tools_executed) if t.story_result is not None), None)
        last_dna = next((t.dna_result for t in reversed(tools_executed) if t.dna_result is not None), None)
        intel_fields = {}
        if isinstance(last_dna, WeaknessReport):
            intel_fields["weakness_report"] = last_dna
        elif isinstance(last_dna, StrongerSearch):
            intel_fields["stronger_search"] = last_dna
        elif isinstance(last_dna, list):
            intel_fields["archetype_catalogs"] = last_dna
        response_obj = AgentResponse(
            question=question, route=Route.AI, answer=text, tools_executed=tools_executed, warnings=warnings,
            iterations=iterations, duration_seconds=time.monotonic() - start, investigation=last_investigation, story=last_story,
            dna_report=last_dna if isinstance(last_dna, DnaReport) else None,
            dna_comparison=last_dna if isinstance(last_dna, DnaComparison) else None, **intel_fields,
            model_calls=model_calls, input_tokens=input_tokens, output_tokens=output_tokens,
        )
        session.record(question, text, None, last_query_result)
        if last_investigation is not None:
            session.record_match_context(last_investigation.match_id, last_investigation.team_focus)
        if last_story is not None and last_story.story_type == StoryType.MATCH_STORY:
            match_story = last_story.match_story
            if match_story is not None:
                session.record_match_context(match_story.match_id)
        return response_obj


def create_agent(
    connection: duckdb.DuckDBPyConnection, *, use_ai: bool = True, provider: AIProvider | None = None
) -> Agent:
    """Builds an `Agent`. When `provider` isn't given: constructs whichever real
    provider `config.resolve_provider_choice()` selects (`IPL_AI_PROVIDER` if set --
    "openai" | "anthropic" | "gemini" -- else OpenAI, Anthropic, then Gemini by which
    key is present), or `None`
    (deterministic-only -- never crashes for lack of a key, per this phase's "no-key"
    requirement) if neither is configured or `use_ai` is False."""
    if provider is None and use_ai:
        choice = config.resolve_provider_choice()
        if choice == "anthropic":
            from ipl_intelligence.ai.anthropic_provider import AnthropicProvider

            provider = AnthropicProvider(api_key=config.get_api_key(), model=config.get_model())
        elif choice == "openai":
            from ipl_intelligence.ai.openai_provider import OpenAIProvider

            provider = OpenAIProvider(api_key=config.get_openai_api_key(), model=config.get_openai_model())
        elif choice == "gemini":
            try:
                from ipl_intelligence.ai.gemini_provider import GeminiProvider

                provider = GeminiProvider(api_key=config.get_gemini_api_key(), model=config.get_gemini_model())
            except RuntimeError as exc:
                # Missing SDK or key: keep the deterministic engine up; AI questions get
                # a clean "unavailable" answer. The message is our own (no secrets).
                provider = UnavailableProvider(f"the Gemini provider could not be started: {exc}")
        if provider is not None and not isinstance(provider, UnavailableProvider):
            provider = GuardedProvider(provider)
    return Agent(connection=connection, provider=provider, max_iterations=config.get_max_iterations())


DETERMINISTIC_EXAMPLES = (
    "Who has the best economy in the death overs?",
    "Compare V Kohli and RG Sharma",
    "Who dismissed RG Sharma most?",
    "Find successful 180+ chases",
)


def _ai_unavailable_answer(reason: str) -> str:
    """The user-facing message when a question genuinely needs AI interpretation and
    none is available -- a plain reason, never a raw provider error (no status dump,
    no account/billing URL), plus questions that work without AI."""
    examples = "; ".join(f'"{q}"' for q in DETERMINISTIC_EXAMPLES)
    return (
        "This question isn't one the deterministic engine recognizes, and AI-assisted interpretation "
        f"isn't available right now: {reason}. Player stats, leaderboards, comparisons, matchups, "
        f"match investigations and Universal Search all work without AI -- for example {examples}."
    )


def render_search_response(response) -> str:
    """Deterministic (no-AI) rendering of a Phase 13 `search.model.SearchResponse`
    into plain text -- the Universal Search/Detective counterpart to `render_result`.
    `response` is typed `search.model.SearchResponse` (imported lazily by callers to
    avoid a module-level Phase 13 dependency in this Phase 7 module)."""
    if response.errors:
        return "This search could not be answered: " + "; ".join(e.message for e in response.errors)
    lines = [f"Interpreted as: {response.interpretation.target.value} where " + "; ".join(response.interpretation.conditions_described or ["(no filters)"])]
    if response.result_count == 0:
        lines.append("No results matched this search in the current dataset.")
        return "\n".join(lines)
    shown = min(len(response.items), 10)
    lines.append(f"Found {response.total_count} result(s)" + (f", showing the first {shown}:" if response.total_count > shown else ":"))
    for item in response.items[:10]:
        detail = item.summary or ", ".join(f"{m.field}={m.value}" for m in item.metrics)
        lines.append(f"- {item.display_label}: {detail}")
    return "\n".join(lines)


def render_result(result: QueryResult) -> str:
    """Deterministic (no-AI) rendering of a Phase 5 `QueryResult` into plain text --
    used for the DETERMINISTIC/CONTEXT routes, which never call the AI provider."""
    if result.status == QueryStatus.ERROR:
        return _render_error(result)
    return _render_success(result.data)


def render_match_tool_result(tool_result: ToolResult) -> str:
    """Deterministic (no-AI) rendering of a Phase 8 match-intelligence `ToolResult` --
    the match-intelligence-request counterpart to `render_result`."""
    if tool_result.argument_error:
        return f"This question could not be answered: {tool_result.argument_error}"
    data = tool_result.match_intelligence_result
    if data is None:
        return "This question could not be answered."

    from ipl_intelligence.match_intelligence.models import MatchIntelligence  # local import: agent.py stays

    if isinstance(data, MatchIntelligence):
        lines = [f"{' vs '.join(data.teams)} — {data.start_date} at {data.venue_display_name or data.venue_id}."]
        for innings in data.innings:
            lines.append(f"Innings {innings.innings_number} ({innings.batting_team}): {innings.runs}/{innings.wickets} in {innings.overs_display} overs.")
        if data.winner:
            lines.append(f"Result: {data.winner} won" + (f" by {int(data.win_by_runs)} runs." if data.win_by_runs else f" by {int(data.win_by_wickets)} wickets." if data.win_by_wickets else "."))
        elif data.result_special == "tie" and data.eliminator_winner:
            lines.append(f"Result: tied in regulation, resolved by a Super Over won by {data.eliminator_winner}.")
        elif data.result_special:
            lines.append(f"Result: {data.result_special}.")
        if data.collapses:
            lines.append(f"{len(data.collapses)} collapse(s) detected.")
        if data.turning_points:
            lines.append("Turning points: " + "; ".join(tp.description for tp in data.turning_points[:5]))
        return "\n".join(lines)

    if isinstance(data, list):
        if not data:
            return "No matching evidence was found for this match (a proven empty result, not missing data)."
        first = data[0]
        if hasattr(first, "description"):  # TurningPointCandidate
            return "\n".join(f"{i + 1}. {tp.description}" for i, tp in enumerate(data[:10]))
        if hasattr(first, "batter_a_display_name"):  # Partnership
            return "\n".join(
                f"{i + 1}. {p.batter_a_display_name} & {p.batter_b_display_name}: {p.runs} runs off {p.legal_balls} balls "
                f"(overs {p.start_over}-{p.end_over})"
                for i, p in enumerate(data[:10])
            )
        if hasattr(first, "required_run_rate"):  # ChasePressurePoint
            return "\n".join(
                f"Over {p.over_number}: {p.score} runs, {p.wickets_remaining} wickets remaining, chasing {p.target}, "
                f"{p.runs_required} needed off {p.legal_balls_remaining} balls (RRR {p.required_run_rate})"
                for p in data
            )
        return "\n".join(str(row) for row in data[:10])

    return str(data)


def render_investigation_result(result: InvestigationResult) -> str:
    """Deterministic (no-AI) rendering of a Phase 9 `InvestigationResult` -- the
    concise conclusion, followed by the top findings with their evidence-based
    language intact (never re-worded into stronger causal claims than the finding
    itself uses -- CLAUDE.md/docs/AI_BOUNDARIES.md "Phase 9")."""
    lines = [result.conclusion]
    extra_findings = [f for f in result.findings if f.claim not in result.conclusion]
    if extra_findings:
        lines.append("")
        lines.append("Additional findings:")
        lines.extend(f"- ({f.strength}) {f.claim}" for f in extra_findings[:5])
    if result.limitations:
        lines.append("")
        lines.extend(f"Note: {note}" for note in result.limitations)
    return "\n".join(lines)


def render_story_result(result: StoryResult) -> str:
    """Deterministic (no-AI) rendering of a Phase 10 `StoryResult` -- the conclusion,
    followed by the top claims (never re-worded into a stronger claim than the story
    itself makes -- CLAUDE.md rule 18/docs/AI_BOUNDARIES.md "Phase 10")."""
    lines = [result.conclusion]
    extra_claims = [c for c in result.claims if c.statement not in result.conclusion][:5]
    if extra_claims:
        lines.append("")
        lines.append("Additional claims:")
        lines.extend(f"- ({c.strength}) {c.statement}" for c in extra_claims)
    if result.limitations:
        lines.append("")
        lines.extend(f"Note: {note}" for note in result.limitations)
    return "\n".join(lines)


def _render_error(result: QueryResult) -> str:
    error = result.error
    if error is None:
        return "This question could not be answered."
    if error.candidates:
        names = ", ".join(f"{c.display_name}" + (f" ({c.context})" if c.context else "") for c in error.candidates)
        return f"That reference is ambiguous — it could mean: {names}. Please specify which one."
    return f"This question could not be answered: {error.message}"


def _render_success(data: object) -> str:
    if isinstance(data, list):
        if not data:
            return "No matching records were found in the dataset — this is a proven result, not missing data."
        lines = [f"{i + 1}. {_render_row(row)}" for i, row in enumerate(data[:10])]
        suffix = f"\n(...and {len(data) - 10} more)" if len(data) > 10 else ""
        return "\n".join(lines) + suffix
    return _render_row(data)


_PREFERRED_FIELDS = (
    "display_name", "batter_display_name", "bowler_display_name",
    "runs", "wickets", "balls", "balls_faced", "matches", "innings",
    "average", "strike_rate", "economy", "dismissals",
    "season_raw", "highest_score", "meets_qualification",
)


def _render_row(obj: object) -> str:
    if hasattr(obj, "model_dump"):
        data = obj.model_dump()
    else:
        return str(obj)
    parts = [f"{key}={data[key]}" for key in _PREFERRED_FIELDS if data.get(key) is not None]
    if not parts:
        parts = [f"{k}={v}" for k, v in data.items() if v is not None]
    return ", ".join(parts)


def _dataset_coverage(connection: duckdb.DuckDBPyConnection) -> tuple[str | None, str | None]:
    try:
        row = connection.execute("SELECT MIN(season_start_year), MAX(season_start_year) FROM matches").fetchone()
    except duckdb.Error:
        return None, None
    if row is None or row[0] is None:
        return None, None
    return str(row[0]), str(row[1])


def _normalize(text: str) -> str:
    normalized = text.strip().lower()
    normalized = re.sub(r"[?!]+", "", normalized)
    return re.sub(r"\s+", " ", normalized).strip()


def _try_followup(question: str, session: ConversationSession) -> StructuredQuery | None:
    """A deterministic (no-AI) enhancement of Phase 6: if the previous turn resolved
    a query and this turn is JUST a new filter (a phase/season/limit phrase, with
    nothing else but filler words left over), reuse the previous entities. See
    module docstring's CONTEXT route."""
    if session.last_query is None:
        return None
    working = _normalize(question)
    phase, working = extract_phase(working)
    season, working = extract_season(working)
    limit, working = extract_limit(working)
    working = collapse_whitespace(working)
    leftover = [tok for tok in working.split() if tok not in _FOLLOWUP_FILLERS]
    if leftover or (phase is None and season is None and limit is None):
        return None

    updates: dict = {}
    if phase is not None:
        updates["phase"] = phase
    if season is not None:
        updates["season"] = season
    if limit is not None and session.last_query.ranking is not None:
        updates["ranking"] = session.last_query.ranking.model_copy(update={"limit": limit})
    return session.last_query.model_copy(update=updates)


def _build_user_message(question: str, session: ConversationSession, retrieved: str = "") -> str:
    """The question plus compact context: the previous turn's query (for follow-ups)
    and, when the understanding layer ran, what it grounded in the question (dataset
    names for mentioned entities, mapped terms, candidate readings) -- names and
    definitions only, never a statistic; every number still comes from a tool."""
    note = ""
    if session.last_query is not None:
        context = session.last_query.model_dump(exclude_none=True, exclude={"intent"})
        note = f"(Context: the previous turn was a {session.last_query.intent.value} query with fields {context}.)\n"
    if retrieved:
        note += f"({retrieved})\n"
    return note + question


def render_research(report) -> str:
    """Plain-text form of a research report (CLI / `answer`); the browser renders the
    structured report."""
    lines = [report.executive_finding, ""]
    for f in report.findings:
        lines.append(f"[{f.verdict.value.replace('_', ' ')}] {f.statement} — {f.summary}")
    if report.limitations:
        lines += ["", "Limitations: " + " ".join(report.limitations[:3])]
    return "\n".join(lines)


def render_interpretation(interp: Interpretation) -> str:
    """Plain-text form of a clarification (CLI / `answer` field); the browser renders
    the structured `interpretation` instead."""
    lines: list[str] = []
    lines += interp.unavailable
    if interp.needed:
        lines.append(interp.needed)
    if interp.options:
        lines.append("Did you mean:")
        lines += [f"  {i}. {o.label} — ask: \"{o.question}\"" for i, o in enumerate(interp.options, 1)]
    lines += interp.assumptions
    return "\n".join(lines) or "I couldn't find a question I can answer from the dataset in that."


def _summarize_tool_result(result: ToolResult) -> str:
    if result.argument_error:
        return f"ERROR: invalid arguments — {result.argument_error}"
    if result.investigation_result is not None:
        # The full structured InvestigationResult -- compact by construction
        # (EvidenceItem/Finding are already small; see investigation/models.py) --
        # is what the model reasons over. It never receives raw deliveries or the
        # full MatchIntelligence object here.
        return result.investigation_result.model_dump_json()
    if result.dna_result is not None:
        # Phase 15: rounded values + the deterministic trait/explanation sentences --
        # the model describes these, it never computes a DNA number itself.
        return json.dumps(compact_for_ai(result.dna_result), default=str)
    if result.story_result is not None:
        # Same principle for Phase 10: the compact StoryResult (evidence/claims/
        # dimension results) is what the model reasons over -- never raw career
        # tables or chart coordinate arrays (this phase's "cost/token efficiency"
        # requirement).
        return result.story_result.model_dump_json()
    if result.match_intelligence_result is not None:
        data = result.match_intelligence_result
        if isinstance(data, list):
            if not data:
                return "No matching records found (a valid, proven empty result)."
            return json.dumps([_safe_dump(row) for row in data[:15]], default=str)
        return json.dumps(_safe_dump(data), default=str)
    query_result = result.query_result
    if query_result is None:
        return "ERROR: tool did not run"
    if query_result.status == QueryStatus.ERROR:
        error = query_result.error
        candidates = f" Candidates: {[c.display_name for c in error.candidates]}" if error and error.candidates else ""
        return f"ERROR [{error.code.value if error else 'unknown'}]: {error.message if error else ''}{candidates}"
    data = query_result.data
    if isinstance(data, list):
        if not data:
            return "No matching records found (a valid, proven empty result)."
        return json.dumps([_safe_dump(row) for row in data[:15]], default=str)
    return json.dumps(_safe_dump(data), default=str)


def _safe_dump(obj: object) -> object:
    return obj.model_dump() if hasattr(obj, "model_dump") else obj


def _iteration_limit_message(tools_executed: list[ToolResult]) -> str:
    if not tools_executed:
        return "I reached the reasoning limit for this question without gathering any data. Please ask a more specific question."
    return (
        f"I reached the reasoning limit ({len(tools_executed)} tool call(s) made) before finishing. "
        "Here is the evidence gathered so far — please ask a more specific follow-up if this doesn't fully answer your question."
    )


def _grounding_warnings(text: str | None, tools_executed: list[ToolResult]) -> list[str]:
    """Best-effort, heuristic structural safety net (not a substitute for the system
    prompt's rules): flags numbers in the final answer that don't appear anywhere in
    the tool evidence, so a caller/test can treat them as unverified rather than
    trusting the model's prose outright."""
    if not text:
        return []
    if not tools_executed:
        return ["no tool was called for this answer — treat any statistic in it as unverified"] if _NUMBER_RE.search(text) else []
    evidence_blob = " ".join(_summarize_tool_result(r) for r in tools_executed)
    unsupported = sorted({n for n in _NUMBER_RE.findall(text) if n not in evidence_blob})
    if unsupported:
        return [f"answer mentions number(s) {', '.join(unsupported)} not found in any tool result — verify before trusting"]
    return []
