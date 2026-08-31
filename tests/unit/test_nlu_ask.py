"""Unit tests for `ipl_intelligence.nlu.ask.ask` -- verifies parse and execution stay
correctly wired together (a non-PARSED parse never reaches `execute_query`; a PARSED
one does) without needing the real dataset. Uses `resolution_db`, so only
`QueryResult.error` paths (entity resolution/validation) are exercised here -- actual
analytics execution against real data is covered by
tests/golden/test_nlu_reference.py.
"""

from ipl_intelligence.nlu.ask import ask
from ipl_intelligence.nlu.model import ParseStatus
from ipl_intelligence.query_engine.model import QueryErrorCode, QueryStatus


def test_ask_unsupported_never_executes(resolution_db):
    result = ask("Who is the most clutch IPL player ever?", connection=resolution_db)
    assert result.parse.status == ParseStatus.UNSUPPORTED
    assert result.result is None


def test_ask_malformed_never_executes(resolution_db):
    result = ask("####", connection=resolution_db)
    assert result.parse.status == ParseStatus.MALFORMED
    assert result.result is None


def test_ask_ambiguous_intent_never_executes(resolution_db):
    result = ask("MS Dhoni vs Zzznotarealname", connection=resolution_db)
    assert result.parse.status == ParseStatus.AMBIGUOUS_INTENT
    assert result.result is None


def test_ask_parsed_runs_phase5_and_surfaces_entity_ambiguity(resolution_db):
    """"Kohli" alone is a real ambiguous surname in `resolution_db` (p1/p2) -- `ask`
    must parse it successfully (Phase 6's job) and then surface Phase 5's own
    AMBIGUOUS_PLAYER error via `result.result`, not collapse the two layers."""
    result = ask("Kohli stats", connection=resolution_db)
    assert result.parse.status == ParseStatus.PARSED
    assert result.result is not None
    assert result.result.status == QueryStatus.ERROR
    assert result.result.error.code == QueryErrorCode.AMBIGUOUS_PLAYER
