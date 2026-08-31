"""The one public entry point for Phase 6: `ask(question) -> AskResult`.

`text -> parse (rules.py) -> Phase 5 resolution/validation/execution (query_engine.
pipeline.execute_query) -> structured response`. Deliberately returns a structured
`AskResult`, not a narrated string -- narration is Phase 7+'s job (see
docs/AI_BOUNDARIES.md); this is "the deterministic MVP interface before Claude is
added" per this phase's brief.
"""

from __future__ import annotations

import duckdb

from ipl_intelligence.analytics.db import connect
from ipl_intelligence.nlu.model import AskResult, ParseStatus
from ipl_intelligence.nlu.rules import parse
from ipl_intelligence.query_engine.pipeline import execute_query


def ask(question: str, connection: duckdb.DuckDBPyConnection | None = None) -> AskResult:
    """Parse `question` and, if parsing succeeded, execute it through the existing
    Phase 5 pipeline unchanged. Parsing and execution stay separable (`parse`/
    `execute_query` are each independently callable) so tests can exercise either
    stage alone -- see tests/unit/test_nlu_rules.py vs.
    tests/golden/test_nlu_reference.py."""

    def _run(con: duckdb.DuckDBPyConnection) -> AskResult:
        parsed = parse(question, con)
        if parsed.status != ParseStatus.PARSED or parsed.query is None:
            # A recognized Phase 8 match-intelligence request also has
            # status == PARSED but no `StructuredQuery` (see `nlu.model.
            # MatchIntelligenceRequest`) -- this Phase 6 entry point only wires up
            # query_engine, so it returns `result=None` rather than crashing;
            # `ai.agent.Agent.ask` is the entry point that also routes Phase 8
            # requests (`match_intelligence_request`), via `ai.match_tools`.
            return AskResult(parse=parsed, result=None)
        result = execute_query(parsed.query, connection=con)
        return AskResult(parse=parsed, result=result)

    if connection is not None:
        return _run(connection)
    with connect() as con:
        return _run(con)
