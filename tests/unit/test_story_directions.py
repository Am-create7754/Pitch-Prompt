"""Unit tests for `story.directions` -- the centralized metric-direction metadata
(this phase's requirement 12: never accidentally reward the wrong direction)."""

import pytest

from ipl_intelligence.story.directions import (
    HIGHER_BETTER,
    LOWER_BETTER,
    batting_direction,
    better,
    bowling_direction,
)


def test_batting_runs_is_higher_better():
    assert batting_direction("runs") == HIGHER_BETTER


def test_batting_dot_ball_percentage_is_lower_better():
    assert batting_direction("dot_ball_percentage") == LOWER_BETTER


def test_bowling_economy_is_lower_better():
    assert bowling_direction("economy") == LOWER_BETTER


def test_bowling_dot_ball_percentage_is_higher_better():
    """Direction is role-dependent: more dot balls is pressure (good) for a bowler,
    the opposite of a batter's dot_ball_percentage."""
    assert bowling_direction("dot_ball_percentage") == HIGHER_BETTER


def test_unknown_metric_raises():
    with pytest.raises(ValueError):
        batting_direction("not_a_real_metric")
    with pytest.raises(ValueError):
        bowling_direction("not_a_real_metric")


def test_better_higher_better():
    assert better(HIGHER_BETTER, 10, 5) == -1
    assert better(HIGHER_BETTER, 5, 10) == 1
    assert better(HIGHER_BETTER, 5, 5) == 0


def test_better_lower_better():
    assert better(LOWER_BETTER, 5, 10) == -1
    assert better(LOWER_BETTER, 10, 5) == 1
    assert better(LOWER_BETTER, 5, 5) == 0
