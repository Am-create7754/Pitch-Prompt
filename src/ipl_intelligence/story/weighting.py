"""Optional, fully transparent weighted comparisons (this phase's requirements 9-10):
`compute_weighted_score` is the ONLY place raw dimension values are combined into a
single number, and it always returns `WeightedScore.contributions` alongside the
score so the computation is auditable rather than a "secret universal player rating"
(requirement 9's explicit prohibition).

A `WeightProfile` is never applied automatically -- `story.comparison` only calls
this when the caller explicitly supplies one, so a plain comparison never implies a
forced overall winner (requirement 7).
"""

from __future__ import annotations

from ipl_intelligence.story.models import DimensionResult, WeightProfile, WeightedScore
from ipl_intelligence.story.normalization import NORMALIZATION_METHOD, normalize_dimension

_WEIGHT_SUM_TOLERANCE = 0.01


class WeightProfileError(Exception):
    """Raised by `validate_weight_profile` for a profile that isn't a valid,
    applicable weighting -- unknown dimension, negative weight, or a total that
    doesn't sum to 1.0 within tolerance."""


def validate_weight_profile(profile: WeightProfile, known_dimensions: set[str]) -> None:
    if not profile.weights:
        raise WeightProfileError("A weight profile must specify at least one dimension.")
    unknown = set(profile.weights) - known_dimensions
    if unknown:
        raise WeightProfileError(
            f"Weight profile {profile.name!r} references dimension(s) not present in this "
            f"comparison: {sorted(unknown)}. Known dimensions: {sorted(known_dimensions)}."
        )
    negative = {k: v for k, v in profile.weights.items() if v < 0}
    if negative:
        raise WeightProfileError(f"Weight profile {profile.name!r} has negative weight(s): {negative}.")
    total = sum(profile.weights.values())
    if abs(total - 1.0) > _WEIGHT_SUM_TOLERANCE:
        raise WeightProfileError(
            f"Weight profile {profile.name!r} weights sum to {total:.4f}, expected 1.0 "
            f"(+/- {_WEIGHT_SUM_TOLERANCE})."
        )


def compute_weighted_score(dimension_results: list[DimensionResult], profile: WeightProfile) -> WeightedScore:
    """Applies `profile` to `dimension_results` (already validated by
    `validate_weight_profile`). Every entity's score is the weight-sum of its
    direction-aware normalized value per dimension; a dimension the profile doesn't
    mention contributes nothing (its weight is implicitly 0), and an entity missing a
    value for a weighted dimension simply gets no contribution from it rather than a
    penalty -- see `normalization.normalize_dimension`."""
    by_dimension = {d.dimension: d for d in dimension_results}
    entities = sorted({e for d in dimension_results for e in d.metric_values})

    scores: dict[str, float] = {e: 0.0 for e in entities}
    contributions: dict[str, dict[str, float]] = {e: {} for e in entities}

    for dimension_name, weight in profile.weights.items():
        dim = by_dimension.get(dimension_name)
        if dim is None or weight == 0:
            continue
        normalized = normalize_dimension(dim.metric_values, dim.direction)
        for entity, norm_value in normalized.items():
            contribution = norm_value * weight
            scores[entity] = scores.get(entity, 0.0) + contribution
            contributions[entity][dimension_name] = contribution

    return WeightedScore(
        profile=profile, normalization_note=NORMALIZATION_METHOD, scores=scores, contributions=contributions
    )
