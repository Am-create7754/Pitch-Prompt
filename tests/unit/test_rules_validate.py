"""Unit tests for Phase 2 rule invariants (ipl_intelligence.rules.validate), using
small hand-crafted enriched frames with a single deliberate defect each."""

import math

import pandas as pd

from ipl_intelligence.rules.validate import validate_rules_dataset

NA = math.nan


def _valid_deliveries():
    return pd.DataFrame(
        [
            dict(
                match_id="m1",
                innings_number=1,
                delivery_id="m1_1_0",
                wides=NA,
                noballs=NA,
                is_legal_delivery=True,
                bowler_runs_conceded=1,
                legal_balls_bowled_before=0,
                innings_runs_after_delivery=1,
                innings_wickets_after_delivery=0,
                is_wicket=False,
            ),
            dict(
                match_id="m1",
                innings_number=1,
                delivery_id="m1_1_1",
                wides=NA,
                noballs=NA,
                is_legal_delivery=True,
                bowler_runs_conceded=2,
                legal_balls_bowled_before=1,
                innings_runs_after_delivery=3,
                innings_wickets_after_delivery=1,
                is_wicket=True,
            ),
        ]
    )


def _valid_dismissals():
    return pd.DataFrame(
        [
            dict(
                match_id="m1",
                innings_number=1,
                delivery_id="m1_1_1",
                kind="bowled",
                is_bowler_wicket=True,
                is_team_wicket=True,
                is_recognized_kind=True,
            )
        ]
    )


def _valid_innings_state():
    return pd.DataFrame(
        [
            dict(
                match_id="m1",
                innings_number=1,
                rules_total_runs=3,
                total_runs=3,
                rules_delivery_count=2,
                delivery_count=2,
                rules_team_wickets=1,
                total_wickets=1,
            )
        ]
    )


def test_valid_dataset_has_no_fatal_issues():
    report = validate_rules_dataset(_valid_deliveries(), _valid_dismissals(), _valid_innings_state())
    assert report.is_valid
    assert report.fatal_issues == []


def test_duplicate_delivery_id_is_fatal():
    deliveries = _valid_deliveries()
    deliveries.loc[1, "delivery_id"] = "m1_1_0"  # collide with row 0
    report = validate_rules_dataset(deliveries, _valid_dismissals(), _valid_innings_state())
    assert not report.is_valid
    assert any(i.check == "unique_delivery_id" for i in report.fatal_issues)


def test_wide_marked_legal_is_fatal():
    deliveries = _valid_deliveries()
    deliveries.loc[0, "wides"] = 1
    deliveries.loc[0, "is_legal_delivery"] = True  # deliberately wrong
    report = validate_rules_dataset(deliveries, _valid_dismissals(), _valid_innings_state())
    assert not report.is_valid
    assert any(i.check == "wide_cannot_be_legal" for i in report.fatal_issues)


def test_noball_marked_legal_is_fatal():
    deliveries = _valid_deliveries()
    deliveries.loc[0, "noballs"] = 1
    deliveries.loc[0, "is_legal_delivery"] = True
    report = validate_rules_dataset(deliveries, _valid_dismissals(), _valid_innings_state())
    assert not report.is_valid
    assert any(i.check == "noball_cannot_be_legal" for i in report.fatal_issues)


def test_negative_bowler_runs_conceded_is_fatal():
    deliveries = _valid_deliveries()
    deliveries.loc[0, "bowler_runs_conceded"] = -1
    report = validate_rules_dataset(deliveries, _valid_dismissals(), _valid_innings_state())
    assert not report.is_valid
    assert any(i.check == "non_negative_bowler_runs" for i in report.fatal_issues)


def test_decreasing_cumulative_runs_is_fatal():
    deliveries = _valid_deliveries()
    deliveries.loc[1, "innings_runs_after_delivery"] = 0  # decreased from 1 to 0
    report = validate_rules_dataset(deliveries, _valid_dismissals(), _valid_innings_state())
    assert not report.is_valid
    assert any(i.check == "non_decreasing_innings_runs_after_delivery" for i in report.fatal_issues)


