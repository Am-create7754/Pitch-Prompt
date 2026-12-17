"""Phase 9: Match Investigation & Evidence Reasoning -- composes Phase 8's
deterministic match intelligence into structured evidence, deterministic findings,
and (optionally, when the deterministic templates genuinely can't decide) an
OpenAI-assisted synthesis over that SAME compact evidence. Never recomputes a Phase
2/3/8 statistic (CLAUDE.md rule 14) and never lets an AI provider invent a fact --
every number in an `InvestigationResult` traces back to an `EvidenceItem` built here
from `match_intelligence`'s own models.

Public entry point: `planner.investigate`.
"""
