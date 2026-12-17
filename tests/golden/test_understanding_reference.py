"""Query understanding against the real dataset: deliberately indirect / messy cricket
questions must end in exactly one of
    A) an answer from the best grounded reading (HIGH, or MEDIUM with the reading shown),
    B) a clarification with 2-3 grounded "Did you mean" options (LOW), or
    C) a clear explanation of why the dataset can't answer it (UNCLEAR / unavailable),
never a fabricated statistic. See docs/QUERY_ENGINE_SPEC.md "Query understanding and
clarification"."""

from pathlib import Path

import duckdb
import pytest

from ipl_intelligence.ai.agent import Agent
from ipl_intelligence.ai.fake_provider import FakeProvider
from ipl_intelligence.ai.model import Route
from ipl_intelligence.ai.provider import ProviderResponse
from ipl_intelligence.ai.session import ConversationSession
from ipl_intelligence.nlu.model import ParseStatus
from ipl_intelligence.nlu.rules import parse
from ipl_intelligence.query_engine.model import QueryIntent, QueryStatus
from ipl_intelligence.query_engine.pipeline import build_canonical_query
from ipl_intelligence.understanding.interpret import understand
from ipl_intelligence.understanding.model import Confidence

DB_PATH = Path("data/processed/ipl.duckdb")

pytestmark = pytest.mark.skipif(
    not DB_PATH.exists()
    or not duckdb.connect(str(DB_PATH), read_only=True).execute(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = 'deliveries_resolved'"
    ).fetchone()[0],
    reason="Real processed + analytics-built dataset not present locally.",
)


@pytest.fixture(scope="module")
def con():
    connection = duckdb.connect(str(DB_PATH), read_only=True)
    yield connection
    connection.close()


# ---------------------------------------------------------------------------
# A) answered from the best grounded reading
# ---------------------------------------------------------------------------

ANSWERED = [
    # (question, confidence, intent, expected query fields)
    ("who bowls best in the end overs", "medium", QueryIntent.LEADERBOARD, {"metric": "economy", "phase": "death", "stat_type": "bowling"}),
    ("which bowler gave away the fewest runs per over at the death", "medium", QueryIntent.LEADERBOARD, {"metric": "economy", "phase": "death"}),
    ("most economical bowlers in the death overs", "high", QueryIntent.LEADERBOARD, {"metric": "economy", "phase": "death"}),
    ("who has hit the most maximums", "high", QueryIntent.LEADERBOARD, {"metric": "sixes", "stat_type": "batting"}),
    ("most tons in ipl", "high", QueryIntent.LEADERBOARD, {"metric": "hundreds"}),
    ("who has taken the most scalps", "high", QueryIntent.LEADERBOARD, {"metric": "wickets", "stat_type": "bowling"}),
    ("top run getters 2016", "high", QueryIntent.LEADERBOARD, {"metric": "runs", "season": "2016"}),
    ("who scored the most runs in the first six overs", "high", QueryIntent.LEADERBOARD, {"metric": "runs", "phase": "powerplay"}),
    ("most expensive bowlers", "medium", QueryIntent.LEADERBOARD, {"metric": "economy", "stat_type": "bowling"}),
    ("how did bumrah do", "medium", QueryIntent.PLAYER_STATS, {"player": "JJ Bumrah", "stat_type": "bowling"}),
    ("how has jasprit bumrah been in the last few overs", "medium", QueryIntent.PLAYER_STATS, {"player": "JJ Bumrah", "phase": "death", "stat_type": "bowling"}),
    ("kohli strike rate in the end overs", "medium", QueryIntent.PLAYER_STATS, {"player": "V Kohli", "phase": "death", "stat_type": "batting"}),
    ("rohit sharma numbers", "medium", QueryIntent.PLAYER_STATS, {"player": "RG Sharma"}),
    ("dhoni finishing record", "medium", QueryIntent.PLAYER_STATS, {"player": "MS Dhoni", "phase": "death", "stat_type": "batting"}),
    ("tell me about dhoni", "high", QueryIntent.PLAYER_STATS, {"player": "MS Dhoni"}),
]


@pytest.mark.parametrize("question,confidence,intent,fields", ANSWERED)
def test_messy_question_is_answered_from_a_grounded_reading(con, question, confidence, intent, fields):
    agent = Agent(connection=con, provider=None, max_iterations=4)
    response = agent.ask(question, ConversationSession())
    assert response.route == Route.DETERMINISTIC, response.answer
    result = response.tools_executed[-1].query_result
    assert result.status == QueryStatus.SUCCESS
    assert result.canonical_query.intent == intent
    query = result.canonical_query
    for name, value in fields.items():
        if name == "player":
            assert result.data.display_name == value
        elif name == "stat_type":
            assert query.stat_type.value == value
        else:
            assert getattr(query, name) == value
    interp = response.interpretation
    assert interp is not None and interp.confidence.value == confidence
    if confidence == "medium":
        # The reading is shown, with every approximation spelled out.
        assert interp.canonical_question and interp.assumptions


def test_most_expensive_ranks_by_economy_highest_first(con):
    response = Agent(connection=con, provider=None, max_iterations=4).ask("most expensive bowlers")
    rows = response.tools_executed[-1].query_result.data
    assert rows[0].economy >= rows[-1].economy


# ---------------------------------------------------------------------------
# B) several grounded readings -> "Did you mean", nothing executed
# ---------------------------------------------------------------------------

