"""Unit tests for vectorized enrichment and running innings state
(ipl_intelligence.rules.innings_state), built on small hand-constructed pandas
DataFrames covering: multiple innings, a Super Over, and an incomplete
(single-innings) match -- no real or synthetic-fixture JSON needed at this layer
since these functions operate purely on already-canonical tabular data.
"""

import math

import pandas as pd
import pytest

from ipl_intelligence.rules.innings_state import build_innings_state, enrich_deliveries, enrich_dismissals

NA = math.nan


def _delivery_row(
    match_id,
    innings_number,
    delivery_index,
    over_number,
    batter_runs=0,
    total_runs=0,
    wides=NA,
    noballs=NA,
    byes=NA,
    legbyes=NA,
    penalty=NA,
    is_wicket=False,
):
    return dict(
        match_id=match_id,
        innings_number=innings_number,
        delivery_id=f"{match_id}_{innings_number}_{delivery_index}",
        delivery_index=delivery_index,
        over_number=over_number,
        delivery_sequence_in_over=delivery_index % 6,
        actual_delivery=f"{over_number}.{delivery_index % 6 + 1}",
        batter="B",
        non_striker="NS",
        bowler="BW",
        batter_runs=batter_runs,
        extras_total=total_runs - batter_runs,
        total_runs=total_runs,
        non_boundary=False,
        wides=wides,
        noballs=noballs,
        byes=byes,
        legbyes=legbyes,
        penalty=penalty,
        is_wicket=is_wicket,
    )


def _dismissal_row(match_id, innings_number, delivery_id, kind, dismissal_index=0):
    return dict(
        match_id=match_id,
        innings_number=innings_number,
        delivery_id=delivery_id,
        dismissal_index=dismissal_index,
        kind=kind,
        player_out="B",
        fielders=[],
    )


@pytest.fixture
def sample_deliveries():
    rows = [
        _delivery_row("m1", 1, 0, 0, batter_runs=0, total_runs=0),
        _delivery_row("m1", 1, 1, 0, batter_runs=4, total_runs=4),
        _delivery_row("m1", 1, 2, 0, wides=1, total_runs=1),  # illegal: wide
        _delivery_row("m1", 1, 3, 0, batter_runs=1, total_runs=1, is_wicket=True),  # bowled
        _delivery_row("m1", 1, 4, 0, batter_runs=0, total_runs=0),
        _delivery_row("m1", 1, 5, 0, batter_runs=0, total_runs=0),
        _delivery_row("m1", 1, 6, 1, batter_runs=6, total_runs=6),
        _delivery_row("m1", 1, 7, 1, noballs=1, byes=2, total_runs=3, is_wicket=True),  # run out
        # match m1, innings 2: a Super Over with just 2 deliveries
        _delivery_row("m1", 2, 0, 0, batter_runs=4, total_runs=4),
        _delivery_row("m1", 2, 1, 0, batter_runs=2, total_runs=2),
        # match m2: a single, incomplete innings (e.g. an abandoned match)
        _delivery_row("m2", 1, 0, 0, batter_runs=1, total_runs=1),
        _delivery_row("m2", 1, 1, 0, batter_runs=0, total_runs=0),
    ]
    return pd.DataFrame(rows)


@pytest.fixture
def sample_dismissals():
    rows = [
        _dismissal_row("m1", 1, "m1_1_3", "bowled"),
        _dismissal_row("m1", 1, "m1_1_7", "run out"),
    ]
    return pd.DataFrame(rows)


@pytest.fixture
def sample_innings():
    return pd.DataFrame(
        [
            dict(match_id="m1", innings_number=1, is_super_over=False),
            dict(match_id="m1", innings_number=2, is_super_over=True),
            dict(match_id="m2", innings_number=1, is_super_over=False),
        ]
    )


def test_enrich_dismissals_classification(sample_dismissals):
    enriched = enrich_dismissals(sample_dismissals)
    bowled = enriched[enriched["kind"] == "bowled"].iloc[0]
    run_out = enriched[enriched["kind"] == "run out"].iloc[0]
    assert bowled["is_bowler_wicket"] and bowled["is_team_wicket"]
    assert not run_out["is_bowler_wicket"] and run_out["is_team_wicket"]


