"""Centralized innings-phase definition (powerplay/middle/death).

This is the ONLY place phase boundaries are defined -- `AnalyticsFilters.phase`
(filters.py) translates a phase name into an `over_number BETWEEN lo AND hi` clause
using this module's ranges; nothing else hardcodes an over-number boundary.

Phase boundaries are expressed in Phase 1's confirmed **0-indexed** `over_number`
column (docs/DATA_MODEL.md: "Confirmed 0-indexed by direct inspection -- the first
over of every innings is over: 0"). docs/ANALYTICS_SPEC.md's original Phase 0 draft
described the boundaries in 1-indexed cricket terms (overs 1-6/7-15/16-20); the ranges
below are that exact mapping translated to the real 0-indexed column, not a
re-derivation:

    cricket overs 1-6   -> over_number 0-5   (powerplay)
    cricket overs 7-15  -> over_number 6-14  (middle)
    cricket overs 16-20 -> over_number 15-19 (death)

No rescaling for shortened innings: a rain-shortened or Super Over innings simply
contributes whatever deliveries it has to whichever phase bucket their `over_number`
falls in -- an innings that ends after over_number 5 contributes powerplay balls only
and zero middle/death balls, which is correct and requires no special-casing. This
supersedes the Phase 0 draft's more cautious "exclude non-standard-length innings"
language -- see docs/DECISIONS.md "Phase 4: shortened-innings phase policy".
"""

from __future__ import annotations

PHASE_OVER_RANGES: dict[str, tuple[int, int]] = {
    "powerplay": (0, 5),
    "middle": (6, 14),
    "death": (15, 19),
}
"""phase name -> (min_over_number, max_over_number), both inclusive, 0-indexed."""

VALID_PHASES = frozenset(PHASE_OVER_RANGES)


def phase_over_range(phase: str) -> tuple[int, int]:
    if phase not in PHASE_OVER_RANGES:
        raise ValueError(f"Unknown phase {phase!r}; expected one of {sorted(VALID_PHASES)}")
    return PHASE_OVER_RANGES[phase]
