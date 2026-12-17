"""Golden/reference validation for Phase 7 (`ipl_intelligence.ai.agent.Agent`)
against the real local dataset -- the 12 required real-data scenarios from this
phase's brief, run through the full agent (not just `query_engine`/`nlu` directly),
proving the agent layer doesn't alter any statistical result. Same skip-if-absent
pattern as every other golden test file.

No real API key is required or used here (per this phase's explicit "if a real AI key
is unavailable, run deterministic cases normally and AI cases with the fake provider"
allowance) -- the one genuinely multi-step question is driven by a scripted
`FakeProvider` whose tool calls still hit the real dataset through the real
`execute_tool` path, so its numbers are exactly as real and verified as every
deterministic-route example.
"""

from pathlib import Path

import duckdb
import pytest

from ipl_intelligence.ai.agent import Agent
from ipl_intelligence.ai.fake_provider import FakeProvider
from ipl_intelligence.ai.model import Route
from ipl_intelligence.ai.provider import ProviderResponse, ToolCallRequest
from ipl_intelligence.ai.session import ConversationSession
from ipl_intelligence.query_engine.model import QueryErrorCode, QueryStatus

DB_PATH = Path("data/processed/ipl.duckdb")

pytestmark = pytest.mark.skipif(
    not DB_PATH.exists()
    or not duckdb.connect(str(DB_PATH), read_only=True).execute(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = 'deliveries_resolved'"
    ).fetchone()[0],
    reason="Real processed + analytics-built dataset not present locally -- run "
    "`python -m ipl_intelligence.ingestion --download`, `python -m ipl_intelligence.rules`, "
    "then `python -m ipl_intelligence.analytics build` first.",
)


@pytest.fixture(scope="module")
def con():
    connection = duckdb.connect(str(DB_PATH), read_only=True)
    yield connection
    connection.close()


# 1. simple player stats
def test_simple_player_stats(con):
    agent = Agent(connection=con, provider=None, max_iterations=4)
    response = agent.ask("Virat Kohli career stats")
    assert response.route == Route.DETERMINISTIC
    result = response.tools_executed[0].query_result
    assert result.data.runs == 9336


# 2. matchup
def test_matchup(con):
    agent = Agent(connection=con, provider=None, max_iterations=4)
    response = agent.ask("Virat Kohli vs Rabada")
    result = response.tools_executed[0].query_result
    assert result.data.runs == 124
    assert result.data.balls == 69


# 3. matchup + phase
def test_matchup_plus_phase(con):
    agent = Agent(connection=con, provider=None, max_iterations=4)
    response = agent.ask("Virat Kohli vs Rabada in death overs")
    result = response.tools_executed[0].query_result
    assert result.data.matches == 1
    assert result.data.dismissals == 1


# 4. player comparison
def test_player_comparison(con):
    agent = Agent(connection=con, provider=None, max_iterations=4)
    response = agent.ask("compare Virat Kohli and RG Sharma")
    result = response.tools_executed[0].query_result
    assert [row.player_id for row in result.data] == ["ba607b88", "740742ef"]
    assert result.data[0].runs == 9336
    assert result.data[1].runs == 7329


# 5. qualified leaderboard
def test_qualified_leaderboard(con):
    agent = Agent(connection=con, provider=None, max_iterations=4)
    response = agent.ask("best death bowler by economy minimum 120 balls")
    result = response.tools_executed[0].query_result
    assert result.data[0].display_name == "SP Narine"
    assert result.data[0].meets_qualification is True


# 6. record search
def test_record_search(con):
    agent = Agent(connection=con, provider=None, max_iterations=4)
    response = agent.ask("Virat Kohli innings above 100")
    result = response.tools_executed[0].query_result
    assert all(row.runs >= 100 for row in result.data)
    assert any(row.season_raw == "2016" and row.runs == 113 for row in result.data)


# 7. Hinglish question
def test_hinglish(con):
    agent = Agent(connection=con, provider=None, max_iterations=4)
    response = agent.ask("RG Sharma ne 2016 me kitne runs banaye?")
    result = response.tools_executed[0].query_result
    assert result.data.runs == 489


