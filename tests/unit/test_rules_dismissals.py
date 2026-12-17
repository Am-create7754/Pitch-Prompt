"""Unit tests for dismissal-kind classification (ipl_intelligence.rules.dismissals).

Covers every one of the ten dismissal kinds confirmed present in the real Cricsheet
IPL dataset (docs/DATA_MODEL.md), plus the unrecognized-kind safety path.
"""

import pytest

from ipl_intelligence.rules.dismissals import classify_dismissal


@pytest.mark.parametrize("kind", ["bowled", "caught", "lbw", "stumped", "hit wicket", "caught and bowled"])
def test_bowler_credited_kinds(kind):
    result = classify_dismissal(kind)
    assert result.is_bowler_wicket is True
    assert result.is_team_wicket is True
    assert result.is_recognized is True


def test_bowled_wicket():
    result = classify_dismissal("bowled")
    assert result.is_bowler_wicket
    assert result.is_team_wicket


def test_caught_wicket():
    result = classify_dismissal("caught")
    assert result.is_bowler_wicket
    assert result.is_team_wicket


def test_lbw_wicket():
    result = classify_dismissal("lbw")
    assert result.is_bowler_wicket
    assert result.is_team_wicket


def test_stumped_wicket():
    result = classify_dismissal("stumped")
    assert result.is_bowler_wicket
    assert result.is_team_wicket


def test_run_out_is_team_wicket_not_bowler_wicket():
    result = classify_dismissal("run out")
    assert result.is_bowler_wicket is False
    assert result.is_team_wicket is True
    assert result.is_recognized is True


def test_obstructing_the_field_is_team_wicket_not_bowler_wicket():
    result = classify_dismissal("obstructing the field")
    assert result.is_bowler_wicket is False
    assert result.is_team_wicket is True


def test_retired_out_is_team_wicket_not_bowler_wicket():
    result = classify_dismissal("retired out")
    assert result.is_bowler_wicket is False
    assert result.is_team_wicket is True


def test_retired_hurt_is_neither_team_wicket_nor_bowler_wicket():
    # The one dismissal-shaped event that is NOT a wicket at all in the statistical
    # sense -- see rules/dismissals.py docstring.
    result = classify_dismissal("retired hurt")
    assert result.is_bowler_wicket is False
    assert result.is_team_wicket is False
    assert result.is_recognized is True


def test_naive_player_out_not_null_would_be_wrong_for_run_out():
    # Explicitly guards against the naive `player_out is not None -> bowler wicket`
    # bug the task brief calls out: a run out has a player_out but must NOT credit
    # the bowler.
    result = classify_dismissal("run out")
    assert result.is_bowler_wicket is False


def test_unrecognized_kind_does_not_crash_and_is_conservatively_classified():
    result = classify_dismissal("some future dismissal kind")
    assert result.is_recognized is False
    assert result.is_bowler_wicket is False
    assert result.is_team_wicket is True  # conservative: a wicket event was recorded
    assert result.is_observed_in_dataset is False


def test_timed_out_is_recognized_but_not_observed_in_this_dataset():
    # Part of Cricsheet's format spec, never seen in this project's real IPL pull.
    result = classify_dismissal("timed out")
    assert result.is_recognized is True
    assert result.is_bowler_wicket is False
    assert result.is_team_wicket is True
    assert result.is_observed_in_dataset is False


# Phase 18: kinds observed in the international Tests / ODIs / T20Is (never in IPL data).
def test_retired_not_out_is_not_a_team_wicket():
    result = classify_dismissal("retired not out")
    assert result.is_recognized is True
    assert result.is_team_wicket is False and result.is_bowler_wicket is False


def test_hit_the_ball_twice_and_handled_the_ball_are_team_wickets_not_bowler_credited():
    for kind in ("hit the ball twice", "handled the ball"):
        result = classify_dismissal(kind)
        assert result.is_recognized is True, kind
        assert result.is_team_wicket is True and result.is_bowler_wicket is False, kind
