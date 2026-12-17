"""Phase 13 deterministic parser: natural variations of supported concepts map to the
right AST; unsupported / unexplained questions are declined honestly; follow-up
refinements modify the previous structured query. Plus the AI-parser boundary: an
AI-produced query gets exactly the same validation, never SQL, and AI is never
consulted when it isn't needed."""

import json
from types import SimpleNamespace

import pytest

import detective_db as D
from ipl_intelligence.ai.fake_provider import FakeProvider
from ipl_intelligence.ai.provider import ProviderResponse, ToolCallRequest
from ipl_intelligence.search import ai_parser
from ipl_intelligence.search.model import Checkpoint, ComparisonOp, SearchTarget, SearchWarningCode
from ipl_intelligence.search.parser import detect_unsupported, parse, parse_refinement
from ipl_intelligence.search.service import run_search
from ipl_intelligence.search.validator import validate_query

GTE, GT, LT, EQ, BETWEEN = ComparisonOp.GTE, ComparisonOp.GT, ComparisonOp.LT, ComparisonOp.EQ, ComparisonOp.BETWEEN


def conds(query):
    return [(c.field, c.op, c.value) + ((c.checkpoint.model_dump(exclude_none=True),) if c.checkpoint else ()) for c in query.conditions]


@pytest.mark.parametrize(
    ("question", "target", "expected_conditions", "extra"),
    [
        # the brief's examples ...
        ("find innings with at least 100 runs", SearchTarget.PLAYER_INNINGS, [("runs", GTE, 100)], {"role": "batting"}),
        ("find batters with strike rate above 200 and at least 50 runs", SearchTarget.BATTER, [("strike_rate", GT, 200), ("runs", GTE, 50)], {}),
        ("find successful chases above 180", SearchTarget.MATCH, [("chase_successful", EQ, True), ("target_runs", GT, 180)], {"innings": 2}),
        ("find chases with a partnership rescue", SearchTarget.MATCH, [], {"pattern": "partnership_rescue", "innings": 2}),
        ("find matches where 4 wickets fell before 50", SearchTarget.MATCH, [("wickets", GTE, 4, {"before_score": 50})], {}),
        ("find close finishes after 2020", SearchTarget.MATCH, [], {"pattern": "close_finish", "date_from": "2021-01-01"}),
        ("find death bowlers with economy below 8", SearchTarget.BOWLER, [("economy", LT, 8)], {"phase": "death"}),
        # ... and natural variations of the same concepts
        ("Show me every 180+ successful chase", SearchTarget.MATCH, [("chase_successful", EQ, True), ("target_runs", GTE, 180)], {}),
        ("list successful run chases of 200 or more since 2018", SearchTarget.MATCH, [("chase_successful", EQ, True), ("target_runs", GTE, 200)], {"date_from": "2018-01-01"}),
        ("which chases failed with a target under 140", SearchTarget.MATCH, [("target_runs", LT, 140)], {"innings": 2}),
        ("find failed chases with a target under 140", SearchTarget.MATCH, [("chase_successful", EQ, False), ("target_runs", LT, 140)], {}),
        ("find centuries in 2016", SearchTarget.PLAYER_INNINGS, [("runs", GTE, 100)], {"season": "2016"}),
        ("find fifties by rohit sharma", SearchTarget.PLAYER_INNINGS, [("runs", BETWEEN, 50)], {"player": "rohit sharma"}),
        ("find knocks with 10+ sixes", SearchTarget.PLAYER_INNINGS, [("sixes", GTE, 10)], {}),
        ("find innings with a strike rate of 250+ and at least 20 balls", SearchTarget.PLAYER_INNINGS, [("strike_rate", GTE, 250), ("balls_faced", GTE, 20)], {}),
        ("find spells with 5 or more wickets and an economy under 6", SearchTarget.PLAYER_INNINGS, [("wickets", GTE, 5), ("economy", LT, 6)], {"role": "bowling"}),
        ("find five wicket hauls against mi", SearchTarget.PLAYER_INNINGS, [("wickets", GTE, 5)], {"opponent_team": "mi"}),
        ("find spells conceding less than 15 runs with 3+ wickets", SearchTarget.PLAYER_INNINGS, [("runs_conceded", LT, 15), ("wickets", GTE, 3)], {}),
        ("find bowlers with at least 100 wickets and economy below 7.5", SearchTarget.BOWLER, [("wickets", GTE, 100), ("economy", LT, 7.5)], {}),
        ("find powerplay batters with an average above 35", SearchTarget.BATTER, [("average", GT, 35)], {"phase": "powerplay"}),
        ("find century partnerships for rcb", SearchTarget.PARTNERSHIP, [("runs", GTE, 100)], {"team": "rcb"}),
        ("find partnerships of at least 150", SearchTarget.PARTNERSHIP, [("runs", GTE, 150)], {}),
        ("find 200+ totals in 2016", SearchTarget.TEAM_INNINGS, [("runs", GTE, 200)], {"season": "2016"}),
        ("find teams that lost 4 wickets in the powerplay and won", SearchTarget.TEAM_INNINGS, [("wickets", GTE, 4, {"after_over": 5}), ("result", EQ, "win")], {}),
        ("find innings where the team was 3 down before 30", SearchTarget.TEAM_INNINGS, [("wickets", GTE, 3, {"before_score": 30})], {}),
        ("find successful chases where 3 wickets fell before 50", SearchTarget.MATCH, [("chase_successful", EQ, True), ("wickets", GTE, 3, {"before_score": 50})], {}),
        ("find chases where the required rate crossed 12 and the chasing team won", SearchTarget.MATCH, [("required_run_rate", GTE, 12.0), ("chase_successful", EQ, True)], {}),
        ("find chases that needed 50+ off the last 4 overs and won", SearchTarget.MATCH, [("runs_required", GTE, 50, {"after_over": 15}), ("result", EQ, "win")], {}),
        ("find virat kohli innings where he was below 100 strike rate after 20 balls but finished above 150", SearchTarget.PLAYER_INNINGS,
         [("strike_rate", LT, 100, {"after_balls": 20}), ("strike_rate", GT, 150)], {"player": "virat kohli"}),
        ("find bowlers who dismissed virat kohli 5 or more times", SearchTarget.MATCHUP, [("dismissals", GTE, 5)], {"batter": "virat kohli"}),
        ("find matches at wankhede with a total of 220+", SearchTarget.MATCH, [("runs", GTE, 220)], {"venue": "wankhede"}),
        ("which matches had a late collapse", SearchTarget.MATCH, [], {"pattern": "late_collapse"}),
        ("find matches where a team collapsed but recovered and won", SearchTarget.MATCH, [("result", EQ, "win")], {"pattern": "collapse_and_recovery"}),
        ("find rcb collapses in 2019", SearchTarget.MATCH, [], {"pattern": "collapse", "team": "rcb", "season": "2019"}),
        ("find comeback wins batting second", SearchTarget.MATCH, [], {"pattern": "successful_comeback", "innings": 2}),
        ("find nail-biters between 2018 and 2020", SearchTarget.MATCH, [], {"pattern": "close_finish", "date_from": "2018-01-01", "date_to": "2020-12-31"}),
        ("find low-scoring wins before 2015", SearchTarget.MATCH, [], {"pattern": "low_scoring_win", "date_to": "2014-12-31"}),
        ("find top 5 successful chases sorted by target ascending", SearchTarget.MATCH, [("chase_successful", EQ, True)], {"limit": 5}),
        ("find innings with 40 runs off 15 balls", SearchTarget.PLAYER_INNINGS, [("runs", GTE, 40), ("balls_faced", ComparisonOp.LTE, 15)], {}),
        ("find innings with between 50 and 99 runs off fewer than 25 balls", SearchTarget.PLAYER_INNINGS, [("runs", BETWEEN, 50), ("balls_faced", LT, 25)], {}),
        ("which chases failed with a target under 140", SearchTarget.MATCH, [("chase_successful", EQ, False), ("target_runs", LT, 140)], {}),
    ],
)
def test_parse_supported_phrasings(question, target, expected_conditions, extra):
    query = parse(question)
    assert query is not None, question
    assert query.target == target
    got = conds(query)
    for exp in expected_conditions:
        assert any(g[: len(exp)] == exp or (exp[1] == BETWEEN and g[:2] == exp[:2]) for g in got), (question, got)
    for key, value in extra.items():
        assert getattr(query, key) == value, (question, key, getattr(query, key))
    normalized, issues = validate_query(query)
    assert issues == [], (question, issues)  # everything the parser emits is valid AST


