"""Research planner: question -> (study, resolved scope) -> ResearchPlan.

Deterministic first: research cues pick one of the studies in `studies.STUDIES`, and
entities resolve through the Phase 5 resolvers / Phase 14 understanding layer (never a
second resolver). When the rules recognize no study and an AI provider is usable, the
AI may choose a study and its parameters through ONE constrained tool call whose
schema only allows the known studies, phases and years -- the choice is then resolved
and validated exactly like a deterministic one. The AI never writes a step, a tool
argument that reaches the database, or SQL.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

import duckdb

from ipl_intelligence.research.model import ResearchBudget, ResearchPlan, Scope
from ipl_intelligence.research.studies import PHASE_LABEL, STUDIES

YEAR = r"((?:19|20)\d{2})"
_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}

CUES = {
    "chase": re.compile(r"\b(chase|chases|chasing|run[- ]chases?|batting second|target)\b"),
    "struggle": re.compile(r"\b(struggl\w*|fail\w*|poor\w*|bad|weak\w*|lose|lost|losing|why|problem\w*|trouble\w*|do(?:ne|ing)? well|did well|"
                           r"succe\w*|good|strong\w*|perform\w*|record)\b"),
    "recover": re.compile(r"\b(recover\w*|bounc\w* back|c[ao]me back|comebacks?|rebuil\w*)\b"),
    "wickets": re.compile(r"\bwickets?\b"),
    "collapse": re.compile(r"\bcollaps\w*"),
    "late": re.compile(r"\b(late|later|death|end|final|finish\w*|last few)\b"),
    "solve": re.compile(r"\b(solv\w*|fix\w*|address\w*|help\w*|shore up|plug\w*|fill\w*|cover\w*|replace\w*|strengthen\w*)\b"),
    "weakness": re.compile(r"\b(weakness\w*|weak|problem\w*|gap|issue\w*|struggl\w*|hole)\b"),
    "change": re.compile(r"\b(improv\w*|declin\w*|drop\w*|chang\w*|better|worse|ris\w*|rose|fell|fall\w*|progress\w*|jump\w*|significant\w*|dip\w*)\b"),
    "home_away": re.compile(r"\b(away|home|on the road)\b"),
    "match_id": re.compile(r"\bmatch\s+(?:id\s+)?[a-z_]*\d[a-z0-9_]*\b|\b\d{6,}\b|\b\d{4}-\d{2}-\d{2}\b"),
}


@dataclass
class PlanOutcome:
    plan: ResearchPlan | None = None
    status: str = "planned"
    """planned | needs_input | unsupported"""
    message: str = ""
    suggestions: list[str] = field(default_factory=list)
    llm_calls: int = 0
    llm_ms: float = 0.0


SUGGESTIONS = [
    "Why did Chennai Super Kings struggle in chases between 2019 and 2024?",
    "Which teams recovered most often after losing 3 wickets inside the powerplay?",
    "Was V Kohli's improvement in the death overs significant compared with his earlier seasons?",
    "Find teams that looked strong initially but frequently collapsed late in chases.",
    "Which players could have solved Mumbai Indians' middle-over weakness based on Player DNA?",
]


def parse_period(text: str) -> tuple[str | None, str | None, str, str | None]:
    """(date_from, date_to, label, split_date). Semantics match Universal Search:
    "after 2020" = from 2021-01-01, "since 2020" = from 2020-01-01."""
    t = text.lower()
    if m := re.search(rf"\b(?:between|from)\s+{YEAR}\s+(?:and|to|-|until)\s+{YEAR}\b", t) or re.search(rf"\b{YEAR}\s*(?:-|to|–)\s*{YEAR}\b", t):
        a, b = sorted((int(m.group(1)), int(m.group(2))))
        return f"{a}-01-01", f"{b}-12-31", f"{a}–{b}", None
    if m := re.search(rf"\bafter\s+{YEAR}\b", t):
        y = int(m.group(1)) + 1
        return f"{y}-01-01", None, f"after {y - 1}", f"{y}-01-01"
    if m := re.search(rf"\b(?:since|from)\s+{YEAR}\b", t):
        return f"{m.group(1)}-01-01", None, f"since {m.group(1)}", f"{m.group(1)}-01-01"
    if m := re.search(rf"\bbefore\s+{YEAR}\b", t):
        y = int(m.group(1)) - 1
        return None, f"{y}-12-31", f"before {y + 1}", None
    if m := re.search(rf"\b(?:in|during)\s+{YEAR}\b", t):
        return f"{m.group(1)}-01-01", f"{m.group(1)}-12-31", m.group(1), None
    return None, None, "all IPL seasons", None


def _entities(question: str, connection):
    from ipl_intelligence.search.executor import _resolve_team
    from ipl_intelligence.understanding.entities import dominant_candidate, player_facts
    from ipl_intelligence.understanding.interpret import analyze

    a = analyze(question, connection)
    teams = []
    for m in a.of("team"):
        ids, label, issues = _resolve_team(m.text, connection, allow_rename_group=True)
        if ids:
            teams.append((ids, label))
    player = None
    for m in a.of("player"):
        c = m.resolved or dominant_candidate(m.candidates, player_facts(connection))
        if c is not None:
            player = (c.id, c.display_name)
            break
    return a, teams, player


def _wickets(text: str) -> int | None:
    if m := re.search(r"\b(\d|one|two|three|four|five|six)\+?\s+wickets?\b", text):
        v = m.group(1)
        return int(v) if v.isdigit() else _NUM[v]
    return None


_GENERAL_CHASE = re.compile(r"\b(chases|chasing|run[- ]chases|batting second)\b")


def detect(question: str) -> bool:
    """Cheap pre-check (no database): does this read like a multi-part research
    question rather than a single lookup? Used by the Ask route to decide whether to
    hand the question to the research agent at all."""
    t = question.lower()
    if CUES["match_id"].search(t):
        return False  # a single match: Phase 9 investigation's job
    has = {k: bool(r.search(t)) for k, r in CUES.items()}
    return (
        (has["recover"] and has["wickets"])
        # "which TEAMS collapse late most often" is a study; "find matches with a late
        # collapse" is a Universal Search listing and stays there.
        or (has["collapse"] and has["late"] and bool(re.search(r"\bteams\b|\bwhich team\b|\bmost often\b|\bfrequently\b", t)))
        or (has["solve"] and has["weakness"] and ("player" in t or "who" in t or "which" in t))
        # Chasing in general ("chases", "chasing"), not "the chase" of one match.
        or (bool(_GENERAL_CHASE.search(t)) and has["struggle"] and bool(re.search(r"\bwhy\b|\bhow\b|\bwhat\b|\bdid\b|\bwas\b", t)))
        or (has["change"] and "significant" in t)
    )


_EXAMPLE_TEAMS = ("Chennai Super Kings", "Mumbai Indians", "Royal Challengers Bengaluru")


def _team_suggestions(study: str, phase: str | None, period: str | None) -> list[str]:
    """The same question with a real team filled in -- phase and period kept."""
    if study == "weakness_candidates":
        p = {"powerplay": "powerplay", "middle": "middle-over", "death": "death-over"}.get(phase or "", "middle-over")
        return [f"Which players could solve {team}' {p} weakness based on Player DNA?" if team.endswith("s")
                else f"Which players could solve {team}'s {p} weakness based on Player DNA?" for team in _EXAMPLE_TEAMS]
    when = "" if not period or period == "all IPL seasons" else (f" in {period}" if period[0].isdigit() else f" {period}")
    return [f"Why did {team} struggle in chases{when}?" for team in _EXAMPLE_TEAMS]


def plan_question(question: str, connection: duckdb.DuckDBPyConnection, budget: ResearchBudget | None = None) -> PlanOutcome:
    """The deterministic planner."""
    budget = budget or ResearchBudget()
    question_text = re.sub(r"(\w)'(?=\s|$)", r"\1", question)  # "Indians' weakness" -> "Indians weakness"
    question_text = re.sub(r"(\w)-(overs?)\b", r"\1 \2", question_text)  # "death-overs" -> "death overs"
    t = question_text.lower()
    has = {k: bool(r.search(t)) for k, r in CUES.items()}
    a, teams, player = _entities(question_text, connection)
    date_from, date_to, period, split = parse_period(question)
    notes = []
    if has["home_away"]:
        notes.append("Home/away: team home grounds aren't recorded in the dataset, so every match in the period is included.")

    study = None
    if has["solve"] and has["weakness"]:
        study = "weakness_candidates"
    elif has["recover"] and has["wickets"]:
        study = "recovery_frequency"
    elif has["collapse"] and has["late"]:
        study = "late_collapse"
    elif player is not None and has["change"]:
        study = "player_phase_change"
    elif has["chase"] and (teams or has["struggle"]):
        study = "chase_diagnosis"
    if study is None:
        return PlanOutcome(status="unsupported", message="This doesn't match a research design the agent can run.", suggestions=SUGGESTIONS)

    scope = Scope(date_from=date_from, date_to=date_to, period_label=period, phase=a.phase, notes=notes)
    if study in ("chase_diagnosis", "weakness_candidates"):
        if not teams:
            return PlanOutcome(status="needs_input", message="Which team? The dataset names teams in full (e.g. Chennai Super Kings) or by abbreviation (CSK).",
                               suggestions=_team_suggestions(study, a.phase, period))
        scope.team_ids, scope.team_label = teams[0]
    if study == "weakness_candidates" and not scope.phase:
        return PlanOutcome(status="needs_input", message="Which phase is the weakness in — the powerplay, the middle overs or the death overs?",
                           suggestions=[f"Which players could solve {scope.team_label}'s {p} weakness based on Player DNA?"
                                        for p in ("powerplay", "middle-over", "death-over")])
    if study == "player_phase_change":
        scope.player_id, scope.player_label = player
        scope.date_from = scope.date_to = None
        scope.period_label = "career"
        if split:
            from datetime import date, timedelta

            scope.parameters["split_date"] = split
            scope.parameters["split_date_end"] = (date.fromisoformat(split) - timedelta(days=1)).isoformat()
    if study == "recovery_frequency":
        scope.parameters["wickets"] = _wickets(t) or 3
        scope.parameters["phase"] = scope.phase or "powerplay"
    return PlanOutcome(plan=build_plan(question, study, scope, budget, planned_by="deterministic"))


def build_plan(question: str, study_key: str, scope: Scope, budget: ResearchBudget, planned_by: str) -> ResearchPlan:
    study = STUDIES[study_key]
    steps = study.steps(scope)  # never truncated: steps past the budget are marked skipped_budget, visibly
    return ResearchPlan(
        question=question, study=study_key, study_label=study.label, planned_by=planned_by, scope=scope,
        hypotheses=study.hypotheses(scope), steps=steps, budget=budget,
        stopping_conditions=study.stopping(scope) + [f"Hard limits: {budget.max_tool_calls} tool calls, {budget.max_seconds:.0f} s, "
                                                     f"{budget.max_uncached_matches} match rebuilds, {budget.max_llm_calls} AI calls."],
    )


# ---------------------------------------------------------------------------
# AI-assisted planning (only when the rules recognize no study)
# ---------------------------------------------------------------------------

AI_PLAN_TOOL = "choose_research_study"
AI_PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "study": {"type": "string", "enum": list(STUDIES)},
        "team": {"type": "string", "description": "Team name as written in the question, if the study needs one."},
        "player": {"type": "string", "description": "Player name as written, for player_phase_change."},
        "phase": {"type": "string", "enum": list(PHASE_LABEL)},
        "year_from": {"type": "integer", "minimum": 2007, "maximum": 2030},
        "year_to": {"type": "integer", "minimum": 2007, "maximum": 2030},
        "wickets": {"type": "integer", "minimum": 1, "maximum": 6},
    },
    "required": ["study"],
}
AI_PLAN_SYSTEM = (
    "You choose ONE research design for an IPL cricket question from a fixed list, with its parameters. "
    "Designs: chase_diagnosis (why a team did badly/well in chases), recovery_frequency (which teams recover after early wickets), "
    "player_phase_change (whether a player's performance really changed), late_collapse (teams collapsing late in chases), "
    "weakness_candidates (players whose profile matches a team's weak phase). If none fits, answer in text without calling the tool. "
    "Never invent numbers; you only choose the design."
)


def plan_with_ai(question: str, connection, provider, budget: ResearchBudget) -> PlanOutcome:
    import time

    from ipl_intelligence.ai.provider import ProviderMessage, ToolSchema

    start = time.perf_counter()
    try:
        from ipl_intelligence.research.service import call_with_timeout

        response = call_with_timeout(lambda: provider.complete(
            system=AI_PLAN_SYSTEM, messages=[ProviderMessage(role="user", content=question)],
            tools=[ToolSchema(name=AI_PLAN_TOOL, description="Choose the research design.", parameters=AI_PLAN_SCHEMA)]), budget.max_llm_seconds)
    except Exception:
        return PlanOutcome(status="unsupported", message="The AI planner is unavailable, and the rules didn't recognize a research design in this question.",
                           suggestions=SUGGESTIONS, llm_calls=1, llm_ms=(time.perf_counter() - start) * 1000)
    ms = (time.perf_counter() - start) * 1000
    call = next((c for c in response.tool_calls if c.name == AI_PLAN_TOOL), None)
    if call is None:
        return PlanOutcome(status="unsupported", message="No research design fits this question.", suggestions=SUGGESTIONS, llm_calls=1, llm_ms=ms)
    args = call.arguments if isinstance(call.arguments, dict) else json.loads(call.arguments or "{}")
    if args.get("study") not in STUDIES:
        return PlanOutcome(status="unsupported", message="No research design fits this question.", suggestions=SUGGESTIONS, llm_calls=1, llm_ms=ms)
    # Re-plan deterministically from a canonical question built from the validated
    # choice -- the AI's words never reach a tool.
    canonical = _canonical_question(args)
    outcome = plan_question(canonical, connection, budget) if canonical else PlanOutcome(status="unsupported")
    if outcome.plan is not None:
        outcome.plan.question = question
        outcome.plan.planned_by = "ai"
    outcome.llm_calls, outcome.llm_ms = 1, ms
    if outcome.status != "planned" and not outcome.suggestions:
        outcome.suggestions = SUGGESTIONS
    return outcome


def _canonical_question(a: dict) -> str | None:
    years = ""
    if a.get("year_from") and a.get("year_to"):
        years = f" between {a['year_from']} and {a['year_to']}"
    elif a.get("year_from"):
        years = f" since {a['year_from']}"
    phase = {"powerplay": "powerplay", "middle": "middle overs", "death": "death overs"}.get(a.get("phase") or "", "")
    s = a["study"]
    if s == "chase_diagnosis" and a.get("team"):
        return f"Why did {a['team']} struggle in chases{years}?"
    if s == "recovery_frequency":
        return f"Which teams recovered most often after losing {a.get('wickets', 3)} wickets in the {phase or 'powerplay'}{years}?"
    if s == "player_phase_change" and a.get("player"):
        return f"Was {a['player']}'s change in the {phase or 'death overs'} significant{years.replace('between', 'after').split(' and')[0] if years else ''}?"
    if s == "late_collapse":
        return f"Which teams collapsed late in chases{years}?"
    if s == "weakness_candidates" and a.get("team") and phase:
        return f"Which players could solve {a['team']}'s {phase} weakness{years}?"
    return None
