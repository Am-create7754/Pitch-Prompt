"""Unit tests for legal-ball <-> cricket over-notation conversion (ipl_intelligence.rules.overs)."""

import pytest

from ipl_intelligence.rules.overs import (
    cricket_notation_value_to_legal_balls,
    legal_balls_to_cricket_notation,
    legal_balls_to_numeric_overs,
    legal_balls_to_over_ball,
)


@pytest.mark.parametrize(
    "legal_balls,expected_notation",
    [
        (0, "0.0"),
        (6, "1.0"),
        (11, "1.5"),
        (12, "2.0"),
        (3905, "650.5"),
    ],
)
def test_cricket_notation_examples_from_task_brief(legal_balls, expected_notation):
    assert legal_balls_to_cricket_notation(legal_balls) == expected_notation


def test_cricket_notation_is_never_a_decimal_fraction():
    # 3905 legal balls is 650 overs + 5 balls, NOT 650.8333... -- the display string
    # must show "650.5", never a computed decimal.
    notation = legal_balls_to_cricket_notation(3905)
    assert notation == "650.5"
    assert notation != str(3905 / 6)


def test_numeric_overs_is_a_true_decimal_for_rate_math():
    assert legal_balls_to_numeric_overs(6) == 1.0
    assert legal_balls_to_numeric_overs(11) == pytest.approx(1 + 5 / 6)
    assert legal_balls_to_numeric_overs(3905) == pytest.approx(650 + 5 / 6)


def test_over_ball_tuple():
    assert legal_balls_to_over_ball(3905) == (650, 5)
    assert legal_balls_to_over_ball(12) == (2, 0)
    assert legal_balls_to_over_ball(0) == (0, 0)


def test_negative_legal_balls_rejected():
    with pytest.raises(ValueError):
        legal_balls_to_cricket_notation(-1)


@pytest.mark.parametrize(
    "value,expected_legal_balls",
    [(0.0, 0), (1.0, 6), (9.2, 56), (9.5, 59), (650.5, 3905), (9.199999999999999, 56)],
)
def test_cricket_notation_value_to_legal_balls(value, expected_legal_balls):
    # 9.2 in this stored-as-float cricket notation means 9 completed overs + 2 balls
    # (56 legal balls), NOT 9.2 decimal overs (which would be 55.2 legal balls) --
    # confirmed real case: Innings.target_overs = 9.2 for match 392186 (D/L-adjusted).
    assert cricket_notation_value_to_legal_balls(value) == expected_legal_balls


def test_cricket_notation_value_round_trips_with_legal_balls_to_cricket_notation():
    for legal_balls in (0, 6, 11, 56, 3905):
        notation = legal_balls_to_cricket_notation(legal_balls)
        assert cricket_notation_value_to_legal_balls(float(notation)) == legal_balls


def test_cricket_notation_value_rejects_invalid_ball_digit():
    with pytest.raises(ValueError):
        cricket_notation_value_to_legal_balls(9.7)  # no over has a 7th ball


def test_cricket_notation_value_rejects_negative():
    with pytest.raises(ValueError):
        cricket_notation_value_to_legal_balls(-1.0)


def test_economy_rate_formula_consistency():
    # economy = runs_conceded / numeric_overs must equal runs_conceded * 6 / legal_balls
    legal_balls = 3905
    runs_conceded = 5000
    via_numeric_overs = runs_conceded / legal_balls_to_numeric_overs(legal_balls)
    via_direct_formula = runs_conceded * 6 / legal_balls
    assert via_numeric_overs == pytest.approx(via_direct_formula)


def test_is_maiden_over():
    from ipl_intelligence.rules.overs import is_maiden_over

    assert is_maiden_over(6, 0)                           # six dots (byes allowed: not bowler runs)
    assert not is_maiden_over(6, 1)                       # a wide or a single spoils it
    assert not is_maiden_over(5, 0)                       # incomplete over
    assert not is_maiden_over(6, 0, single_bowler=False)  # shared over
    assert is_maiden_over(8, 0, balls_per_over=8)         # eight-ball overs
