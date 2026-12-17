"""Phase 17 research agent against the real IPL dataset. The five brief questions are
run end to end and checked for STRUCTURE and INVARIANTS -- never for a hardcoded
conclusion: every verdict must follow from its evidence, every piece of evidence must
name the tool and plan steps that produced it, headline numbers are re-derived from an
independent call to the same deterministic tools, and counter-evidence is present
wherever a hypothesis is rejected."""

import re
from pathlib import Path

import duckdb
import pytest

from ipl_intelligence.ai.fake_provider import FakeProvider
from ipl_intelligence.ai.provider import ProviderResponse, ToolCallRequest
from ipl_intelligence.research.model import ResearchBudget, Verdict
from ipl_intelligence.research.planner import plan_question
from ipl_intelligence.research.service import run_research
from ipl_intelligence.research.tools import TOOLS, run_tool

DB_PATH = Path("data/processed/ipl.duckdb")
KOHLI = "ba607b88"

pytestmark = pytest.mark.skipif(
    not DB_PATH.exists()
    or not duckdb.connect(str(DB_PATH), read_only=True).execute(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = 'deliveries_resolved'"
    ).fetchone()[0],
    reason="Real processed + analytics-built dataset not present locally.",
)

QUESTIONS = {
    "chase_diagnosis": "Why did CSK struggle in away chases after 2020?",
    "recovery_frequency": "Which teams recovered most often after losing 3 wickets inside the powerplay?",
    "player_phase_change": "Was Kohli's improvement in the death overs actually significant compared with his earlier seasons?",
    "late_collapse": "Find teams that looked strong initially but frequently collapsed late in successful-looking chases.",
    "weakness_candidates": "Which players could have solved Mumbai Indians' middle-over weakness based on Player DNA and similarity?",
}


@pytest.fixture(scope="module")
def con():
    c = duckdb.connect(str(DB_PATH), read_only=True)
    yield c
    c.close()


@pytest.fixture(scope="module")
def reports(con):
    return {study: run_research(q, con, provider=None) for study, q in QUESTIONS.items()}


@pytest.mark.parametrize("study", list(QUESTIONS))
def test_plan_structure(study, reports):
    report, charts = reports[study]
    plan = report.plan
    assert report.status == "complete", report.limitations
    assert plan.study == study and plan.planned_by == "deterministic" and plan.question == QUESTIONS[study]
    assert plan.hypotheses and plan.steps and plan.stopping_conditions
    assert any("Hard limits" in c for c in plan.stopping_conditions)
    for h in plan.hypotheses:
        assert h.statement and h.metric and h.evidence_required
    step_ids = {s.id for s in plan.steps}
    for s in plan.steps:
        assert s.tool in TOOLS and s.status == "done" and s.duration_ms is not None
        assert set(s.depends_on) <= step_ids
    # Budget respected and measured.
    m = report.metrics
    assert m.tool_calls == len(plan.steps) <= plan.budget.max_tool_calls
    assert m.tool_calls_failed == 0 and m.llm_calls == 0 and m.llm_ms == 0 and not m.budget_exhausted
    assert m.total_ms > 0 and m.deterministic_ms == pytest.approx(m.total_ms, abs=1)
    # Charts: every reference resolves to a real spec (no decorative extras).
    assert report.chart_refs and set(report.chart_refs) == set(charts)
    for spec in charts.values():
        assert spec.supported


