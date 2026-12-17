"""Executes a list of `cases.BenchmarkCase` against the real `ai.agent.Agent` (the
exact same class the CLI/API use) and reports pass/fail per case, broken down by
category and by route -- Phase 12 requirements 3 and 5.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import duckdb

from ipl_intelligence.ai.agent import Agent
from ipl_intelligence.ai.provider import AIProvider
from ipl_intelligence.ai.session import ConversationSession
from ipl_intelligence.benchmarks.cases import BenchmarkCase


@dataclass
class CaseResult:
    id: str
    category: str
    question: str
    passed: bool
    problems: list[str]
    route: str
    duration_seconds: float


@dataclass
class CategorySummary:
    category: str
    total: int
    passed: int

    @property
    def accuracy(self) -> float:
        return self.passed / self.total if self.total else 0.0


@dataclass
class RunSummary:
    results: list[CaseResult]
    total: int
    passed: int
    route_counts: dict[str, int]
    category_summaries: list[CategorySummary]

    @property
    def accuracy(self) -> float:
        return self.passed / self.total if self.total else 0.0

    @property
    def deterministic_route_percentage(self) -> float:
        """Fraction of cases resolved WITHOUT any AI call -- `deterministic` +
        `context` routes (Phase 12 requirement 5). `blocked` is also AI-free but is
        reported separately since it means "declined", not "answered"."""
        n = self.route_counts.get("deterministic", 0) + self.route_counts.get("context", 0)
        return n / self.total if self.total else 0.0


def run_cases(cases: list[BenchmarkCase], connection: duckdb.DuckDBPyConnection, provider: AIProvider | None = None, max_iterations: int = 4) -> RunSummary:
    """Runs every case through ONE shared `Agent` (deterministic-first routing means
    most cases never touch `provider` at all -- `provider=None` is the default and
    correct choice for measuring routing/correctness without ever requiring a live AI
    call, per this phase's "never make live OpenAI responses the benchmark truth")."""
    agent = Agent(connection=connection, provider=provider, max_iterations=max_iterations)
    sessions: dict[str, ConversationSession] = {}
    results: list[CaseResult] = []
    route_counts: dict[str, int] = {}

    for case in cases:
        session = sessions.setdefault(case.session_group, ConversationSession()) if case.session_group else None
        start = time.monotonic()
        response = agent.ask(case.question, session)
        duration = time.monotonic() - start
        problems = case.check(response)
        route_counts[response.route.value] = route_counts.get(response.route.value, 0) + 1
        results.append(CaseResult(
            id=case.id, category=case.category, question=case.question,
            passed=not problems, problems=problems, route=response.route.value, duration_seconds=duration,
        ))

    by_category: dict[str, list[CaseResult]] = {}
    for r in results:
        by_category.setdefault(r.category, []).append(r)
    category_summaries = [
        CategorySummary(category=cat, total=len(rs), passed=sum(1 for r in rs if r.passed))
        for cat, rs in sorted(by_category.items())
    ]

    return RunSummary(
        results=results, total=len(results), passed=sum(1 for r in results if r.passed),
        route_counts=route_counts, category_summaries=category_summaries,
    )
