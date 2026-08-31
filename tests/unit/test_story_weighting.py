"""Unit tests for `story.weighting` -- validation (this phase's requirement 10) and
transparent weighted-score computation (requirement 9: never a secret universal
rating -- contributions must always be auditable)."""

import pytest

from ipl_intelligence.story.models import DimensionResult, WeightProfile
from ipl_intelligence.story.weighting import WeightProfileError, compute_weighted_score, validate_weight_profile

_DIMS = [
    DimensionResult(
        dimension="runs", definition="runs", direction="higher_better",
        metric_values={"A": 100, "B": 50}, leader="A",
    ),
    DimensionResult(
        dimension="economy", definition="economy", direction="lower_better",
        metric_values={"A": 8.0, "B": 6.0}, leader="B",
    ),
]
_KNOWN_DIMS = {"runs", "economy"}


def test_valid_profile_passes():
    validate_weight_profile(WeightProfile(name="p", weights={"runs": 0.5, "economy": 0.5}), _KNOWN_DIMS)


def test_unknown_dimension_rejected():
    with pytest.raises(WeightProfileError, match="not present"):
        validate_weight_profile(WeightProfile(name="p", weights={"nope": 1.0}), _KNOWN_DIMS)


def test_negative_weight_rejected():
    with pytest.raises(WeightProfileError, match="negative"):
        validate_weight_profile(WeightProfile(name="p", weights={"runs": -0.5, "economy": 1.5}), _KNOWN_DIMS)


def test_weights_must_sum_to_one():
    with pytest.raises(WeightProfileError, match="sum to"):
        validate_weight_profile(WeightProfile(name="p", weights={"runs": 0.5, "economy": 0.2}), _KNOWN_DIMS)


def test_empty_weights_rejected():
    with pytest.raises(WeightProfileError):
        validate_weight_profile(WeightProfile(name="p", weights={}), _KNOWN_DIMS)


def test_weight_sum_tolerance_allows_rounding_error():
    validate_weight_profile(WeightProfile(name="p", weights={"runs": 0.333, "economy": 0.667}), _KNOWN_DIMS)


def test_compute_weighted_score_is_transparent():
    profile = WeightProfile(name="equal", weights={"runs": 0.5, "economy": 0.5})
    result = compute_weighted_score(_DIMS, profile)
    # A leads runs (normalized 1.0), B leads economy (normalized 1.0) -- with equal
    # weights, both entities' scores should be identical (0.5 each), and every
    # contribution must be individually inspectable, not folded into an opaque total.
    assert result.scores["A"] == pytest.approx(0.5)
    assert result.scores["B"] == pytest.approx(0.5)
    assert result.contributions["A"]["runs"] == pytest.approx(0.5)
    assert result.contributions["B"]["economy"] == pytest.approx(0.5)
    assert result.normalization_note  # never empty -- the transformation is always documented


def test_weight_profile_is_preserved_on_the_result():
    profile = WeightProfile(name="my-profile", weights={"runs": 1.0})
    result = compute_weighted_score(_DIMS, profile)
    assert result.profile.name == "my-profile"


def test_dimension_with_zero_weight_contributes_nothing():
    profile = WeightProfile(name="p", weights={"runs": 1.0, "economy": 0.0})
    result = compute_weighted_score(_DIMS, profile)
    assert "economy" not in result.contributions["A"]
    assert "economy" not in result.contributions["B"]
