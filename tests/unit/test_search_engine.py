"""Phase 13 Universal Search engine: AST validation, the condition registry, safe
execution, temporal/state checkpoints, scope semantics and Detective composition --
against the synthetic matches in tests/unit/detective_db.py. Expected answers are
computed by a tiny independent reference over the raw ball scripts, not by the code
under test."""

import pytest

import detective_db as D
from ipl_intelligence.search import executor, temporal
from ipl_intelligence.search.model import Checkpoint, ComparisonOp, Condition, CricketQuery, LogicalOp, SearchTarget, SearchWarningCode, SortSpec
from ipl_intelligence.search.registry import CONDITION_REGISTRY, describe_capabilities, resolve_field_name
from ipl_intelligence.search.service import run_search
from ipl_intelligence.search.validator import validate_query


@pytest.fixture(scope="module")
def con():
    connection = D.build(D.ALL_MATCHES)
    yield connection
    connection.close()


# ---------------------------------------------------------------------------
# Independent reference over the scripts
# ---------------------------------------------------------------------------


def _states(overs):
    """[(over, score_after, wickets_after)] straight from the script."""
    out, score, wickets = [], 0, 0
    for o, over in enumerate(overs):
        for ch in over:
            score += 0 if ch == "W" else int(ch)
            wickets += ch == "W"
            out.append((o, score, wickets))
    return out


def _ref_wickets_before(overs, score):
    wickets = 0
    for _o, s, w in _states(overs):
        if s >= score:
            return wickets
        wickets = w
    return wickets


def _total(overs):
    st = _states(overs)
    return st[-1][1], st[-1][2]


def _match(mid):
    return next(m for m in D.ALL_MATCHES if m.match_id == mid)


def _ids(response):
    return [i.match_id for i in response.items]


def q(**kw) -> CricketQuery:
    return CricketQuery(**kw)


# ---------------------------------------------------------------------------
# Registry + validator
# ---------------------------------------------------------------------------


def test_registry_aliases_and_capabilities():
    assert resolve_field_name("target") == "target_runs"
    assert resolve_field_name("RRR") == "required_run_rate"
    assert resolve_field_name("drop table matches") is None
    caps = describe_capabilities()
    names = {c["name"] for c in caps["conditions"]}
    assert names == set(CONDITION_REGISTRY)
    assert "overs_display" not in names  # reserved, never advertised


