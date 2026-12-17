"""Phase 17 entry point: run one research question end to end.

    plan (deterministic; AI only chooses among the same studies when the rules can't)
      -> execute the plan's tool steps under the budget
      -> one adaptive follow-up round (e.g. the worked example, reference players)
      -> evaluate: evidence, counter-evidence, verdicts, synthesis, charts
      -> optional AI summary of the findings, kept only if every number in it is in
         the evidence (otherwise dropped -- the deterministic report stands alone)
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
import re
import time

import duckdb

from ipl_intelligence.research.executor import ExecutionState, run_steps
from ipl_intelligence.research.model import ResearchBudget, ResearchMetrics, ResearchReport
from ipl_intelligence.research.planner import PlanOutcome, plan_question, plan_with_ai
from ipl_intelligence.research.studies import STUDIES
from ipl_intelligence.visualization.spec import VisualizationSpec

_NUMBER = re.compile(r"\d+(?:\.\d+)?")
SUMMARY_SYSTEM = (
    "You write a short (at most 120 words) plain-English summary of an IPL research report for a cricket fan. "
    "Use ONLY numbers that appear in the findings you are given, copied exactly. Describe associations, never causes "
    "(say 'coincided with', 'was associated with'); never say what would have happened otherwise. "
    "Say clearly when the evidence is mixed or not significant."
)


def call_with_timeout(fn, timeout: float):
    """Run one provider call with a wall-time cap. On timeout the call is abandoned
    (its thread finishes in the background and its answer is discarded) and
    TimeoutError is raised -- the caller treats that like any provider failure."""
    pool = ThreadPoolExecutor(max_workers=1)
    try:
        return pool.submit(fn).result(timeout=timeout)
    except FutureTimeout:
        raise TimeoutError(f"AI call exceeded {timeout:.0f} s") from None
    finally:
        pool.shutdown(wait=False)


def _usable(provider) -> bool:
    return provider is not None and not getattr(provider, "unavailable_reason", None)


def run_research(
    question: str, connection: duckdb.DuckDBPyConnection, provider=None, budget: ResearchBudget | None = None, allow_ai_planning: bool = True,
) -> tuple[ResearchReport, dict[str, VisualizationSpec]]:
    started = time.perf_counter()
    budget = budget or ResearchBudget()
    outcome: PlanOutcome = plan_question(question, connection, budget)
    if outcome.status == "unsupported" and allow_ai_planning and _usable(provider) and budget.max_llm_calls > 0:
        outcome = plan_with_ai(question, connection, provider, budget)
    llm_calls, llm_ms = outcome.llm_calls, outcome.llm_ms

    if outcome.plan is None:
        total = (time.perf_counter() - started) * 1000
        return ResearchReport(
            question=question, status=outcome.status, executive_finding=outcome.message, plan=None, suggestions=outcome.suggestions,
            metrics=ResearchMetrics(total_ms=round(total, 1), tool_calls=0, tool_calls_failed=0, expensive_operations=0, matches_rebuilt=0,
                                    llm_calls=llm_calls, deterministic_ms=round(total - llm_ms, 1), llm_ms=round(llm_ms, 1), budget_exhausted=False),
        ), {}

    plan = outcome.plan
    study = STUDIES[plan.study]
    state = ExecutionState(budget=budget)
    run_steps(plan.steps, state, connection)
    extra = study.followup(plan.scope, state)
    if extra:
        plan.steps.extend(extra)
        run_steps(extra, state, connection)
    result = study.evaluate(plan.scope, state, plan.hypotheses)

    failed_or_skipped = [s for s in plan.steps if s.status != "done"]
    status = "partial" if failed_or_skipped else "complete"
    limitations = list(dict.fromkeys(result.limitations))
    for s in failed_or_skipped:
        limitations.append(f"Step {s.id} ({s.purpose}) was {s.status.replace('_', ' ')}" + (f": {s.error}" if s.error else "") + ".")

    report = ResearchReport(
        question=question, status=status, executive_finding=result.executive, plan=plan, findings=result.findings, evidence=result.evidence,
        synthesis=result.synthesis, examples=result.examples, limitations=limitations, chart_refs=list(result.charts),
    )

    if _usable(provider) and llm_calls < budget.max_llm_calls:
        summary, ms, problem = _ai_summary(report, provider, budget.max_llm_seconds)
        llm_calls += 1
        llm_ms += ms
        report.ai_summary = summary
        if problem == "ungrounded":
            report.limitations.append("An AI-written summary was withheld because it stated a number not present in the evidence.")
        elif problem == "failed":
            report.limitations.append("The AI summary was unavailable (provider error); the report above is complete without it.")

    total = (time.perf_counter() - started) * 1000
    report.metrics = ResearchMetrics(
        total_ms=round(total, 1), tool_calls=state.tool_calls, tool_calls_failed=state.failed, expensive_operations=state.expensive,
        matches_rebuilt=state.matches_rebuilt, llm_calls=llm_calls, deterministic_ms=round(total - llm_ms, 1), llm_ms=round(llm_ms, 1),
        budget_exhausted=state.exhausted,
    )
    return report, {k: v for k, v in result.charts.items() if v is not None}


def _ai_summary(report: ResearchReport, provider, timeout: float = 8.0) -> tuple[str | None, float, str | None]:
    """An AI-written paragraph over the deterministic findings -- dropped unless every
    number it states appears in the report's own evidence and summaries."""
    from ipl_intelligence.ai.provider import ProviderMessage

    facts = {
        "question": report.question, "executive_finding": report.executive_finding,
        "findings": [{"hypothesis": f.statement, "verdict": f.verdict.value, "summary": f.summary} for f in report.findings],
        "limitations": report.limitations[:4],
    }
    start = time.perf_counter()
    try:
        response = call_with_timeout(
            lambda: provider.complete(system=SUMMARY_SYSTEM, messages=[ProviderMessage(role="user", content=json.dumps(facts))], tools=[]), timeout)
    except Exception:
        return None, (time.perf_counter() - start) * 1000, "failed"
    ms = (time.perf_counter() - start) * 1000
    text = (response.text or "").strip()
    if not text:
        return None, ms, None
    blob = " ".join([report.executive_finding, *(f.summary for f in report.findings), *(e.statement for e in report.evidence)])
    grounded = set(_NUMBER.findall(blob))
    if any(n not in grounded for n in _NUMBER.findall(text)):
        return None, ms, "ungrounded"  # an unverifiable number: the deterministic report stands alone
    return text, ms, None