@pytest.mark.parametrize("study", list(QUESTIONS))
def test_evidence_provenance_and_verdict_consistency(study, reports):
    report, _ = reports[study]
    plan = report.plan
    evidence = {e.id: e for e in report.evidence}
    hyp_ids = {h.id for h in plan.hypotheses}
    done = {s.id for s in plan.steps if s.status == "done"}
    assert evidence
    for e in evidence.values():
        assert e.hypothesis_id in hyp_ids
        assert e.source_tool in TOOLS
        assert e.source_steps and set(e.source_steps) <= done, (e.id, e.source_steps)
        assert e.statement and e.filters
        assert e.direction in ("supports", "contradicts", "context")
        if e.test is not None:
            assert 0 <= e.test.p_value <= 1
            assert e.test.adjusted_p_value is None or e.test.p_value <= e.test.adjusted_p_value + 1e-12
    assert {f.hypothesis_id for f in report.findings} <= hyp_ids
    for f in report.findings:
        refs = f.supporting + f.counter
        assert set(refs) <= set(evidence), f.hypothesis_id
        if f.verdict == Verdict.SUPPORTED:
            assert f.supporting, f.hypothesis_id
        if f.verdict == Verdict.NOT_SUPPORTED:
            assert f.counter, f"{f.hypothesis_id}: a rejected hypothesis must show its counter-evidence"
        if f.verdict != Verdict.INCONCLUSIVE:
            assert refs
    # Synthesis is tagged, and observed statements cite evidence.
    kinds = {s.kind for s in report.synthesis}
    assert "observed" in kinds and "limitation" in kinds | {"limitation" if report.limitations else ""}
    for s in report.synthesis:
        assert set(s.evidence_ids) <= set(evidence)
    assert report.limitations


@pytest.mark.parametrize("study", list(QUESTIONS))
def test_no_causal_or_counterfactual_language(study, reports):
    report, _ = reports[study]
    text = " ".join([report.executive_finding, *(h.statement for h in report.plan.hypotheses), *(f.summary for f in report.findings),
                     *(f.interpretation or "" for f in report.findings), *(e.statement for e in report.evidence), *(s.text for s in report.synthesis
                     if s.kind != "limitation")]).lower()
    text = re.sub(r"(doesn't show they|not what) caused", "", text)  # explicit disclaimers are fine
    assert not re.search(r"\bcaused?\b|\bbecause of\b|\bwould have (won|lost|scored)\b|\bthe reason (was|is)\b|\bturned\b.*\binto\b|\bled to\b", text)
    assert not re.search(r"\d+(\.\d+)?% better\b|win probability|momentum score", text)


def test_chase_premise_matches_an_independent_scan(reports, con):
    report, _ = reports["chase_diagnosis"]
    scope = report.plan.scope
    assert scope.team_label == "Chennai Super Kings" and scope.date_from == "2021-01-01" and scope.date_to is None
    assert any("home" in n.lower() for n in scope.notes)  # "away" can't be derived -- said, not ignored
    mine, _ = run_tool("innings_scan", {"team_ids": scope.team_ids, "date_from": "2021-01-01", "chases_only": True}, con)
    everyone, _ = run_tool("innings_scan", {"date_from": "2021-01-01", "chases_only": True}, con)
    others = [r for r in everyone.data if r["batting_team_id"] not in scope.team_ids]
    h0 = next(e for e in report.evidence if e.hypothesis_id == "H0")
    assert h0.sample == len(mine.data)
    assert h0.value == round(100 * sum(r["result"] == "win" for r in mine.data) / len(mine.data), 2)
    assert h0.comparison_value == round(100 * sum(r["result"] == "win" for r in others) / len(others), 2)
    # The chase study always checks an alternative explanation (harder targets) and
    # a Detective pattern, and investigates one real failed chase.
    assert {"H0", "H7", "H8"} <= {f.hypothesis_id for f in report.findings}
    assert any(s.tool == "match_investigation" for s in report.plan.steps)
    assert any(ex.kind == "match" and ex.match_id for ex in report.examples)


def test_recovery_rates_are_holm_adjusted(reports):
    report, _ = reports["recovery_frequency"]
    assert report.plan.scope.parameters == {"wickets": 3, "phase": "powerplay"}
    team_tests = [e.test for e in report.evidence if e.hypothesis_id == "H1" and e.test is not None]
    assert len(team_tests) >= 2 and all(t.adjusted_p_value is not None for t in team_tests)


def test_player_change_uses_innings_and_league_baseline(reports, con):
    report, charts = reports["player_phase_change"]
    scope = report.plan.scope
    assert scope.player_id == KOHLI and scope.phase == "death"
    split = scope.parameters["split_date"]
    tools_used = {s.tool for s in report.plan.steps}
    assert {"player_season_trend", "player_phase_innings", "league_phase_rate"} <= tools_used
    late, _ = run_tool("player_phase_innings", {"player_id": KOHLI, "phase": "death", "date_from": split}, con)
    h1 = next(e for e in report.evidence if e.hypothesis_id == "H1")
    runs = sum(i.runs for i in late.data)
    balls = sum(i.balls_faced for i in late.data)
    assert h1.value == pytest.approx(round(100 * runs / balls, 2))
    assert any(f.hypothesis_id == "H2" for f in report.findings)  # league-wide shift checked
    assert "research_player_trend" in charts