@pytest.mark.parametrize(
    ("query", "code", "fragment"),
    [
        (q(target=SearchTarget.MATCH, conditions=[Condition(field="1; DROP TABLE matches", op=ComparisonOp.EQ, value=1)]), SearchWarningCode.UNSUPPORTED_CONDITION, "not a supported"),
        (q(target=SearchTarget.MATCH, conditions=[Condition(field="economy", op=ComparisonOp.LT, value=8)]), SearchWarningCode.UNSUPPORTED_CONDITION, "does not apply"),
        (q(target=SearchTarget.MATCH, conditions=[Condition(field="target_runs", op=ComparisonOp.GTE, value="180; --")]), SearchWarningCode.INVALID_QUERY, "needs a int"),
        (q(target=SearchTarget.MATCH, conditions=[Condition(field="chase_successful", op=ComparisonOp.GT, value=True)]), SearchWarningCode.INVALID_QUERY, "Operator"),
        (q(target=SearchTarget.MATCH, conditions=[Condition(field="runs", op=ComparisonOp.BETWEEN, value=200, value2=150)]), SearchWarningCode.INVALID_QUERY, "reversed"),
        (q(target=SearchTarget.MATCH, conditions=[Condition(field="runs", op=ComparisonOp.BETWEEN, value=150)]), SearchWarningCode.INVALID_QUERY, "upper bound"),
        (q(target=SearchTarget.MATCH, conditions=[Condition(field="result", op=ComparisonOp.EQ, value="victory")]), SearchWarningCode.INVALID_QUERY, "result must be"),
        (q(target=SearchTarget.MATCH, conditions=[Condition(field="runs_required", op=ComparisonOp.GTE, value=50)]), SearchWarningCode.INVALID_QUERY, "needs a checkpoint"),
        (q(target=SearchTarget.MATCH, conditions=[Condition(field="runs", op=ComparisonOp.GTE, value=50, checkpoint=Checkpoint(after_balls=20))]), SearchWarningCode.UNSUPPORTED_CONDITION, "balls faced"),
        (q(target=SearchTarget.MATCH, conditions=[Condition(field="runs", op=ComparisonOp.GTE, value=50, checkpoint=Checkpoint(before_score=50))]), SearchWarningCode.UNSUPPORTED_CONDITION, "only applies to wickets"),
        (q(target=SearchTarget.MATCH, conditions=[Condition(field="wickets", op=ComparisonOp.GTE, value=3, checkpoint=Checkpoint(after_over=25))]), SearchWarningCode.INVALID_QUERY, "out of range"),
        (q(target=SearchTarget.MATCH, conditions=[Condition(field="wickets", op=ComparisonOp.GTE, value=3, checkpoint=Checkpoint(after_over=5, before_score=50))]), SearchWarningCode.INVALID_QUERY, "exactly one"),
        (q(target=SearchTarget.PLAYER_INNINGS, role="batting", conditions=[Condition(field="strike_rate", op=ComparisonOp.LT, value=100, checkpoint=Checkpoint(after_over=5))]), SearchWarningCode.UNSUPPORTED_CONDITION, "after N balls"),
        (q(target=SearchTarget.MATCH, pattern="not_a_pattern"), SearchWarningCode.UNSUPPORTED_CONDITION, "not a known Detective pattern"),
        (q(target=SearchTarget.BATTER, pattern="collapse"), SearchWarningCode.INVALID_QUERY, "can't be combined"),
        (q(target=SearchTarget.MATCH, pattern="collapse", pattern_thresholds={"collapse_min_wickets": 99}), SearchWarningCode.INVALID_QUERY, "pattern_thresholds"),
        (q(target=SearchTarget.MATCH, pattern="collapse", pattern_thresholds={"secret_knob": 1}), SearchWarningCode.INVALID_QUERY, "pattern_thresholds"),
        (q(target=SearchTarget.MATCH, pattern_thresholds={"collapse_min_wickets": 5}), SearchWarningCode.INVALID_QUERY, "need a Detective pattern"),
        (q(target=SearchTarget.MATCH, phase="death", conditions=[Condition(field="runs", op=ComparisonOp.GTE, value=1)]), SearchWarningCode.UNSUPPORTED_CONDITION, "phase filter"),
        (q(target=SearchTarget.MATCH, player="kohli", conditions=[Condition(field="runs", op=ComparisonOp.GTE, value=1)]), SearchWarningCode.UNSUPPORTED_CONDITION, "player filter"),
        (q(target=SearchTarget.BATTER, innings=2), SearchWarningCode.UNSUPPORTED_CONDITION, "innings filter"),
        (q(target=SearchTarget.MATCH, innings=3), SearchWarningCode.INVALID_QUERY, "innings must be"),
        (q(target=SearchTarget.PLAYER_INNINGS, role="keeping"), SearchWarningCode.INVALID_QUERY, "role must be"),
        (q(target=SearchTarget.MATCH, date_from="2020"), SearchWarningCode.INVALID_QUERY, "YYYY-MM-DD"),
        (q(target=SearchTarget.MATCH, limit=1000), SearchWarningCode.INVALID_QUERY, "limit"),
        (q(target=SearchTarget.MATCH, sort=SortSpec(field="economy")), SearchWarningCode.INVALID_QUERY, "Cannot sort"),
        (q(target=SearchTarget.MATCH, sort=SortSpec(field="runs", direction="sideways")), SearchWarningCode.INVALID_QUERY, "direction"),
        (q(target=SearchTarget.MATCH, team="x" * 101), SearchWarningCode.INVALID_QUERY, "characters"),
        (q(target=SearchTarget.MATCH, conditions=[Condition(field="runs", op=ComparisonOp.GTE, value=1)] * 9), SearchWarningCode.QUERY_TOO_COMPLEX, "Too many conditions"),
    ],
)
def test_validator_rejects_with_a_structured_reason(query, code, fragment):
    normalized, issues = validate_query(query)
    assert normalized is None
    assert any(i.code == code and fragment in i.message for i in issues), issues


def test_validator_normalizes_aliases_role_and_sort():
    normalized, issues = validate_query(q(
        target=SearchTarget.PLAYER_INNINGS, conditions=[Condition(field="Economy", op=ComparisonOp.LT, value=6)],
        sort=SortSpec(field="ECONOMY", direction="ASC"),
    ))
    assert issues == []
    assert normalized.conditions[0].field == "economy"
    assert normalized.role == "bowling"  # inferred from a bowling-only field
    assert normalized.sort == SortSpec(field="economy", direction="asc")


