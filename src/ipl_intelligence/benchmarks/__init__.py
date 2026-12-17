"""Phase 12 benchmark/hardening suite -- measures the existing Phase 0-11 engine, it
never reimplements it. Every function in this package either calls straight into
`ipl_intelligence.{query_engine,ai,analytics,story,investigation}` (the exact same code
every other interface uses) or times/inspects the result of doing so. See
`docs/DECISIONS.md` "Phase 12" and `docs/TESTING_STRATEGY.md` "Phase 12 benchmarks" for
the design rationale, and run `python -m ipl_intelligence.benchmarks --help`.
"""