def test_sort_and_limit_are_parsed():
    query = parse("find top 5 successful chases sorted by target ascending")
    assert query.limit == 5 and query.sort.field == "target_runs" and query.sort.direction == "asc"


@pytest.mark.parametrize(
    "question",
    [
        "find matches",  # a bare noun is not a search
        "find matches with good vibes",  # unexplained words -> decline, never guess
        "find innings where he batted beautifully",
        "kohli runs in 2016",  # Phase 6 questions are not swallowed ...
        "show me top 5 run scorers",
        "compare kohli and rohit",
        "Virat Kohli vs Jasprit Bumrah",
        "find batters who hit 5",  # "hit 5" what? too ambiguous to guess
    ],
)
def test_unexplained_questions_are_declined(question):
    assert parse(question) is None


def test_require_command_protects_phase6_routing():
    assert parse("successful 180+ chases") is not None
    assert parse("successful 180+ chases", require_command=True) is None
    assert parse("find successful 180+ chases", require_command=True) is not None


@pytest.mark.parametrize(
    ("question", "fragment"),
    [
        ("find spinners with economy below 7", "bowling-style"),
        ("find left-handed batters with 500 runs", "handedness"),
        ("show a wagon wheel for kohli", "shot-direction"),
        ("matches where win probability dropped below 10%", "win probability"),
        ("who is the most clutch finisher", "subjective"),
        ("find yorkers bowled at the death", "delivery or shot types"),
    ],
)
def test_unsupported_concepts_are_named(question, fragment):
    reason = detect_unsupported(question)
    assert reason is not None and fragment in reason