def test_decreasing_cumulative_wickets_is_fatal():
    deliveries = _valid_deliveries()
    deliveries.loc[0, "innings_wickets_after_delivery"] = 2
    deliveries.loc[1, "innings_wickets_after_delivery"] = 1  # decreased
    report = validate_rules_dataset(deliveries, _valid_dismissals(), _valid_innings_state())
    assert not report.is_valid
    assert any(i.check == "non_decreasing_innings_wickets_after_delivery" for i in report.fatal_issues)


def test_decreasing_legal_balls_is_fatal():
    deliveries = _valid_deliveries()
    deliveries.loc[0, "legal_balls_bowled_before"] = 5
    deliveries.loc[1, "legal_balls_bowled_before"] = 1  # decreased
    report = validate_rules_dataset(deliveries, _valid_dismissals(), _valid_innings_state())
    assert not report.is_valid
    assert any(i.check == "non_decreasing_legal_balls_bowled_before" for i in report.fatal_issues)


def test_unrecognized_dismissal_kind_is_warning_not_fatal():
    dismissals = _valid_dismissals()
    dismissals.loc[0, "kind"] = "some new kind"
    dismissals.loc[0, "is_recognized_kind"] = False
    report = validate_rules_dataset(_valid_deliveries(), dismissals, _valid_innings_state())
    assert report.is_valid
    assert any(i.check == "unrecognized_dismissal_kind" for i in report.warnings)


def test_dismissal_referencing_unknown_delivery_is_fatal():
    dismissals = _valid_dismissals()
    dismissals.loc[0, "delivery_id"] = "does_not_exist"
    report = validate_rules_dataset(_valid_deliveries(), dismissals, _valid_innings_state())
    assert not report.is_valid
    assert any(i.check == "dismissal_references_valid_delivery" for i in report.fatal_issues)


def test_bowler_wicket_without_delivery_wicket_flag_is_fatal():
    deliveries = _valid_deliveries()
    deliveries.loc[1, "is_wicket"] = False  # dismissal says bowled, delivery disagrees
    report = validate_rules_dataset(deliveries, _valid_dismissals(), _valid_innings_state())
    assert not report.is_valid
    assert any(i.check == "bowler_wicket_has_valid_wicket_event" for i in report.fatal_issues)


def test_innings_runs_cross_check_mismatch_is_fatal():
    innings_state = _valid_innings_state()
    innings_state.loc[0, "total_runs"] = 999
    report = validate_rules_dataset(_valid_deliveries(), _valid_dismissals(), innings_state)
    assert not report.is_valid
    assert any(i.check == "innings_runs_cross_check" for i in report.fatal_issues)


def test_team_wickets_exceeding_phase1_count_is_fatal():
    innings_state = _valid_innings_state()
    innings_state.loc[0, "total_wickets"] = 0  # rules says 1 team wicket, phase1 says 0
    report = validate_rules_dataset(_valid_deliveries(), _valid_dismissals(), innings_state)
    assert not report.is_valid
    assert any(i.check == "team_wickets_not_exceeding_phase1_dismissal_count" for i in report.fatal_issues)


def test_retired_hurt_causes_expected_team_wickets_below_phase1_total_without_error():
    # This IS the expected, documented divergence (retired hurt isn't a team wicket
    # but Phase 1's total_wickets counts it) -- must NOT be flagged as an error.
    innings_state = _valid_innings_state()
    innings_state.loc[0, "total_wickets"] = 2  # phase1 counted a retired-hurt too
    innings_state.loc[0, "rules_team_wickets"] = 1  # rules correctly excludes it
    report = validate_rules_dataset(_valid_deliveries(), _valid_dismissals(), innings_state)
    assert report.is_valid


def test_miscounted_overs_present_is_a_documented_warning():
    innings = pd.DataFrame(
        [dict(match_id="m1", innings_number=1, miscounted_overs={"5": {"balls": 7, "umpire": "X"}})]
    )
    report = validate_rules_dataset(_valid_deliveries(), _valid_dismissals(), _valid_innings_state(), innings)
    assert report.is_valid
    assert any(i.check == "miscounted_overs_annotation_present" for i in report.warnings)
