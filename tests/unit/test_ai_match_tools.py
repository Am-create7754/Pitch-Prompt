"""Unit tests for `ai.match_tools` -- the Phase 8 match-intelligence tool set."""

from ipl_intelligence.ai.match_tools import MATCH_TOOL_NAMES, execute_match_tool, match_tool_schemas


def test_match_tool_names_match_schema_keys():
    schemas = match_tool_schemas()
    assert {s.name for s in schemas} == MATCH_TOOL_NAMES
    assert MATCH_TOOL_NAMES == {"inspect_match", "get_match_turning_points", "get_match_partnerships", "get_chase_analysis"}


def test_inspect_match_success(match_intelligence_db):
    result = execute_match_tool("inspect_match", {"match_id": "mi1"}, match_intelligence_db)
    assert result.ok is True
    assert result.match_intelligence_result.match_id == "mi1"


def test_inspect_match_unknown_match(match_intelligence_db):
    result = execute_match_tool("inspect_match", {"match_id": "does-not-exist"}, match_intelligence_db)
    assert result.ok is False
    assert result.argument_error is not None
    assert result.match_intelligence_result is None


def test_get_match_turning_points(match_intelligence_db):
    result = execute_match_tool("get_match_turning_points", {"match_id": "mi1"}, match_intelligence_db)
    assert result.ok is True
    assert isinstance(result.match_intelligence_result, list)


def test_get_match_partnerships_filtered_by_innings(match_intelligence_db):
    result = execute_match_tool("get_match_partnerships", {"match_id": "mi1", "innings_number": 1}, match_intelligence_db)
    assert result.ok is True
    assert all(p.innings_number == 1 for p in result.match_intelligence_result)
    assert len(result.match_intelligence_result) == 3


def test_get_chase_analysis(match_intelligence_db):
    result = execute_match_tool("get_chase_analysis", {"match_id": "mi1"}, match_intelligence_db)
    assert result.ok is True
    assert len(result.match_intelligence_result) == 4


def test_unknown_tool_name(match_intelligence_db):
    result = execute_match_tool("not_a_real_tool", {"match_id": "mi1"}, match_intelligence_db)
    assert result.ok is False
    assert result.argument_error is not None


def test_invalid_arguments(match_intelligence_db):
    result = execute_match_tool("inspect_match", {}, match_intelligence_db)  # missing required match_id
    assert result.ok is False
    assert result.argument_error is not None