CLARIFIED = [
    ("best batters", ["most runs", "highest batting strike rate", "highest batting average"]),
    ("most boundaries", ["most fours", "most sixes"]),
    ("best finishers", ["most runs in the death overs", "highest batting strike rate in the death overs"]),
    ("sharma stats", None),
]


@pytest.mark.parametrize("question,options", CLARIFIED)
def test_ambiguous_question_offers_grounded_options(con, question, options):
    response = Agent(connection=con, provider=None, max_iterations=4).ask(question)
    assert response.route == Route.CLARIFY
    assert response.tools_executed == []
    interp = response.interpretation
    assert interp.confidence == Confidence.LOW
    assert 2 <= len(interp.options) <= 3
    if options is not None:
        assert [o.question for o in interp.options] == options


def test_an_unmatched_second_name_is_asked_about_not_dropped(con):
    response = Agent(connection=con, provider=None, max_iterations=4).ask("how does rohit fare against narine")
    assert response.route == Route.CLARIFY
    assert "rohit" in response.interpretation.needed and "RG Sharma" in response.interpretation.needed


# ---------------------------------------------------------------------------
# C) the dataset can't answer it -> said plainly, never AI, never a number
# ---------------------------------------------------------------------------

UNANSWERABLE = [
    ("fastest ball bowled in ipl", "Ball speed"),
    ("best spinners in the powerplay", "Bowling style"),
    ("kohli's wagon wheel", "Shot direction"),
    ("best bowlers in 2030", "no IPL season 2030"),
    ("who won the most matches", "Team results"),
]


@pytest.mark.parametrize("question,reason", UNANSWERABLE)
def test_underivable_question_is_explained(con, question, reason):
    provider = FakeProvider(script=[ProviderResponse(text="should never be reached")])
    response = Agent(connection=con, provider=provider, max_iterations=4).ask(question)
    assert response.route == Route.CLARIFY
    assert response.tools_executed == []
    assert provider.calls == []
    assert any(reason in u for u in response.interpretation.unavailable)


def test_unavailable_dimension_still_offers_the_nearest_grounded_reading(con):
    interp = understand("best spinners in the powerplay", con).interpretation
    assert "best economy in the powerplay" in [o.question for o in interp.options]


# ---------------------------------------------------------------------------
# Invariants
# ---------------------------------------------------------------------------


def _reading(question, con):
    """What the agent would execute for `question` without the understanding layer's
    help (a confident Phase 6 parse), else the understanding layer's reading."""
    parsed = parse(question, con)
    if parsed.status == ParseStatus.PARSED and parsed.matched_rule != "player_stats_fallback" and parsed.query is not None:
        return parsed.query, Confidence.HIGH
    u = understand(question, con)
    return (u.frame.query if u.frame else None), u.interpretation.confidence


def _options_and_canonicals(con):
    questions = [q for q, *_ in ANSWERED] + [q for q, _ in CLARIFIED] + ["best spinners in the powerplay"]
    out = []
    for q in questions:
        interp = understand(q, con).interpretation
        out += [o.question for o in interp.options]
        if interp.canonical_question:
            out.append(interp.canonical_question)
    return sorted(set(out))


def test_every_offered_question_is_itself_understood_with_high_confidence(con):
    """Choosing an option (or re-asking the canonical question) re-enters the normal
    deterministic pipeline and lands on exactly that reading -- no loop, no guess."""
    for question in _options_and_canonicals(con):
        query, confidence = _reading(question, con)
        assert confidence == Confidence.HIGH, question
        if query is not None:
            canonical, error = build_canonical_query(query, con)
            assert error is None, (question, error)


def test_option_round_trip_matches_the_offered_reading(con):
    for question in ["best economy in the death overs", "most sixes in 2016", "JJ Bumrah bowling stats in the death overs"]:
        understood = understand(question, con)
        parsed, _ = _reading(question, con)
        a, _ = build_canonical_query(parsed, con)
        if understood.frame is not None:
            b, _ = build_canonical_query(understood.frame.query, con)
            assert a == b


def test_pronoun_follow_up_uses_the_previous_player(con):
    agent = Agent(connection=con, provider=None, max_iterations=4)
    session = ConversationSession()
    agent.ask("V Kohli batting stats", session)
    response = agent.ask("how did he do in 2016", session)
    assert response.route == Route.DETERMINISTIC
    assert response.tools_executed[-1].query_result.data.display_name == "V Kohli"
    assert response.tools_executed[-1].query_result.canonical_query.season == "2016"
    assert any("previous question" in a for a in response.interpretation.assumptions)


def test_role_words_are_slots_not_part_of_the_name(con):
    for question, intent, stat_type in [
        ("compare JJ Bumrah and B Kumar bowling", QueryIntent.COMPARE_PLAYERS, "bowling"),
        ("JJ Bumrah bowling vs Mumbai Indians", QueryIntent.PLAYER_VS_TEAM, "bowling"),
    ]:
        parsed = parse(question, con)
        assert parsed.status == ParseStatus.PARSED and parsed.query.intent == intent
        assert parsed.query.stat_type.value == stat_type
        canonical, error = build_canonical_query(parsed.query, con)
        assert error is None


def test_trailing_head_to_head_is_not_read_as_a_surname(con):
    response = Agent(connection=con, provider=None, max_iterations=4).ask("kohli vs bumrah head to head")
    data = response.tools_executed[-1].query_result.data
    assert data.batter_display_name == "V Kohli" and data.bowler_display_name == "JJ Bumrah"