def test_invalid_query_never_reaches_the_executor(con, monkeypatch):
    def boom(*_a, **_k):
        raise AssertionError("executor must not run for an invalid query")

    monkeypatch.setattr(executor, "execute", boom)
    response = run_search(query=q(target=SearchTarget.MATCH, conditions=[Condition(field="1=1 OR", op=ComparisonOp.EQ, value=1)]), connection=con)
    assert response.errors and response.result_count == 0


# ---------------------------------------------------------------------------
# Temporal primitives
# ---------------------------------------------------------------------------


def test_wickets_before_score_semantics():
    B = temporal.BallState
    balls = [B(0, 10, 0), B(0, 20, 1), B(1, 49, 2), B(1, 50, 3), B(2, 60, 3)]
    # the wicket on the very ball that reached 50 fell AT 50, not before it
    assert temporal.wickets_before_score(balls, 50) == 2
    # never reached -> every wicket fell before it
    assert temporal.wickets_before_score(balls, 100) == 3
    assert temporal.wickets_before_score(balls, 5) == 0


def test_state_after_over_for_an_innings_that_ended_earlier():
    B = temporal.BallState
    balls = [B(0, 6, 0), B(1, 12, 1)]
    assert temporal.score_after_over(balls, 0) == 6
    assert temporal.score_after_over(balls, 15) == 12  # final state
    assert temporal.wickets_after_over(balls, 15) == 1
    ev = temporal.evaluate_checkpoint_field("runs_required", Checkpoint(after_over=0), balls, target_runs=20)
    assert ev == 14


def test_batter_checkpoint_not_reached_is_none_not_zero():
    series = [(1, 4, 400.0), (2, 4, 200.0), (3, 10, 333.3)]
    assert temporal.value_at_checkpoint(series, 2) == (2, 4, 200.0)
    assert temporal.value_at_checkpoint(series, 20) is None  # only faced 3 balls
    assert temporal.evaluate_checkpoint_field("strike_rate", Checkpoint(after_balls=20), [], batter_series=series) is None


def test_batched_ball_states_match_the_scripts(con):
    states = temporal.innings_ball_states([("cr", 1), ("late", 1)], con)
    assert [(s.over_number, s.score_after, s.wickets_after) for s in states[("cr", 1)]] == _states(D.MATCH_CR.innings[0].overs)
    assert len(states[("late", 1)]) == 120


def test_batched_batter_progressions(con):
    series = temporal.batter_progressions([("cr", 1, "csk_b1")], con)[("cr", 1, "csk_b1")]
    # csk_b1 faced overs 0-4 (40 runs off 30) then 2 more balls ("11") before being out on the 3rd
    assert series[29] == (30, 40, pytest.approx(133.33, abs=0.01))
    assert series[-1][0] == 33 and series[-1][1] == 42


# ---------------------------------------------------------------------------
# Match / innings execution
# ---------------------------------------------------------------------------


def _successful_chases(min_target=0):
    out = []
    for m in D.ALL_MATCHES:
        if len(m.innings) > 1 and m.innings[1].target_runs is not None:
            runs, _ = _total(m.innings[1].overs)
            if runs >= m.innings[1].target_runs and m.innings[1].target_runs >= min_target:
                out.append(m.match_id)
    return out


def test_successful_chases_match_reference(con):
    r = run_search(query=q(target=SearchTarget.MATCH, innings=2, conditions=[Condition(field="chase_successful", op=ComparisonOp.EQ, value=True)]), connection=con)
    assert sorted(_ids(r)) == sorted(_successful_chases())
    assert r.total_count == len(_successful_chases())


def test_successful_180_plus_chases_sorted_by_target(con):
    r = run_search(question="Find successful 180+ chases", connection=con)
    assert _ids(r) == ["big_even", "spike"]  # targets 231, 181
    assert r.items[0].why_matched == ["successful chase", "chase target ≥ 180 (actual: 231)"]
    assert r.interpretation.sort_described == "target runs, highest first"  # words, not "target_runs desc"


def test_wickets_before_score_checkpoint_matches_reference(con):
    r = run_search(question="find matches where 4 wickets fell before 50", connection=con)
    expected = {
        m.match_id for m in D.ALL_MATCHES
        if any(_ref_wickets_before(inn.overs, 50) >= 4 for inn in m.innings)
    }
    assert set(_ids(r)) == expected and expected  # non-empty: cr/co/near qualify
    item = next(i for i in r.items if i.match_id == "cr")
    assert "wickets before reaching 50 ≥ 4 (actual: 4)" in item.why_matched


