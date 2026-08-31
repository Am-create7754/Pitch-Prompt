"""Phase 3 (implemented): batting/bowling/team/venue/match analytics.
Phase 4-5 (not yet implemented): matchups and match intelligence.
See docs/ANALYTICS_SPEC.md for the exact formulas.

Cohesive submodules: `build.py` (resolves player/team identity onto Phase 2's
rule-enriched deliveries into `deliveries_resolved`/`dismissals_resolved`),
`db.py` (shared DuckDB connection + player lookup), `filters.py`
(composable `AnalyticsFilters` + SQL WHERE-clause builder), `qualification.py`
(leaderboard minimum-sample thresholds), `models.py` (Pydantic result contracts),
`batting.py`, `bowling.py`, `teams.py`, `venues.py`, `matches.py` (the analytics
functions themselves), `__main__.py` (the `python -m ipl_intelligence.analytics` CLI).
"""
