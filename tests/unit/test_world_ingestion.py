"""Phase 18: the Cricsheet parser on Test / ODI shapes confirmed by inspecting the real
international archives (no `info.overs` in Tests, declarations, innings-level penalty
runs, recorded powerplays, outcome methods)."""

import json

from ipl_intelligence.ingestion.parse import parse_match_file


def _match(tmp_path, *, match_type, info_extra=None, innings=None, outcome=None):
    info = {
        "balls_per_over": 6, "dates": ["2016-11-03", "2016-11-04"], "gender": "male", "match_type": match_type,
        "match_type_number": 2234, "season": "2016/17", "team_type": "international", "teams": ["Australia", "South Africa"],
        "toss": {"winner": "Australia", "decision": "bat"}, "venue": "Perth Stadium, Perth",
        "outcome": outcome or {"winner": "South Africa", "by": {"runs": 177}},
        "registry": {"people": {"A": "p1", "B": "p2", "C": "p3"}},
    }
    info.update(info_extra or {})
    ball = {"batter": "A", "non_striker": "B", "bowler": "C", "runs": {"batter": 4, "extras": 0, "total": 4}}
    raw = {"meta": {"data_version": "1.2.0"}, "info": info,
           "innings": innings or [{"team": "Australia", "overs": [{"over": 0, "deliveries": [ball]}]}]}
    path = tmp_path / "999.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    return parse_match_file(path)


def test_test_match_without_overs_declared_and_penalty_runs(tmp_path):
    ball = {"batter": "A", "non_striker": "B", "bowler": "C", "runs": {"batter": 1, "extras": 0, "total": 1}}
    innings = [
        {"team": "Australia", "overs": [{"over": 0, "deliveries": [ball]}], "declared": True},
        {"team": "South Africa", "overs": [{"over": 0, "deliveries": [ball]}], "penalty_runs": {"pre": 5}},
    ]
    pm = _match(tmp_path, match_type="Test", innings=innings)
    assert pm.match.overs_scheduled is None and pm.match.match_type_number == 2234
    assert pm.innings[0].declared is True and pm.innings[1].declared is False
    assert pm.innings[1].penalty_runs_pre == 5 and pm.innings[1].penalty_runs_post == 0
    assert pm.innings[1].total_runs == 1  # penalty runs are not on any delivery


def test_innings_victory(tmp_path):
    pm = _match(tmp_path, match_type="Test", outcome={"winner": "Australia", "by": {"innings": 1, "runs": 46}})
    assert pm.match.win_by_innings == 1 and pm.match.win_by_runs == 46


def test_draw_and_awarded_outcomes(tmp_path):
    pm = _match(tmp_path, match_type="Test", outcome={"result": "draw"})
    assert pm.match.result_special == "draw" and pm.match.winner is None
    pm = _match(tmp_path, match_type="T20", info_extra={"overs": 20}, outcome={"winner": "Australia", "method": "Awarded"})
    assert pm.match.outcome_method == "Awarded" and pm.match.dls_applied is False


def test_limited_overs_powerplays_are_kept(tmp_path):
    pp = [{"from": 0.1, "to": 9.6, "type": "mandatory"}, {"from": 10.1, "to": 39.6, "type": "mandatory"}]
    ball = {"batter": "A", "non_striker": "B", "bowler": "C", "runs": {"batter": 0, "extras": 0, "total": 0}}
    pm = _match(tmp_path, match_type="ODI", info_extra={"overs": 50},
                innings=[{"team": "Australia", "overs": [{"over": 0, "deliveries": [ball]}], "powerplays": pp}])
    assert pm.match.overs_scheduled == 50 and pm.innings[0].powerplays == pp
