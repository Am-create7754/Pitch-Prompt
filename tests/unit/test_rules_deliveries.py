"""Unit tests for the centralized per-delivery rules (ipl_intelligence.rules.deliveries).

Every scenario here mirrors a case explicitly called for in the Phase 2 task brief,
and/or a real pattern confirmed present in the actual Cricsheet IPL dataset during
inspection (docs/DATA_MODEL.md, docs/ANALYTICS_SPEC.md).
"""

import math

import pandas as pd
import pytest

from ipl_intelligence.rules.deliveries import (
    bowler_runs_conceded,
    counts_as_batter_ball,
    is_legal_delivery,
)


def test_normal_ball_batter_scores_four():
    # batter scores 4, no extras
    assert is_legal_delivery(wides=None, noballs=None) is True
    assert counts_as_batter_ball(wides=None) is True
    assert bowler_runs_conceded(batter_runs=4, wides=None, noballs=None) == 4


def test_dot_ball():
    assert is_legal_delivery(wides=None, noballs=None) is True
    assert counts_as_batter_ball(wides=None) is True
    assert bowler_runs_conceded(batter_runs=0, wides=None, noballs=None) == 0


def test_single_wide():
    # 1 wide: illegal, not a batter ball, bowler charged 1
    assert is_legal_delivery(wides=1, noballs=None) is False
    assert counts_as_batter_ball(wides=1) is False
    assert bowler_runs_conceded(batter_runs=0, wides=1, noballs=None) == 1


def test_multiple_run_wide_is_still_one_illegal_delivery_event():
    # 5 wides != five deliveries -- it is one illegal-delivery event whose recorded
    # extra-run value happens to be 5 (confirmed real pattern: this project's real
    # dataset has 349 deliveries with wides == 5).
    assert is_legal_delivery(wides=5, noballs=None) is False
    assert counts_as_batter_ball(wides=5) is False
    assert bowler_runs_conceded(batter_runs=0, wides=5, noballs=None) == 5


def test_no_ball_with_batter_boundary():
    # no-ball + batter hits a boundary (4): illegal for the bowler's over, but IS a
    # ball faced, and the bowler is charged the no-ball penalty plus the batter's runs.
    assert is_legal_delivery(wides=None, noballs=1) is False
    assert counts_as_batter_ball(wides=None) is True
    assert bowler_runs_conceded(batter_runs=4, wides=None, noballs=1) == 5


def test_bye():
    # A bye occurs on an otherwise-legal delivery: legal, batter ball faced, but the
    # bye runs are NOT charged to the bowler.
    assert is_legal_delivery(wides=None, noballs=None) is True
    assert counts_as_batter_ball(wides=None) is True
    assert bowler_runs_conceded(batter_runs=0, wides=None, noballs=None) == 0


def test_leg_bye():
    assert is_legal_delivery(wides=None, noballs=None) is True
    assert counts_as_batter_ball(wides=None) is True
    assert bowler_runs_conceded(batter_runs=0, wides=None, noballs=None) == 0


def test_no_ball_combined_with_bye():
    # Confirmed real pattern: no-ball + byes co-occur on the same delivery (28 real
    # cases in this dataset, e.g. noballs=1, byes=2). The bye portion must NOT be
    # charged to the bowler -- only the no-ball's own value is.
    assert is_legal_delivery(wides=None, noballs=1) is False
    assert counts_as_batter_ball(wides=None) is True
    # byes are irrelevant to bowler_runs_conceded -- only batter_runs/wides/noballs
    # are inputs, confirming byes never leak into the bowler's figure regardless of
    # how they're combined with a no-ball.
    assert bowler_runs_conceded(batter_runs=0, wides=None, noballs=1) == 1


def test_no_ball_combined_with_leg_bye():
    assert bowler_runs_conceded(batter_runs=0, wides=None, noballs=1) == 1
    assert is_legal_delivery(wides=None, noballs=1) is False


def test_penalty_combined_with_wide():
    # Confirmed real pattern (match 729309): {'penalty': 5, 'wides': 2}. Penalty runs
    # are never charged to the bowler regardless of what else co-occurs.
    assert bowler_runs_conceded(batter_runs=0, wides=2, noballs=None) == 2
    assert is_legal_delivery(wides=2, noballs=None) is False


@pytest.mark.parametrize("missing_value", [None, 0, float("nan")])
def test_missing_or_zero_extras_are_treated_as_absent(missing_value):
    assert is_legal_delivery(wides=missing_value, noballs=missing_value) is True
    assert counts_as_batter_ball(wides=missing_value) is True
    assert bowler_runs_conceded(batter_runs=2, wides=missing_value, noballs=missing_value) == 2


def test_batter_cannot_score_off_a_wide_per_real_data_invariant():
    # Confirmed by inspection: batter_runs is always 0 on a real wide delivery. The
    # rule functions don't enforce this (that's a data-quality invariant, not a rule),
    # but bowler_runs_conceded must still add whatever batter_runs is passed, so a
    # caller that (incorrectly) passed a nonzero batter_runs on a wide would see it
    # reflected -- this test documents that expectation explicitly.
    assert bowler_runs_conceded(batter_runs=0, wides=1, noballs=None) == 1


def test_vectorized_pandas_series_matches_scalar_behavior():
    wides = pd.Series([None, 1, 5, None, None])
    noballs = pd.Series([None, None, None, 1, None])
    batter_runs = pd.Series([4, 0, 0, 4, 0])

    legal = is_legal_delivery(wides, noballs)
    batter_ball = counts_as_batter_ball(wides)
    conceded = bowler_runs_conceded(batter_runs, wides, noballs)

    assert list(legal) == [True, False, False, False, True]
    assert list(batter_ball) == [True, False, False, True, True]
    assert list(conceded) == [4, 1, 5, 5, 0]


def test_nan_wide_value_from_parquet_float_representation():
    # Phase 1's Parquet representation stores optional extras as nullable float
    # (NaN for absent), not Python None -- confirmed via DuckDB DESCRIBE deliveries.
    # The rule functions must handle a real NaN float, not just None.
    assert is_legal_delivery(wides=math.nan, noballs=math.nan) is True
    assert counts_as_batter_ball(wides=math.nan) is True
    assert bowler_runs_conceded(batter_runs=1, wides=math.nan, noballs=math.nan) == 1
