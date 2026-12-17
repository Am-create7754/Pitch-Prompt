"""Phase 2: cricket correctness engine — legal deliveries, extras, dismissal attribution.

Cohesive submodules: `deliveries.py` (legal delivery / batter ball faced / bowler runs
conceded), `dismissals.py` (bowler-credit / team-wicket classification), `overs.py`
(legal-ball <-> cricket over-notation), `innings_state.py` (vectorized enrichment +
running state), `validate.py` (rule invariants), `pipeline.py` (orchestration),
`__main__.py` (the `python -m ipl_intelligence.rules` CLI). See docs/ANALYTICS_SPEC.md
for the exact statistical contracts these implement.
"""