def test_checkpoint_is_evaluated_on_every_innings_not_one_prechosen_row(con):
    """cr's collapse is in innings 1; innings 2 (a chase) doesn't qualify. The
    pre-completion executor checked only the chase row and missed this match."""
    r = run_search(query=q(target=SearchTarget.MATCH, conditions=[Condition(field="wickets", op=ComparisonOp.GTE, value=4, checkpoint=Checkpoint(before_score=50))]), connection=con)
    item = next(i for i in r.items if i.match_id == "cr")
    assert item.innings_number == 1


def test_runs_required_checkpoint(con):
    # after 16 overs (index 15): spike 144 scored vs target 181 -> needed 37;
    # big_even 192 vs 231 -> needed 39. A bound of exactly 38 separates them.
    r = run_search(query=q(target=SearchTarget.MATCH, innings=2, conditions=[
        Condition(field="runs_required", op=ComparisonOp.BETWEEN, value=37, value2=38, checkpoint=Checkpoint(after_over=15)),
        Condition(field="chase_successful", op=ComparisonOp.EQ, value=True),
    ]), connection=con)
    assert _ids(r) == ["spike"]
    assert "runs required after 16 overs between 37 and 38 (actual: 37)" in r.items[0].why_matched


def test_runs_required_reference(con):
    r = run_search(query=q(target=SearchTarget.MATCH, innings=2, conditions=[
        Condition(field="runs_required", op=ComparisonOp.GTE, value=30, checkpoint=Checkpoint(after_over=15)),
    ]), connection=con)
    expected = set()
    for m in D.ALL_MATCHES:
        if len(m.innings) > 1 and m.innings[1].target_runs is not None:
            st = [s for s in _states(m.innings[1].overs) if s[0] <= 15]
            if st and m.innings[1].target_runs - st[-1][1] >= 30:
                expected.add(m.match_id)
    assert set(_ids(r)) == expected


def test_team_scope_uses_the_teams_batting_innings_and_rename_group(con):
    r = run_search(query=q(target=SearchTarget.TEAM_INNINGS, team="rcb", conditions=[Condition(field="runs", op=ComparisonOp.GTE, value=100)]), connection=con)
    assert sorted(_ids(r)) == ["late", "slow"]  # Bangalore (2023) + Bengaluru (2024)
    assert "Royal Challengers Bangalore / Royal Challengers Bengaluru" in " ".join(r.interpretation.conditions_described)


def test_genuinely_different_franchises_stay_ambiguous(con):
    r = run_search(query=q(target=SearchTarget.MATCH, team="dc", conditions=[Condition(field="runs", op=ComparisonOp.GTE, value=1)]), connection=con)
    assert r.errors and r.errors[0].code == SearchWarningCode.AMBIGUOUS_ENTITY
    assert "Deccan Chargers" in r.errors[0].message and "Delhi Capitals" in r.errors[0].message


def test_result_is_relative_to_the_batting_side(con):
    r = run_search(query=q(target=SearchTarget.TEAM_INNINGS, team="csk", limit=100, conditions=[Condition(field="result", op=ComparisonOp.EQ, value="win")]), connection=con)
    expected = {m.match_id for m in D.ALL_MATCHES if m.winner == D.CSK}
    assert set(_ids(r)) == expected


def test_or_logic(con):
    r = run_search(query=q(target=SearchTarget.TEAM_INNINGS, logic=LogicalOp.OR, limit=100, conditions=[
        Condition(field="runs", op=ComparisonOp.GTE, value=246), Condition(field="wickets", op=ComparisonOp.GTE, value=7),
    ]), connection=con)
    keys = {(i.match_id, i.innings_number) for i in r.items}
    assert keys == {("spike", 2), ("big_even", 1), ("near", 1)}  # 246/1, 252/0, 131/7


def test_season_normalization_and_unknown_season(con):
    ok = run_search(query=q(target=SearchTarget.MATCH, season="2025", conditions=[Condition(field="runs", op=ComparisonOp.GTE, value=1)]), connection=con)
    assert ok.total_count == sum(1 for m in D.ALL_MATCHES if m.season == "2025")
    bad = run_search(query=q(target=SearchTarget.MATCH, season="1999", conditions=[Condition(field="runs", op=ComparisonOp.GTE, value=1)]), connection=con)
    assert bad.errors and "Unknown season" in bad.errors[0].message


