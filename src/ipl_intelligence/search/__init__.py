"""Phase 13: Universal Cricket Search + Cricket Detective.

A typed, validated cricket query AST (`model.py`) compiled by a safe executor
(`executor.py`) into parameterized SQL and calls into EXISTING `analytics`/
`match_intelligence` functions -- never raw SQL from an LLM (see `docs/DECISIONS.md`
"Phase 13" and `docs/ARCHITECTURE.md` "Phase 13" for the full design).

    natural language -> parser.py / ai_parser.py -> CricketQuery (model.py)
                      -> validator.py -> executor.py -> analytics/match_intelligence
                      -> SearchResponse (model.py) with evidence + visualization

`patterns.py` is Cricket Detective: named, deterministic match-pattern detectors
(collapse, recovery, partnership rescue, ...) built entirely on Phase 8's already-
computed `MatchIntelligence` evidence (collapses/swings/partnerships/chase_pressure) --
it does not reimplement cricket-event detection.
"""
