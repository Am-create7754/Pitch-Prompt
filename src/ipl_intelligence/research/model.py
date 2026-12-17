"""Phase 17 research contracts: the plan the agent commits to, the evidence it
collects (with provenance), the verdict per hypothesis and the final report. Every
number in a report comes from a tool result -- these models only carry values,
provenance and wording (docs/RESEARCH_AGENT.md)."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class ResearchBudget(BaseModel):
    """Hard limits for one investigation -- execution stops at whichever is hit first,
    and every step past it is marked `skipped_budget` in the report."""

    max_tool_calls: int = Field(16, ge=1, le=40)
    max_seconds: float = Field(60.0, gt=0, le=300)
    max_uncached_matches: int = Field(1500, ge=0)
    """Matches whose match-level facts may be rebuilt (the expensive operation); the
    API warms the whole dataset at startup, so this is normally 0 in practice."""
    max_llm_calls: int = Field(2, ge=0, le=4)
    max_llm_seconds: float = Field(8.0, gt=0, le=60)
    """Wall-time cap on each (optional) AI call: a slow or overloaded provider can't
    hold up a report that is already complete without it."""


class Scope(BaseModel):
    """What the question is about, resolved to dataset ids."""

    team_ids: list[str] = Field(default_factory=list)
    team_label: str | None = None
    player_id: str | None = None
    player_label: str | None = None
    phase: str | None = None
    date_from: str | None = None
    date_to: str | None = None
    period_label: str = "all IPL seasons"
    parameters: dict = Field(default_factory=dict)
    """Study-specific settings, e.g. {"wickets": 3} or {"split_date": "2021-01-01"}."""
    notes: list[str] = Field(default_factory=list)
    """Parts of the question the data can't address (e.g. home/away), stated up front."""


class Hypothesis(BaseModel):
    id: str
    statement: str
    """A testable claim, e.g. "Their powerplay scoring rate in chases was lower than other teams'"."""
    metric: str
    evidence_required: list[str]
    counter_checks: list[str]
    """What would weaken or contradict the claim -- checked, not only the support."""
    tools: list[str]


class PlanStep(BaseModel):
    id: str
    tool: str
    arguments: dict
    purpose: str
    hypotheses: list[str] = Field(default_factory=list)
    depends_on: list[str] = Field(default_factory=list)
    expensive: bool = False
    status: str = "planned"
    """planned | done | failed | skipped_budget | skipped_dependency"""
    duration_ms: float | None = None
    error: str | None = None
    output_summary: str | None = None


class ResearchPlan(BaseModel):
    question: str
    study: str
    """Which research design was chosen (e.g. "chase_diagnosis")."""
    study_label: str
    planned_by: str
    """"deterministic" or "ai" (the AI may only choose among the same studies)."""
    scope: Scope
    hypotheses: list[Hypothesis]
    steps: list[PlanStep]
    budget: ResearchBudget
    stopping_conditions: list[str]


class Test(BaseModel):
    name: str
    statistic: float | None = None
    p_value: float | None = None
    adjusted_p_value: float | None = None
    """Holm-adjusted across the study's hypotheses of the same kind."""


class Evidence(BaseModel):
    id: str
    hypothesis_id: str | None
    direction: str
    """"supports" | "contradicts" | "context" -- relative to its hypothesis."""
    statement: str
    """What was measured, in words, with the numbers."""
    metric: str
    value: float | None = None
    comparison_label: str | None = None
    comparison_value: float | None = None
    unit: str = ""
    sample: int | None = None
    sample_unit: str = ""
    filters: dict = Field(default_factory=dict)
    source_tool: str
    source_steps: list[str] = Field(default_factory=list)
    entities: list[str] = Field(default_factory=list)
    test: Test | None = None


class Verdict(str, Enum):
    SUPPORTED = "supported"
    MIXED = "mixed"
    NOT_SUPPORTED = "not_supported"
    INCONCLUSIVE = "inconclusive"


class HypothesisFinding(BaseModel):
    hypothesis_id: str
    statement: str
    verdict: Verdict
    summary: str
    supporting: list[str] = Field(default_factory=list)
    """Evidence ids."""
    counter: list[str] = Field(default_factory=list)
    interpretation: str | None = None
    limitation: str | None = None


class Statement(BaseModel):
    kind: str
    """"observed" | "interpretation" | "limitation"."""
    text: str
    evidence_ids: list[str] = Field(default_factory=list)


class Example(BaseModel):
    kind: str
    """"match" | "player" | "team"."""
    title: str
    detail: str
    match_id: str | None = None
    player_id: str | None = None
    team_id: str | None = None


class ResearchMetrics(BaseModel):
    total_ms: float
    tool_calls: int
    tool_calls_failed: int
    expensive_operations: int
    matches_rebuilt: int
    llm_calls: int
    deterministic_ms: float
    llm_ms: float
    budget_exhausted: bool


class ResearchReport(BaseModel):
    question: str
    status: str
    """"complete" | "partial" (budget/tool failure) | "needs_input" | "unsupported"."""
    executive_finding: str
    plan: ResearchPlan | None
    findings: list[HypothesisFinding] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    synthesis: list[Statement] = Field(default_factory=list)
    examples: list[Example] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    chart_refs: list[str] = Field(default_factory=list)
    """Keys into the response's `visualizations`, in reading order."""
    ai_summary: str | None = None
    """Optional AI-written paragraph over the findings above -- only kept when every
    number in it is present in the evidence (grounding check); never the source."""
    suggestions: list[str] = Field(default_factory=list)
    """For needs_input / unsupported: questions the agent can research."""
    metrics: ResearchMetrics | None = None