def test_legal_ball_numbering_and_running_state(sample_deliveries, sample_dismissals, sample_innings):
    dismissals_enriched = enrich_dismissals(sample_dismissals)
    df = enrich_deliveries(sample_deliveries, dismissals_enriched, sample_innings)
    m1_inn1 = df[(df["match_id"] == "m1") & (df["innings_number"] == 1)].sort_values("delivery_index")

    assert list(m1_inn1["is_legal_delivery"]) == [True, True, False, True, True, True, True, False]
    assert list(m1_inn1["legal_balls_bowled_before"]) == [0, 1, 2, 2, 3, 4, 5, 6]
    assert list(m1_inn1["innings_runs_after_delivery"]) == [0, 4, 5, 6, 6, 6, 12, 15]
    assert list(m1_inn1["innings_wickets_after_delivery"]) == [0, 0, 0, 1, 1, 1, 1, 2]

    # legal_ball_number is 1-based and only defined for legal deliveries
    legal_numbers = m1_inn1["legal_ball_number"].tolist()
    assert legal_numbers[0] == 1
    assert legal_numbers[1] == 2
    assert pd.isna(legal_numbers[2])  # the wide
    assert legal_numbers[3] == 3
    assert legal_numbers[6] == 6
    assert pd.isna(legal_numbers[7])  # the no-ball


def test_cumulative_state_never_decreases_within_an_innings(sample_deliveries, sample_dismissals, sample_innings):
    dismissals_enriched = enrich_dismissals(sample_dismissals)
    df = enrich_deliveries(sample_deliveries, dismissals_enriched, sample_innings)
    for (_match, _inn), group in df.groupby(["match_id", "innings_number"]):
        group = group.sort_values("delivery_index")
        assert (group["innings_runs_after_delivery"].diff().dropna() >= 0).all()
        assert (group["innings_wickets_after_delivery"].diff().dropna() >= 0).all()
        assert (group["legal_balls_bowled_before"].diff().dropna() >= 0).all()


def test_super_over_innings_flag_propagates(sample_deliveries, sample_dismissals, sample_innings):
    dismissals_enriched = enrich_dismissals(sample_dismissals)
    df = enrich_deliveries(sample_deliveries, dismissals_enriched, sample_innings)
    m1_inn1 = df[(df["match_id"] == "m1") & (df["innings_number"] == 1)]
    m1_inn2 = df[(df["match_id"] == "m1") & (df["innings_number"] == 2)]
    assert not m1_inn1["is_super_over"].any()
    assert m1_inn2["is_super_over"].all()


def test_incomplete_single_innings_match_does_not_crash(sample_deliveries, sample_dismissals, sample_innings):
    dismissals_enriched = enrich_dismissals(sample_dismissals)
    df = enrich_deliveries(sample_deliveries, dismissals_enriched, sample_innings)
    m2 = df[df["match_id"] == "m2"]
    assert len(m2) == 2
    assert list(m2.sort_values("delivery_index")["innings_runs_after_delivery"]) == [1, 1]


def test_innings_state_summary_matches_hand_computed_totals(sample_deliveries, sample_dismissals, sample_innings):
    dismissals_enriched = enrich_dismissals(sample_dismissals)
    deliveries_enriched = enrich_deliveries(sample_deliveries, dismissals_enriched, sample_innings)

    innings_full = sample_innings.copy()
    innings_full["batting_team"] = "T"
    innings_full["total_runs"] = [15, 6, 1]
    innings_full["total_wickets"] = [2, 0, 0]
    innings_full["delivery_count"] = [8, 2, 2]
    innings_full["target_runs"] = [None, None, None]
    innings_full["target_overs"] = [None, None, None]

    summary = build_innings_state(deliveries_enriched, innings_full)
    m1_inn1 = summary[(summary["match_id"] == "m1") & (summary["innings_number"] == 1)].iloc[0]

    assert m1_inn1["legal_balls_bowled"] == 6
    assert m1_inn1["overs_display"] == "1.0"
    assert m1_inn1["rules_total_runs"] == 15
    assert m1_inn1["rules_team_wickets"] == 2
    assert m1_inn1["rules_bowler_wickets"] == 1  # only the "bowled" dismissal, not the run out