def test_late_collapse_pattern_and_association(reports):
    report, _ = reports["late_collapse"]
    assert any(s.tool == "detective_scan" and s.arguments.get("pattern") == "late_collapse" for s in report.plan.steps)
    assert {f.hypothesis_id for f in report.findings} >= {"H1", "H2"}


def test_weakness_candidates_are_outside_the_squad(reports, con):
    report, _ = reports["weakness_candidates"]
    scope = report.plan.scope
    assert scope.team_label == "Mumbai Indians" and scope.phase == "middle"
    assert any(s.tool == "similar_stronger" for s in report.plan.steps)
    players = [ex for ex in report.examples if ex.kind == "player"]
    assert players
    squad, _ = run_tool("team_phase_batters", {"team_ids": scope.team_ids, "phase": "middle"}, con)
    squad_ids = {r.player_id for r in squad.data}
    assert not {e.player_id for e in players} & squad_ids
    h2 = next(f for f in report.findings if f.hypothesis_id == "H2")
    assert "can't be established" in (h2.limitation or "")  # no counterfactual claim


# --- planner outcomes and failure behaviour --------------------------------------------

def test_missing_team_needs_input_with_real_suggestions(con):
    outcome = plan_question("Which players could have solved Team X's middle-over weakness based on Player DNA?", con)
    assert outcome.status == "needs_input" and outcome.plan is None
    assert all("Team X" not in s and "middle-over" in s for s in outcome.suggestions)


def test_unrecognized_question_is_unsupported_without_ai(con):
    report, charts = run_research("Tell me something interesting about cricket", con, provider=None)
    assert report.status == "unsupported" and report.plan is None and not charts and report.suggestions
    assert report.metrics.tool_calls == 0 and report.metrics.llm_calls == 0


def test_ai_planner_choice_is_replanned_deterministically(con):
    choose = ProviderResponse(tool_calls=(ToolCallRequest(id="1", name="choose_research_study",
                                                          arguments={"study": "recovery_frequency", "wickets": 4, "phase": "powerplay"}),))
    provider = FakeProvider([choose, ProviderResponse(text="The league-wide recovery rate is described above.")])
    report, _ = run_research("How often do sides bounce back from a terrible start?", con, provider=provider)
    assert report.plan.planned_by == "ai" and report.plan.study == "recovery_frequency"
    assert report.plan.scope.parameters["wickets"] == 4
    assert report.metrics.llm_calls == 2 and report.ai_summary  # no numbers -> kept
    assert all(s.tool in TOOLS for s in report.plan.steps)


def test_ai_planner_invalid_choice_and_failure_degrade(con):
    bad = FakeProvider([ProviderResponse(tool_calls=(ToolCallRequest(id="1", name="choose_research_study", arguments={"study": "run_sql"}),))])
    report, _ = run_research("How often do sides bounce back from a terrible start?", con, provider=bad)
    assert report.status == "unsupported" and report.plan is None and report.metrics.llm_calls == 1

    class Down:
        def complete(self, **kw):
            raise ConnectionError("provider down")

    report, _ = run_research("How often do sides bounce back from a terrible start?", con, provider=Down())
    assert report.status == "unsupported" and "unavailable" in report.executive_finding.lower()
    # A recognized question is unaffected by a dead provider: the summary is just skipped.
    report, _ = run_research(QUESTIONS["recovery_frequency"], con, provider=Down())
    assert report.status == "complete" and report.ai_summary is None and report.findings
    assert any("AI summary was unavailable" in l for l in report.limitations)


def test_ai_summary_with_invented_number_is_withheld(con):
    provider = FakeProvider([ProviderResponse(text="Teams recovered 87.5% of the time, a remarkable 12345 recoveries.")])
    report, _ = run_research(QUESTIONS["recovery_frequency"], con, provider=provider, allow_ai_planning=False)
    assert report.ai_summary is None
    assert any("withheld" in l for l in report.limitations)


