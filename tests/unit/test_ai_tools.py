"""Unit tests for `ipl_intelligence.ai.tools`/`execution` -- the curated tool set and
its execution path. Every tool call goes through `execute_tool`, which validates
arguments with the tool's Pydantic model and then routes through the exact same
`query_engine.pipeline.execute_query` Phase 5/6 already use -- these tests exercise
that against `synthetic_analytics_db` (players "Player One"/"Player Two"/"Bowler One",
teams "Home"/"Away", venue "Test Venue") and `resolution_db` (for ambiguity).
"""

from ipl_intelligence.ai.execution import execute_tool
from ipl_intelligence.ai.tools import TOOLS, tool_schemas
from ipl_intelligence.query_engine.model import QueryErrorCode, QueryStatus


def test_every_registered_intent_has_a_tool():
    from ipl_intelligence.query_engine.registry import OPERATIONS

    assert set(TOOLS) == {
        "player_stats", "player_vs_team", "player_at_venue", "matchup", "matchup_discovery",
        "compare_players", "leaderboard", "record_search",
    }
    assert len(OPERATIONS) == len(TOOLS)


def test_tool_schemas_are_valid_json_schema_shaped():
    schemas = tool_schemas()
    assert len(schemas) == len(TOOLS)
    for schema in schemas:
        assert schema.name in TOOLS
        assert schema.description
        assert schema.parameters.get("type") == "object"
        assert "properties" in schema.parameters


def test_unknown_tool_name_is_a_clean_error(synthetic_analytics_db):
    result = execute_tool("not_a_real_tool", {}, synthetic_analytics_db)
    assert result.ok is False
    assert result.argument_error is not None
    assert result.query_result is None


def test_invalid_arguments_never_reach_phase5(synthetic_analytics_db):
    result = execute_tool("player_stats", {"stat_type": "batting"}, synthetic_analytics_db)  # missing required "player"
    assert result.ok is False
    assert result.argument_error is not None
    assert result.query_result is None


def test_player_stats_tool_success(synthetic_analytics_db):
    result = execute_tool("player_stats", {"player": "Player One", "stat_type": "batting"}, synthetic_analytics_db)
    assert result.ok is True
    assert result.query_result.status == QueryStatus.SUCCESS
    assert result.query_result.data.display_name == "Player One"


def test_matchup_tool_success(synthetic_analytics_db):
    result = execute_tool("matchup", {"batter": "Player One", "bowler": "Bowler One"}, synthetic_analytics_db)
    assert result.ok is True
    assert result.query_result.data.batter_display_name == "Player One"
    assert result.query_result.data.bowler_display_name == "Bowler One"


def test_player_vs_team_tool_success(synthetic_analytics_db):
    result = execute_tool(
        "player_vs_team", {"player": "Player One", "opponent_team": "Away", "stat_type": "batting"}, synthetic_analytics_db
    )
    assert result.ok is True
    assert result.query_result.status == QueryStatus.SUCCESS


def test_player_at_venue_tool_success(synthetic_analytics_db):
    result = execute_tool(
        "player_at_venue", {"player": "Player One", "venue": "Test Venue", "stat_type": "batting"}, synthetic_analytics_db
    )
    assert result.ok is True
    assert result.query_result.status == QueryStatus.SUCCESS


def test_compare_players_tool_success(synthetic_analytics_db):
    result = execute_tool(
        "compare_players", {"players": ["Player One", "Player Two"], "stat_type": "batting"}, synthetic_analytics_db
    )
    assert result.ok is True
    assert len(result.query_result.data) == 2


def test_leaderboard_tool_success(synthetic_analytics_db):
    result = execute_tool(
        "leaderboard", {"stat_type": "batting", "metric": "runs", "limit": 5}, synthetic_analytics_db
    )
    assert result.ok is True
    assert isinstance(result.query_result.data, list)


def test_matchup_discovery_tool_success(synthetic_analytics_db):
    result = execute_tool(
        "matchup_discovery",
        {"player": "Player One", "discovery_role": "batter", "metric": "dismissals"},
        synthetic_analytics_db,
    )
    assert result.ok is True
    assert isinstance(result.query_result.data, list)


def test_record_search_tool_zero_results_is_still_ok(synthetic_analytics_db):
    result = execute_tool(
        "record_search",
        {"search_target": "batting_innings", "min_runs": 100000},
        synthetic_analytics_db,
    )
    assert result.ok is True
    assert result.query_result.status == QueryStatus.SUCCESS
    assert result.query_result.data == []


def test_tool_surfaces_entity_ambiguity_as_evidence_not_a_crash(resolution_db):
    result = execute_tool("player_stats", {"player": "Kohli", "stat_type": "batting"}, resolution_db)
    assert result.ok is False
    assert result.argument_error is None
    assert result.query_result.status == QueryStatus.ERROR
    assert result.query_result.error.code == QueryErrorCode.AMBIGUOUS_PLAYER
    assert len(result.query_result.error.candidates) == 2
