"""Unit tests for ipl_intelligence.ingestion.validate against hand-crafted canonical
records with specific, deliberate defects."""

from datetime import date

from ipl_intelligence.ingestion.validate import validate_dataset
from ipl_intelligence.models import Delivery, Dismissal, Innings, Match


def _match(**overrides) -> Match:
    base = dict(
        match_id="m1",
        source_file="m1.json",
        source_data_version="1.2.0",
        season_raw="2023",
        season_start_year=2023,
        start_date=date(2023, 4, 1),
        dates=[date(2023, 4, 1)],
        city=None,
        venue_raw="Test Ground",
        venue_id="test_ground",
        event_name="Test League",
        match_number=1,
        stage=None,
        team_type="club",
        gender="male",
        match_type="T20",
        overs_scheduled=20,
        balls_per_over=6,
        teams=["X", "Y"],
        toss_winner="X",
        toss_decision="bat",
        winner="X",
        win_by_runs=10,
        win_by_wickets=None,
        result_special=None,
        eliminator_winner=None,
        dls_applied=False,
        player_of_match=["P1"],
    )
    base.update(overrides)
    return Match(**base)


def _innings(**overrides) -> Innings:
    base = dict(
        match_id="m1",
        innings_number=1,
        batting_team="X",
        is_super_over=False,
        target_runs=None,
        target_overs=None,
        total_runs=1,
        total_wickets=0,
        delivery_count=1,
        absent_hurt=[],
        miscounted_overs=None,
    )
    base.update(overrides)
    return Innings(**base)


def _delivery(**overrides) -> Delivery:
    base = dict(
        match_id="m1",
        innings_number=1,
        delivery_id="m1_1_0",
        delivery_index=0,
        over_number=0,
        delivery_sequence_in_over=0,
        actual_delivery="0.1",
        batter="P1",
        non_striker="P2",
        bowler="P3",
        batter_runs=1,
        extras_total=0,
        total_runs=1,
        non_boundary=False,
        wides=None,
        noballs=None,
        byes=None,
        legbyes=None,
        penalty=None,
        is_wicket=False,
    )
    base.update(overrides)
    return Delivery(**base)


def test_valid_minimal_dataset_has_no_fatal_issues():
    report = validate_dataset([_match()], [_innings()], [_delivery()], [])
    assert report.is_valid
    assert report.fatal_issues == []


def test_duplicate_match_id_is_fatal():
    report = validate_dataset([_match(), _match()], [_innings()], [_delivery()], [])
    assert not report.is_valid
    assert any(i.check == "unique_match_ids" for i in report.fatal_issues)


def test_innings_referencing_unknown_match_is_fatal():
    report = validate_dataset([_match()], [_innings(match_id="does_not_exist")], [], [])
    assert not report.is_valid
    assert any(i.check == "innings_match_fk" for i in report.fatal_issues)


def test_delivery_referencing_unknown_innings_is_fatal():
    report = validate_dataset(
        [_match()], [_innings()], [_delivery(innings_number=99)], []
    )
    assert not report.is_valid
    assert any(i.check == "delivery_innings_fk" for i in report.fatal_issues)


def test_dismissal_referencing_unknown_delivery_is_fatal():
    bad_dismissal = Dismissal(
        match_id="m1",
        innings_number=1,
        delivery_id="does_not_exist",
        dismissal_index=0,
        kind="bowled",
        player_out="P1",
        fielders=[],
    )
    report = validate_dataset([_match()], [_innings()], [_delivery()], [bad_dismissal])
    assert not report.is_valid
    assert any(i.check == "dismissal_delivery_fk" for i in report.fatal_issues)


def test_negative_runs_is_fatal():
    report = validate_dataset(
        [_match()], [_innings()], [_delivery(batter_runs=-1, total_runs=-1)], []
    )
    assert not report.is_valid
    assert any(i.check == "non_negative_runs" for i in report.fatal_issues)


def test_duplicate_delivery_id_is_fatal():
    d1 = _delivery()
    d2 = _delivery(delivery_index=1, actual_delivery="0.2")  # same delivery_id as d1
    report = validate_dataset([_match()], [_innings(delivery_count=2, total_runs=2)], [d1, d2], [])
    assert not report.is_valid
    assert any(i.check == "unique_delivery_ids" for i in report.fatal_issues)


def test_non_sequential_delivery_index_is_fatal():
    d1 = _delivery(delivery_index=0)
    d2 = _delivery(delivery_id="m1_1_2", delivery_index=2)  # skips index 1
    report = validate_dataset([_match()], [_innings(delivery_count=2, total_runs=2)], [d1, d2], [])
    assert not report.is_valid
    assert any(i.check == "sequential_delivery_index" for i in report.fatal_issues)


def test_missing_batter_name_is_fatal():
    report = validate_dataset([_match()], [_innings()], [_delivery(batter="")], [])
    assert not report.is_valid
    assert any(i.check == "non_empty_player_names" for i in report.fatal_issues)


def test_innings_total_runs_mismatch_is_fatal():
    report = validate_dataset(
        [_match()], [_innings(total_runs=999)], [_delivery()], []
    )
    assert not report.is_valid
    assert any(i.check == "innings_total_runs_consistency" for i in report.fatal_issues)


def test_unrecognized_dismissal_kind_is_a_warning_not_fatal():
    dismissal = Dismissal(
        match_id="m1",
        innings_number=1,
        delivery_id="m1_1_0",
        dismissal_index=0,
        kind="some future dismissal kind",  # not observed in any Cricsheet pull so far ("timed out" now is: Phase 18)
        player_out="P1",
        fielders=[],
    )
    report = validate_dataset(
        [_match()], [_innings(total_wickets=1)], [_delivery(is_wicket=True)], [dismissal]
    )
    assert report.is_valid
    assert any(i.check == "known_dismissal_kind" for i in report.warnings)


def test_toss_winner_not_in_teams_is_fatal():
    report = validate_dataset([_match(toss_winner="Z")], [_innings()], [_delivery()], [])
    assert not report.is_valid
    assert any(i.check == "toss_winner_in_teams" for i in report.fatal_issues)