# ---------------------------------------------------------------------------
# Follow-up refinement (the brief's section G flow)
# ---------------------------------------------------------------------------


def test_follow_up_refinement_chain_modifies_the_same_query():
    q1 = parse("Find successful 180+ chases")
    q2 = parse_refinement("Only after 2020", q1)
    assert q2.date_from == "2021-01-01" and conds(q2) == conds(q1)
    q3 = parse_refinement("Only RCB", q2)
    assert q3.team == "rcb" and q3.date_from == "2021-01-01" and conds(q3) == conds(q1)
    q4 = parse_refinement("Where 3 wickets fell before 50", q3)
    assert q4.team == "rcb" and q4.date_from == "2021-01-01"
    assert conds(q4) == conds(q1) + [("wickets", GTE, 3, {"before_score": 50})]
    assert q4.target == SearchTarget.MATCH and q4.innings == 2


def test_refinement_replaces_a_condition_on_the_same_field():
    q1 = parse("Find successful 180+ chases")
    q2 = parse_refinement("above 200 instead", q1) or parse_refinement("above 200", q1)
    assert ("target_runs", GT, 200) in conds(q2)
    assert ("target_runs", GTE, 180) not in conds(q2)


@pytest.mark.parametrize(
    ("text", "field", "value"),
    [
        ("in 2019", "season", "2019"), ("since 2015", "date_from", "2015-01-01"), ("only csk", "team", "csk"),
        ("against mumbai", "opponent_team", "mi"), ("top 5", "limit", 5), ("remove the team filter", "team", None),
        ("all seasons", "season", None), ("only chases", "innings", 2),
    ],
)
def test_refinement_slots(text, field, value):
    base = parse("find successful 180+ chases for rcb in 2020")
    refined = parse_refinement(text, base)
    assert refined is not None and getattr(refined, field) == value


def test_season_and_date_refinements_replace_each_other():
    base = parse("find successful 180+ chases in 2016")
    after = parse_refinement("only after 2020", base)
    assert after.season is None and after.date_from == "2021-01-01"
    back = parse_refinement("in 2019", after)
    assert back.season == "2019" and back.date_from is None


@pytest.mark.parametrize("text", ["kohli runs in 2016", "who won the 2016 final", "tell me a story about csk", "thanks!"])
def test_non_refinements_are_not_swallowed(text):
    assert parse_refinement(text, parse("find successful 180+ chases")) is None


# ---------------------------------------------------------------------------
# AI parser boundary
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def con():
    connection = D.build(D.ALL_MATCHES)
    yield connection
    connection.close()


def _tool_call(arguments: dict) -> ProviderResponse:
    return ProviderResponse(tool_calls=(ToolCallRequest(id="c1", name="build_cricket_query", arguments=arguments),))


AI_QUESTION = "games where the side batting second got home against a target north of 180"


def test_ai_parser_used_only_when_deterministic_parsing_fails(con):
    provider = FakeProvider([_tool_call({"target": "match", "innings": 2, "conditions": [
        {"field": "chase_successful", "op": "=", "value": True}, {"field": "target_runs", "op": ">", "value": 180}]})])
    r = run_search(question=AI_QUESTION, connection=con, provider=provider)
    assert r.interpretation.source == "ai_assisted" and r.errors == []
    assert [i.match_id for i in r.items] == ["big_even", "spike"]
    assert len(provider.calls) == 1
    system, _messages, tools = provider.calls[0]
    assert "NEVER write SQL" in system and tools[0].name == "build_cricket_query"


def test_deterministic_questions_never_call_the_ai(con):
    provider = FakeProvider([])
    r = run_search(question="Find successful 180+ chases", connection=con, provider=provider)
    assert r.interpretation.source == "deterministic" and provider.calls == []


