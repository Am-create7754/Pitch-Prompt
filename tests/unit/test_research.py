"""Phase 17 research agent -- the parts that need no dataset: statistics helpers, the
tool allowlist and argument validation, the executor's budget/dependency rules, the
period parser and the database-free `detect` pre-check. Real-data behaviour (plans,
evidence, verdicts, AI fallback) is in tests/golden/test_research_reference.py."""

import math

import pytest

from ipl_intelligence.research import stats
from ipl_intelligence.research.executor import ExecutionState, run_steps
from ipl_intelligence.research.model import PlanStep, ResearchBudget
from ipl_intelligence.research.planner import detect, parse_period
from ipl_intelligence.research.tools import TOOLS, ToolError, ToolOutput, run_tool


# --- statistics -------------------------------------------------------------------

def test_two_proportion_known_value():
    # 60/100 vs 40/100: pooled p = 0.5, se = sqrt(0.25 * 0.02) = 0.0707..., z = 2.828
    z, p = stats.two_proportion(60, 100, 40, 100)
    assert z == pytest.approx(2.8284, abs=1e-3)
    assert p == pytest.approx(0.00468, abs=1e-4)
    assert stats.two_proportion(0, 0, 3, 10) == (0.0, 1.0)


def test_binomial_two_sided_known_values():
    # Fair coin, 0 heads in 5 tosses: two-sided = 2 / 32.
    assert stats.binomial_two_sided(0, 5, 0.5) == pytest.approx(0.0625)
    assert stats.binomial_two_sided(5, 10, 0.5) == pytest.approx(1.0)
    assert stats.binomial_two_sided(3, 0, 0.5) == 1.0


def test_wilson_interval_contains_estimate():
    lo, hi = stats.wilson(8, 20)
    assert lo < 0.4 < hi
    assert (lo, hi) == pytest.approx((0.2188, 0.6134), abs=1e-3)


def test_holm_adjustment():
    assert stats.holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    assert stats.holm([0.5, 0.9]) == pytest.approx([1.0, 1.0])


def test_permutation_tests_are_deterministic_and_sensible():
    a, b = [10, 12, 11, 13, 12, 11] * 3, [5, 6, 5, 7, 6, 5] * 3
    diff, p = stats.permutation_mean_diff(a, b)
    assert diff == pytest.approx(sum(a) / len(a) - sum(b) / len(b))
    assert p < 0.01 and stats.permutation_mean_diff(a, b) == (diff, p)  # fixed seed
    _, p_same = stats.permutation_mean_diff(a, a)
    assert p_same > 0.9
    ra, rb, d, p2 = stats.permutation_ratio_diff([30, 40], [20, 20], [10, 10], [20, 20])
    assert (ra, rb, d) == pytest.approx((175.0, 50.0, 125.0))
    assert 0 < p2 <= 1
    assert math.isnan(stats.permutation_mean_diff([], [1.0])[0])


def test_p_text():
    assert stats.p_text(0.0001) == "p < 0.001"
    assert stats.p_text(0.1234) == "p = 0.123"
    assert stats.fmt_p(None) == "—"


# --- tools --------------------------------------------------------------------------

def test_tool_allowlist_has_no_sql_surface():
    assert set(TOOLS) == {"innings_scan", "phase_profiles", "detective_scan", "player_phase_innings", "player_season_trend",
                          "league_phase_rate", "team_phase_batters", "similar_stronger", "match_investigation"}
    for tool in TOOLS.values():
        fields = set(tool.args.model_fields)
        assert not fields & {"sql", "query", "table", "column", "expression"}, tool.name
        assert tool.source and tool.description


def test_unknown_tool_and_invalid_arguments_raise_tool_error():
    with pytest.raises(ToolError, match="Unknown tool"):
        run_tool("run_sql", {"sql": "SELECT 1"}, None)
    with pytest.raises(ToolError, match="Invalid arguments"):
        run_tool("detective_scan", {"pattern": "anything", "match_ids": []}, None)
    with pytest.raises(ToolError, match="Invalid arguments"):
        run_tool("innings_scan", {"date_from": "2020; DROP TABLE matches"}, None)


def test_wrapped_exception_becomes_tool_error(monkeypatch):
    from ipl_intelligence.research import tools

    def boom(args, con):
        raise RuntimeError("database gone")

    monkeypatch.setitem(tools.TOOLS, "innings_scan", tools.Tool("innings_scan", tools.InningsScanArgs, boom, "x", "y"))
    with pytest.raises(ToolError, match="innings_scan failed: RuntimeError"):
        run_tool("innings_scan", {}, None)


# --- executor -----------------------------------------------------------------------

