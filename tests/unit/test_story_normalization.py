"""Unit tests for `story.normalization.normalize_dimension` -- the one documented
transformation weighted comparisons go through (this phase's requirement 11)."""

from ipl_intelligence.story.directions import HIGHER_BETTER, LOWER_BETTER
from ipl_intelligence.story.normalization import normalize_dimension


def test_higher_better_scales_to_0_1():
    result = normalize_dimension({"A": 10, "B": 5, "C": 0}, HIGHER_BETTER)
    assert result == {"A": 1.0, "B": 0.5, "C": 0.0}


def test_lower_better_inverts_scale():
    result = normalize_dimension({"A": 10, "B": 5, "C": 0}, LOWER_BETTER)
    assert result == {"A": 0.0, "B": 0.5, "C": 1.0}


def test_equal_values_all_get_half():
    result = normalize_dimension({"A": 7, "B": 7}, HIGHER_BETTER)
    assert result == {"A": 0.5, "B": 0.5}


def test_none_values_are_excluded_not_zero():
    """B is excluded entirely (never silently treated as 0) -- with only one defined
    value left, A gets the neutral midpoint, same as the single-entity case below."""
    result = normalize_dimension({"A": 10, "B": None}, HIGHER_BETTER)
    assert result == {"A": 0.5}
    assert "B" not in result


def test_all_none_returns_empty():
    assert normalize_dimension({"A": None, "B": None}, HIGHER_BETTER) == {}


def test_single_entity_gets_half():
    """Only one entity has a defined value -- no meaningful comparison exists, so it
    gets the neutral midpoint, not an automatic 1.0."""
    result = normalize_dimension({"A": 42}, HIGHER_BETTER)
    assert result == {"A": 0.5}