def test_unsupported_concepts_never_reach_the_ai(con):
    provider = FakeProvider([_tool_call({"target": "bowler"})])
    r = run_search(question="find spinners with economy below 7", connection=con, provider=provider)
    assert provider.calls == [] and r.errors[0].code == SearchWarningCode.UNSUPPORTED_CONDITION


@pytest.mark.parametrize(
    "arguments",
    [
        {"target": "match", "conditions": [{"field": "1=1; DROP TABLE matches", "op": "=", "value": 1}]},
        {"target": "match", "conditions": [{"field": "target_runs", "op": ">", "value": "180 OR 1=1"}]},
        {"target": "match", "pattern": "anything_goes"},
        {"target": "match", "limit": 100000},
        {"target": "match", "phase": "death", "conditions": [{"field": "runs", "op": ">=", "value": 1}]},
    ],
)
def test_ai_output_gets_the_same_validation(con, arguments):
    r = run_search(question=AI_QUESTION, connection=con, provider=FakeProvider([_tool_call(arguments)]))
    assert r.errors and r.result_count == 0
    assert con.execute("SELECT COUNT(*) FROM matches").fetchone()[0] == len(D.ALL_MATCHES)


@pytest.mark.parametrize(
    "response",
    [
        ProviderResponse(text="SELECT * FROM matches WHERE target_runs > 180"),  # prose/SQL instead of a tool call
        ProviderResponse(tool_calls=(ToolCallRequest(id="c1", name="run_sql", arguments={"sql": "SELECT 1"}),)),  # wrong tool
        _tool_call({"target": "not_a_target"}),  # fails the AST's own schema
    ],
)
def test_malformed_ai_output_is_a_clean_error(con, response):
    r = run_search(question=AI_QUESTION, connection=con, provider=FakeProvider([response]))
    assert r.errors[0].code == SearchWarningCode.AI_PARSER_UNAVAILABLE and r.items == []


def test_provider_exception_is_a_clean_error(con):
    class Exploding:
        def complete(self, **_kw):
            raise RuntimeError("network down")

    r = run_search(question=AI_QUESTION, connection=con, provider=Exploding())
    assert r.errors[0].code == SearchWarningCode.AI_PARSER_UNAVAILABLE


def test_no_provider_configured_gives_a_helpful_deterministic_only_error(con):
    r = run_search(question=AI_QUESTION, connection=con, provider=None)
    assert r.errors[0].code == SearchWarningCode.INVALID_QUERY
    assert "AI-assisted parsing is turned off or not configured" in r.errors[0].message


def test_ai_parser_through_the_real_openai_provider_code_path(con, monkeypatch):
    """OpenAI is the default provider: exercise `OpenAIProvider.complete` for real
    (SDK client stubbed, no network) end to end through `run_search`."""
    pytest.importorskip("openai")
    from ipl_intelligence.ai.openai_provider import OpenAIProvider

    provider = OpenAIProvider(api_key="sk-test-not-real", model="test-model")
    captured = {}

    def fake_create(**kwargs):
        captured.update(kwargs)
        args = {"target": "match", "pattern": "close_finish", "team": "kkr"}
        return SimpleNamespace(output=[SimpleNamespace(type="function_call", call_id="c1", name="build_cricket_query", arguments=json.dumps(args))],
                               output_text="", usage=None)

    provider._client = SimpleNamespace(responses=SimpleNamespace(create=fake_create))
    r = run_search(question="which kkr games went right down to the wire", connection=con, provider=provider)
    assert r.interpretation.source == "ai_assisted" and r.errors == []
    assert {"close_runs", "tie"} <= {i.match_id for i in r.items}
    tool = captured["tools"][0]
    assert tool["name"] == "build_cricket_query" and "properties" in tool["parameters"]


def test_ai_parser_schema_is_the_ast():
    schema = ai_parser._tool_schema().parameters
    assert set(schema["properties"]) >= {"target", "conditions", "pattern", "team", "season", "innings"}
    assert "sql" not in json.dumps(schema).lower()


def test_checkpoint_model_round_trips():
    cp = Checkpoint(before_score=50)
    assert Checkpoint.model_validate_json(cp.model_dump_json()) == cp


def test_provider_failure_reason_is_reported_without_secrets(con):
    class QuotaError(Exception):
        body = {"error": {"code": "insufficient_quota", "message": "sk-secret-should-not-leak"}}

    class NoCredits:
        def complete(self, **_kw):
            raise QuotaError("sk-secret-should-not-leak")

    r = run_search(question=AI_QUESTION, connection=con, provider=NoCredits())
    msg = r.errors[0].message
    assert "no credits left (insufficient_quota)" in msg and "sk-secret" not in msg