@pytest.fixture
def fake_tools(monkeypatch):
    from ipl_intelligence.research import executor, tools

    calls = []

    def fake(args, con):
        calls.append(args)
        return ToolOutput([{"match_id": "m1"}, {"match_id": "m1"}, {"match_id": "m2"}], "3 rows")

    def broken(args, con):
        raise RuntimeError("nope")

    fake_table = dict(tools.TOOLS)
    fake_table["innings_scan"] = tools.Tool("innings_scan", tools.InningsScanArgs, fake, "x", "y")
    fake_table["team_phase_batters"] = tools.Tool("team_phase_batters", tools.TeamBattersArgs, broken, "x", "y")
    fake_table["phase_profiles"] = tools.Tool("phase_profiles", tools.MatchIdsArgs, fake, "x", "y")  # cheap here
    monkeypatch.setattr(tools, "TOOLS", fake_table)
    monkeypatch.setattr(executor, "TOOLS", fake_table)
    return calls


def _s(sid, tool, args=None, deps=()):
    return PlanStep(id=sid, tool=tool, arguments=args or {}, purpose=sid, hypotheses=[], depends_on=list(deps))


def test_executor_enforces_tool_call_budget(fake_tools):
    steps = [_s(f"S{i}", "innings_scan") for i in range(1, 5)]
    state = ExecutionState(budget=ResearchBudget(max_tool_calls=2))
    run_steps(steps, state, None)
    assert [s.status for s in steps] == ["done", "done", "skipped_budget", "skipped_budget"]
    assert state.tool_calls == 2 and state.exhausted and len(fake_tools) == 2


def test_executor_enforces_time_budget(fake_tools):
    steps = [_s("S1", "innings_scan")]
    state = ExecutionState(budget=ResearchBudget(max_seconds=0.5))
    state.started -= 5
    run_steps(steps, state, None)
    assert steps[0].status == "skipped_budget" and not fake_tools


def test_executor_resolves_references_and_skips_failed_dependencies(fake_tools):
    steps = [
        _s("S1", "innings_scan"),
        _s("S2", "phase_profiles", {"match_ids": {"$match_ids": "S1"}}, deps=["S1"]),
        _s("S3", "team_phase_batters", {"team_ids": ["t"], "phase": "middle"}),
        _s("S4", "phase_profiles", {"match_ids": {"$match_ids": "S3"}}, deps=["S3"]),
    ]
    state = ExecutionState(budget=ResearchBudget())
    run_steps(steps, state, None)
    assert [s.status for s in steps] == ["done", "done", "failed", "skipped_dependency"]
    assert fake_tools[1].match_ids == ["m1", "m2"]  # de-duplicated, order kept
    assert "RuntimeError" in steps[2].error and steps[3].error == "needs S3"
    assert state.failed == 1 and state.tool_calls == 3
    assert steps[0].duration_ms is not None and steps[0].output_summary == "3 rows"


def test_executor_enforces_match_rebuild_budget(monkeypatch):
    from ipl_intelligence.research import executor
    import ipl_intelligence.search.patterns as patterns

    monkeypatch.setattr(patterns, "uncached_match_count", lambda ids, con, *a, **k: len(ids))
    steps = [_s("S1", "phase_profiles", {"match_ids": [str(i) for i in range(20)]})]
    state = ExecutionState(budget=ResearchBudget(max_uncached_matches=5))
    run_steps(steps, state, None)
    assert steps[0].status == "skipped_budget" and "would rebuild 20 matches" in steps[0].error
    assert state.tool_calls == 0 and executor  # nothing was run


# --- planner (database-free parts) ---------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("after 2020", ("2021-01-01", None, "after 2020", "2021-01-01")),
    ("since 2020", ("2020-01-01", None, "since 2020", "2020-01-01")),
    ("before 2024", (None, "2023-12-31", "before 2024", None)),
    ("between 2019 and 2022", ("2019-01-01", "2022-12-31", "2019–2022", None)),
    ("from 2022 to 2019", ("2019-01-01", "2022-12-31", "2019–2022", None)),
    ("in 2016", ("2016-01-01", "2016-12-31", "2016", None)),
    ("ever", (None, None, "all IPL seasons", None)),
])
def test_parse_period(text, expected):
    assert parse_period(f"How did CSK chase {text}?") == expected


@pytest.mark.parametrize("question, expected", [
    ("Why did CSK struggle in away chases after 2020?", True),
    ("Which teams recovered most often after losing 3 wickets inside the powerplay?", True),
    ("Was Kohli's improvement in the death overs actually significant compared with his earlier seasons?", True),
    ("Find teams that looked strong initially but frequently collapsed late in successful-looking chases.", True),
    ("Which players could have solved Team X's middle-over weakness based on Player DNA and similarity?", True),
    ("Kohli strike rate in 2016", False),
    ("Find successful 180+ chases", False),
    ("why did RCB lose match 980999", False),
    ("Compare Kohli and Rohit", False),
    ("Find matches with a late collapse", False),
    ("Tell me an interesting analytical story about how the chase in match mi1 succeeded", False),
    ("Why did RCB struggle in the chase on 2019-04-21?", False),
    ("Why do Mumbai Indians struggle chasing?", True),
])
def test_detect(question, expected):
    assert detect(question) is expected