def test_truncation_is_reported_with_total_count(con):
    r = run_search(query=q(target=SearchTarget.TEAM_INNINGS, limit=3, conditions=[Condition(field="runs", op=ComparisonOp.GTE, value=0)]), connection=con)
    assert r.result_count == 3 and r.total_count == sum(len(m.innings) for m in D.ALL_MATCHES)
    assert any(w.code == SearchWarningCode.TRUNCATED for w in r.warnings)


def test_no_results_is_a_warning_not_an_error(con):
    r = run_search(query=q(target=SearchTarget.MATCH, conditions=[Condition(field="runs", op=ComparisonOp.GTE, value=999)]), connection=con)
    assert r.errors == [] and r.result_count == 0 and r.warnings[0].code == SearchWarningCode.NO_RESULTS


def test_hostile_entity_text_is_just_an_unresolved_name(con):
    r = run_search(query=q(target=SearchTarget.MATCH, team="x'); DROP TABLE matches; --", conditions=[Condition(field="runs", op=ComparisonOp.GTE, value=1)]), connection=con)
    assert r.errors and r.errors[0].code == SearchWarningCode.AMBIGUOUS_ENTITY
    assert con.execute("SELECT COUNT(*) FROM matches").fetchone()[0] == len(D.ALL_MATCHES)


# ---------------------------------------------------------------------------
# Detective composition
# ---------------------------------------------------------------------------


def test_pattern_composes_with_conditions_team_and_innings(con):
    base = dict(target=SearchTarget.MATCH, pattern="collapse")
    assert sorted(_ids(run_search(query=q(**base), connection=con))) == ["co", "cr", "late"]
    won = run_search(query=q(**base, conditions=[Condition(field="result", op=ComparisonOp.EQ, value="win")]), connection=con)
    assert sorted(_ids(won)) == ["cr", "late"]  # co's collapsing side (MI) lost
    assert _ids(run_search(query=q(**base, team="csk"), connection=con)) == ["cr"]  # the side that collapsed
    assert _ids(run_search(query=q(**base, innings=2), connection=con)) == []


def test_close_finish_team_filter_means_played_in(con):
    r = run_search(query=q(target=SearchTarget.MATCH, pattern="close_finish", team="kkr", limit=100), connection=con)
    assert {"close_runs", "tie"} <= set(_ids(r))


def test_pattern_thresholds_in_the_query(con):
    r = run_search(query=q(target=SearchTarget.MATCH, pattern="collapse", pattern_thresholds={"collapse_max_runs": 26}), connection=con)
    assert "near" in _ids(r)
    assert any("collapse_max_runs = 26" in c for c in r.interpretation.conditions_described)


def test_detective_evidence_interval_matches_chart_band(con):
    r = run_search(query=q(target=SearchTarget.MATCH, pattern="collapse", team="csk"), connection=con)
    item = r.items[0]
    ev = r.evidence[item.evidence_ids[0]]
    assert ev["over_range"] == [5, 6]
    spec = r.visualizations[ev["visualization_ref"]]
    band = next(a for a in spec["annotations"] if a.get("x_end") is not None)
    # score chart x = legal balls: over 5 starts after ball 30, over 6 ends at ball 42
    assert (band["x"], band["x_end"]) == (30, 42) == tuple(ev["highlight_range"])
    assert item.timeline and item.why_matched and item.result == "won"


def test_chase_pressure_chart_band_is_in_overs(con):
    r = run_search(query=q(target=SearchTarget.MATCH, pattern="chase_pressure_spike", team="kkr", innings=2), connection=con)
    item = next(i for i in r.items if i.match_id == "spike")
    ev = r.evidence[item.evidence_ids[0]]
    spec = r.visualizations[ev["visualization_ref"]]
    assert spec["spec_type"] == "chase_pressure"
    assert tuple(ev["highlight_range"]) == (15.0, 16.0)


def test_partnerships_from_cached_facts_match_reconstruction(con):
    r = run_search(query=q(target=SearchTarget.PARTNERSHIP, team="csk", innings=1, limit=100, conditions=[Condition(field="runs", op=ComparisonOp.GTE, value=100)]), connection=con)
    got = {(i.match_id, i.metrics[0].value) for i in r.items}
    assert ("cr", 120) in got  # the 5th-wicket rescue stand, 48 -> 168
    assert all(i.innings_number == 1 for i in r.items)