def test_slow_ai_summary_is_abandoned_at_the_time_cap(con):
    import time as _t

    class Slow:
        def complete(self, **kw):
            _t.sleep(3)
            return ProviderResponse(text="late")

    started = _t.perf_counter()
    report, _ = run_research(QUESTIONS["recovery_frequency"], con, provider=Slow(), budget=ResearchBudget(max_llm_seconds=0.5))
    assert _t.perf_counter() - started < 2.5
    assert report.status == "complete" and report.ai_summary is None
    assert report.metrics.llm_ms < 1500 and any("AI summary was unavailable" in l for l in report.limitations)


def test_failed_tool_gives_partial_report(con, monkeypatch):
    from ipl_intelligence.research import executor, tools

    def boom(args, c):
        raise RuntimeError("detective offline")

    table = dict(tools.TOOLS)
    table["detective_scan"] = tools.Tool("detective_scan", tools.DetectiveArgs, boom, "x", "y", expensive=True)
    monkeypatch.setattr(executor, "TOOLS", table)
    monkeypatch.setattr(tools, "TOOLS", table)
    report, _ = run_research(QUESTIONS["chase_diagnosis"], con)
    assert report.status == "partial"
    failed = [s for s in report.plan.steps if s.status == "failed"]
    assert failed and all(s.tool == "detective_scan" for s in failed)
    assert report.metrics.tool_calls_failed == len(failed)
    h7 = next(f for f in report.findings if f.hypothesis_id == "H7")
    assert h7.verdict == Verdict.INCONCLUSIVE
    assert any("detective" in l.lower() or "S4" in l for l in report.limitations)
    assert report.findings[0].verdict != Verdict.INCONCLUSIVE  # the rest still ran


def test_tight_budget_skips_steps_honestly(con):
    report, _ = run_research(QUESTIONS["chase_diagnosis"], con, budget=ResearchBudget(max_tool_calls=2))
    assert report.status == "partial" and report.metrics.budget_exhausted and report.metrics.tool_calls <= 2
    assert all(f.verdict == Verdict.INCONCLUSIVE for f in report.findings if f.hypothesis_id in {"H1", "H7"})


def test_small_sample_is_inconclusive(con):
    report, _ = run_research("Why did Kochi Tuskers Kerala struggle in chases in 2011?", con)
    if report.plan is None:
        pytest.skip("team label not resolvable in this dataset build")
    assert all(f.verdict == Verdict.INCONCLUSIVE for f in report.findings)
    assert "below" in report.executive_finding


def test_innings_profiles_match_the_scorecard(con):
    """The phase lines the research agent reads (search.patterns.InningsProfile) must add
    up to the innings totals computed independently from the rules-derived deliveries,
    and batters' runs must match a known real innings (V Kohli 113 in match 980999, a
    rain-reduced 15-over match -- which is also why innings_scan excludes it)."""
    from ipl_intelligence.search.patterns import get_match_facts

    facts = get_match_facts(["980999"], con)["980999"]
    totals = {i: (r, w, b) for i, r, w, b in con.execute(
        "SELECT innings_number, SUM(total_runs), SUM(team_wickets_this_delivery), SUM(CASE WHEN is_legal_delivery THEN 1 ELSE 0 END) "
        "FROM deliveries_enriched WHERE match_id = '980999' AND NOT is_super_over GROUP BY innings_number").fetchall()}
    assert {p.innings_number for p in facts.innings} == set(totals) == {1, 2}
    for p in facts.innings:
        runs, wickets, balls = totals[p.innings_number]
        assert sum(line.runs for line in p.phases.values()) == runs == p.runs
        assert sum(line.wickets for line in p.phases.values()) == wickets
        assert sum(line.legal_balls for line in p.phases.values()) == balls
        assert p.is_chase == (p.innings_number == 2)
    first = next(p for p in facts.innings if p.innings_number == 1)
    assert (KOHLI, "V Kohli", 113) in first.batter_runs
    chase = next(p for p in facts.innings if p.innings_number == 2)
    assert chase.target is not None and chase.target > 0  # a reduced match carries its own (revised) target