# 8. follow-up question
def test_followup_question(con):
    agent = Agent(connection=con, provider=None, max_iterations=4)
    session = ConversationSession()
    first = agent.ask("Virat Kohli vs Rabada", session)
    assert first.route == Route.DETERMINISTIC
    second = agent.ask("what about at the death?", session)
    assert second.route == Route.CONTEXT
    result = second.tools_executed[0].query_result
    assert result.data.matches == 1
    assert result.data.dismissals == 1
    assert result.data.batter_display_name == "V Kohli"
    assert result.data.bowler_display_name == "K Rabada"


# 9. ambiguous entity -- "Kohli" is T Kohli or V Kohli. V Kohli has by far the most
# appearances, so he is used AND the choice is stated (MEDIUM), with T Kohli offered
# -- never a silent pick (docs/DECISIONS.md "Query understanding and clarification").
def test_ambiguous_entity(con):
    agent = Agent(connection=con, provider=None, max_iterations=4)
    response = agent.ask("Kohli vs Rabada")
    assert response.route == Route.DETERMINISTIC
    result = response.tools_executed[0].query_result
    assert result.status == QueryStatus.SUCCESS
    assert result.data.batter_display_name == "V Kohli"
    interp = response.interpretation
    assert interp.confidence.value == "medium"
    assert any("T Kohli" in a and "V Kohli" in a for a in interp.assumptions)
    assert any("T Kohli" in o.question for o in interp.options)


# 9b. ambiguous entity with no dominant candidate -- asks, executes nothing.
def test_ambiguous_entity_without_a_dominant_candidate_asks(con):
    agent = Agent(connection=con, provider=None, max_iterations=4)
    response = agent.ask("Sharma vs Rabada")
    assert response.route == Route.CLARIFY
    assert response.tools_executed == []
    assert len(response.interpretation.options) >= 2
    assert all("Sharma" in o.question for o in response.interpretation.options)


# 10. impossible record
def test_impossible_record(con):
    agent = Agent(connection=con, provider=None, max_iterations=4)
    response = agent.ask("Virat Kohli innings above 5000")
    result = response.tools_executed[0].query_result
    assert result.status == QueryStatus.SUCCESS
    assert result.data == []
    assert "No matching records" in response.answer


# 11. unsupported concept
def test_unsupported_concept(con):
    agent = Agent(connection=con, provider=None, max_iterations=4)
    response = agent.ask("Who is the most clutch IPL player ever?")
    assert response.route == Route.BLOCKED
    assert response.tools_executed == []
    assert "clutch" in response.answer


# 12. one genuinely multi-step analytical question, via a scripted FakeProvider
# whose tool calls still hit the real dataset (no live API key needed or used).
def test_multi_step_analytical_question(con):
    script = [
        ProviderResponse(
            tool_calls=(
                ToolCallRequest(
                    id="1", name="matchup_discovery",
                    arguments={"player": "RG Sharma", "discovery_role": "batter", "metric": "dismissals", "limit": 3},
                ),
            )
        ),
        ProviderResponse(
            text="Based on the matchup_discovery tool, SP Narine has dismissed RG Sharma the most (8 times "
            "across 22 matches), ahead of A Mishra (7 times) and R Vinay Kumar (6 times)."
        ),
    ]
    agent = Agent(connection=con, provider=FakeProvider(script), max_iterations=4)
    response = agent.ask("Which bowler has been RG Sharma's biggest headache in the IPL?")
    assert response.route == Route.AI
    assert response.iterations == 2
    tool_result = response.tools_executed[0]
    assert tool_result.ok is True
    assert tool_result.query_result.data[0].bowler_display_name == "SP Narine"
    assert tool_result.query_result.data[0].dismissals == 8
    assert "SP Narine" in response.answer
    assert response.warnings == []  # every number in the answer traces to the tool result


# 12. A paraphrase the fixed-phrase parser never knew is now grounded deterministically
# ("troubled" = dismissed) -- no AI call, even with a provider configured.
def test_paraphrased_dismissal_question_is_answered_without_ai(con):
    provider = FakeProvider(script=[ProviderResponse(text="should never be reached")])
    agent = Agent(connection=con, provider=provider, max_iterations=4)
    response = agent.ask("Who has troubled RG Sharma the most in IPL?")
    assert response.route == Route.DETERMINISTIC
    assert provider.calls == []
    assert response.tools_executed[0].query_result.data[0].bowler_display_name == "SP Narine"
