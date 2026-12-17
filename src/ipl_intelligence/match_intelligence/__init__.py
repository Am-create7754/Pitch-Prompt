"""Phase 8: deterministic Match Intelligence -- reconstructs what happened inside one
match (state, partnerships, collapses, scoring swings, chase pressure, turning-point
candidates) entirely from Phase 1/2's canonical, rule-enriched delivery data. Never
recomputes legal-ball/wicket/runs-conceded logic independently (CLAUDE.md rule 14) --
every figure here is read from `deliveries_resolved`/`dismissals_resolved`/
`innings_state`'s existing Phase 2 columns or Phase 3's `analytics.matches` lookups.

Public entry point: `match_intelligence.match.build_match_intelligence`.
"""
