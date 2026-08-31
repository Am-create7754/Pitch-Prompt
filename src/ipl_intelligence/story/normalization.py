"""Transparent normalization for weighted comparisons (this phase's requirement 11):
metrics with incompatible scales (runs vs. strike rate vs. economy) must never be
added directly. This module is the ONE documented transformation every weighted score
goes through -- see `story.weighting.compute_weighted_score`.

Strategy: direction-aware min-max normalization to [0, 1] across exactly the entities
being compared, where 1.0 always means "best among this comparison set" regardless of
whether the underlying metric is higher-better or lower-better. This is a RELATIVE
score (best-in-this-comparison), not an absolute one -- comparing two different mediocre
players still produces a 0/1 split, which is why a weighted score is always presented
alongside the raw dimension table, never in place of it (requirement 9: "the raw
metrics must always remain available").
"""

from __future__ import annotations

from ipl_intelligence.story.directions import HIGHER_BETTER, LOWER_BETTER

NORMALIZATION_METHOD = (
    "Direction-aware min-max scaling to [0, 1] across the entities being compared "
    "(1.0 = best among this comparison set, 0.0 = worst). Entities with an undefined "
    "value for a dimension are excluded from that dimension's normalization and "
    "receive no score contribution for it. When every compared entity has an equal "
    "value, all entities receive 0.5 (no differentiating evidence)."
)


def normalize_dimension(values: dict[str, float | int | None], direction: str) -> dict[str, float]:
    """entity -> raw value (None allowed) => entity -> normalized [0, 1] score.
    Entities with `None` are simply omitted from the returned dict -- the caller
    (`weighting.compute_weighted_score`) treats a missing entity as "no evidence for
    this dimension," never as a silent 0."""
    if direction not in (HIGHER_BETTER, LOWER_BETTER):
        raise ValueError(f"Unknown direction {direction!r}")

    defined = {k: v for k, v in values.items() if v is not None}
    if not defined:
        return {}
    lo, hi = min(defined.values()), max(defined.values())
    if lo == hi:
        return {k: 0.5 for k in defined}
    if direction == HIGHER_BETTER:
        return {k: (v - lo) / (hi - lo) for k, v in defined.items()}
    return {k: (hi - v) / (hi - lo) for k, v in defined.items()}
