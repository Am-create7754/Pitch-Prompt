"""Unit tests for ipl_intelligence.ingestion.parse against the synthetic fixtures in
tests/fixtures/synthetic_matches/, which mirror the real Cricsheet IPL JSON schema
confirmed during Phase 1 inspection (docs/DATA_MODEL.md).
"""

import json
from pathlib import Path

import pytest

from ipl_intelligence.ingestion.parse import MatchParseError, parse_match_file

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic_matches"


def test_normal_match_extras_are_preserved_as_a_breakdown():
    parsed = parse_match_file(FIXTURES_DIR / "normal_match.json")
    wide = next(d for d in parsed.deliveries if d.wides is not None)
    assert wide.wides == 1
    assert wide.extras_total == 1
    assert wide.batter_runs == 0

    legbye = next(d for d in parsed.deliveries if d.legbyes is not None)
    assert legbye.legbyes == 1

    compound = next(d for d in parsed.deliveries if d.noballs is not None and d.byes is not None)
    assert compound.noballs == 1
    assert compound.byes == 2
    assert compound.extras_total == 3


def test_normal_match_wickets_and_dismissal_kinds_extracted():
    parsed = parse_match_file(FIXTURES_DIR / "normal_match.json")
    kinds = {d.kind for d in parsed.dismissals}
    assert kinds == {"bowled", "run out", "caught", "lbw"}

    run_out = next(d for d in parsed.dismissals if d.kind == "run out")
    assert run_out.player_out == "E Player"
    assert run_out.fielders == ["B Player"]

    deliveries_with_wickets = [d for d in parsed.deliveries if d.is_wicket]
    assert len(deliveries_with_wickets) == len(parsed.dismissals)


def test_normal_match_has_two_innings_with_stable_delivery_ids():
    parsed = parse_match_file(FIXTURES_DIR / "normal_match.json")
    assert [i.innings_number for i in parsed.innings] == [1, 2]

    innings_1_deliveries = [d for d in parsed.deliveries if d.innings_number == 1]
    innings_1_ids = [d.delivery_id for d in innings_1_deliveries]
    assert len(innings_1_ids) == len(set(innings_1_ids))  # globally unique per innings
    assert [d.delivery_index for d in innings_1_deliveries] == list(range(len(innings_1_deliveries)))
    assert innings_1_ids[0] == "normal_match_1_0"


def test_normal_match_missing_city_is_none_not_fabricated():
    parsed = parse_match_file(FIXTURES_DIR / "normal_match.json")
    assert parsed.match.city is None


def test_normal_match_non_boundary_flag_preserved():
    parsed = parse_match_file(FIXTURES_DIR / "normal_match.json")
    non_boundary_deliveries = [d for d in parsed.deliveries if d.non_boundary]
    assert len(non_boundary_deliveries) == 1
    assert non_boundary_deliveries[0].total_runs == 4


def test_super_over_match_has_four_innings_and_multiple_super_overs_flagged():
    parsed = parse_match_file(FIXTURES_DIR / "super_over_match.json")
    assert [i.innings_number for i in parsed.innings] == [1, 2, 3, 4]
    assert [i.is_super_over for i in parsed.innings] == [False, False, True, True]
    assert parsed.match.result_special == "tie"
    assert parsed.match.eliminator_winner == "Beta Titans"
    assert parsed.match.winner is None


def test_dls_match_flagged_and_target_preserved():
    parsed = parse_match_file(FIXTURES_DIR / "dls_match.json")
    assert parsed.match.dls_applied is True
    second_innings = next(i for i in parsed.innings if i.innings_number == 2)
    assert second_innings.target_runs == 5
    assert second_innings.target_overs == 6
    # Two source dates (rain delay to the next day) must both be preserved.
    assert len(parsed.match.dates) == 2


def test_season_span_string_preserved_with_derived_start_year():
    parsed = parse_match_file(FIXTURES_DIR / "dls_match.json")
    assert parsed.match.season_raw == "2022/23"
    assert parsed.match.season_start_year == 2022


def test_malformed_source_missing_required_key_raises_clear_error(tmp_path):
    bad_file = tmp_path / "9999999.json"
    bad_file.write_text(json.dumps({"meta": {"data_version": "1.2.0"}, "info": {}}), encoding="utf-8")
    with pytest.raises(MatchParseError, match="9999999.json"):
        parse_match_file(bad_file)


def test_malformed_source_not_json_raises_clear_error(tmp_path):
    bad_file = tmp_path / "9999998.json"
    bad_file.write_text("not json at all {{{", encoding="utf-8")
    with pytest.raises(MatchParseError):
        parse_match_file(bad_file)


def test_missing_optional_fields_do_not_crash_parsing():
    # super_over_match.json intentionally omits info.city on none of its own but
    # exercises optional event.stage / match_number absence by using match_number only;
    # explicitly build a minimal in-memory variant missing player_of_match and city.
    minimal = {
        "meta": {"data_version": "1.2.0"},
        "info": {
            "balls_per_over": 6,
            "dates": ["2023-01-01"],
            "event": {"name": "Minimal League"},
            "gender": "male",
            "match_type": "T20",
            "outcome": {"result": "no result"},
            "overs": 20,
            "players": {"X": ["P1"], "Y": ["P2"]},
            "registry": {"people": {"P1": "id1", "P2": "id2"}},
            "season": 2023,
            "team_type": "club",
            "teams": ["X", "Y"],
            "toss": {"decision": "bat", "winner": "X"},
            "venue": "Nowhere Ground",
        },
        "innings": [],
    }
    from ipl_intelligence.ingestion.parse import _parse_loaded

    parsed = _parse_loaded(minimal, Path("9999997.json"))
    assert parsed.match.city is None
    assert parsed.match.player_of_match == []
    assert parsed.match.match_number is None
    assert parsed.match.stage is None
    assert parsed.match.winner is None
    assert parsed.match.result_special == "no result"
