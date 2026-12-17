"""Phase 18 Match Centre -- the pieces that need no dataset: format phases, dismissal
text, result lines, feed tags, the sync's international filter and the analysis store."""

import io
import json
import zipfile

import pytest

from ipl_intelligence.matchcentre.analysis import dismissal_text, result_line
from ipl_intelligence.matchcentre.formats import phase_key, phases_for
from ipl_intelligence.matchcentre.service import match_tags


# --- format phases ---------------------------------------------------------------------

def test_odi_phases_follow_the_recorded_powerplay():
    pp = [{"from": 0.1, "to": 9.6, "type": "mandatory"}, {"from": 10.1, "to": 39.6, "type": "mandatory"}]
    phases = phases_for("ODI", pp)
    assert [(p.key, p.first, p.last) for p in phases] == [("powerplay", 0, 9), ("middle", 10, 39), ("death", 40, None)]
    # A rain-shortened ODI whose recorded powerplay ended after 6 overs.
    short = phases_for("ODI", [{"from": 0.1, "to": 5.6, "type": "mandatory"}])
    assert short[0].last == 5 and short[1].first == 6
    assert phase_key(short, 6) == "middle" and phase_key(short, 45) == "death"


def test_t20_phases_fallback_and_recorded():
    assert [(p.first, p.last) for p in phases_for("T20")] == [(0, 5), (6, 14), (15, None)]
    assert phases_for("T20", [{"from": 0.1, "to": 3.6, "type": "mandatory"}])[0].last == 3
    assert phases_for("T20", is_super_over=True)[0].key == "super_over"


def test_test_phases_by_ball_age():
    phases = phases_for("Test")
    assert [p.key for p in phases] == ["new_ball", "old_ball", "second_new_ball"]
    assert phase_key(phases, 19) == "new_ball" and phase_key(phases, 20) == "old_ball" and phase_key(phases, 80) == "second_new_ball"


# --- scorecard text ---------------------------------------------------------------------

@pytest.mark.parametrize("kind, fielders, expected", [
    ("caught", ["PM Nevill"], "c PM Nevill b PM Siddle"),
    ("caught and bowled", [], "c & b PM Siddle"),
    ("bowled", [], "b PM Siddle"),
    ("lbw", [], "lbw b PM Siddle"),
    ("stumped", ["MS Dhoni"], "st MS Dhoni b PM Siddle"),
    ("run out", ["T Bavuma", "Q de Kock"], "run out (T Bavuma / Q de Kock)"),
    ("retired hurt", [], "retired hurt"),
    ("hit wicket", [], "hit wicket b PM Siddle"),
])
def test_dismissal_text(kind, fielders, expected):
    assert dismissal_text(kind, "PM Siddle", fielders) == expected


def _row(**kw):
    base = {"winner": None, "win_by_runs": None, "win_by_wickets": None, "win_by_innings": None, "result_special": None,
            "eliminator_winner": None, "dls_applied": False, "outcome_method": None}
    base.update(kw)
    return base


def test_result_lines():
    assert result_line(_row(winner="India", win_by_runs=1)) == ("India won by 1 run", "win")
    assert result_line(_row(winner="India", win_by_wickets=4, dls_applied=True)) == ("India won by 4 wickets (DLS method)", "win")
    assert result_line(_row(winner="South Africa", win_by_innings=1, win_by_runs=31)) == ("South Africa won by an innings and 31 runs", "win")
    assert result_line(_row(result_special="draw")) == ("Match drawn", "draw")
    assert result_line(_row(result_special="tie", eliminator_winner="South Africa")) == ("Match tied (South Africa won the Super Over)", "tie")
    assert result_line(_row(winner="Kenya", outcome_method="Awarded")) == ("Kenya were awarded the match", "win")
    assert result_line(_row(result_special="no result")) == ("No result", "no result")
    # pandas' NaN for a missing margin must never read as an innings victory.
    assert result_line(_row(winner="SA", win_by_runs=177, win_by_innings=float("nan")))[0] == "SA won by 177 runs"


# --- feed tags ---------------------------------------------------------------------------

def _inn(team, runs, wkts, balls, target_balls=None, so=False):
    return {"team": team, "runs": runs, "wkts": wkts, "balls": balls, "target_balls": target_balls, "so": so}


def test_tags_last_over_finish_and_big_chase():
    row = _row(winner="B", win_by_wickets=4) | {"format": "T20"}
    tags = match_tags(row, [_inn("A", 195, 6, 120), _inn("B", 196, 6, 116, target_balls=120)])
    assert "Last-over finish" in tags and "Big chase" in tags


def test_tags_margins_collapse_and_test_shapes():
    t20 = _row(winner="A", win_by_runs=90) | {"format": "T20"}
    assert match_tags(t20, [_inn("A", 210, 4, 120), _inn("B", 120, 10, 99, 120)]) == ["Big margin", "200+ total"]
    low = _row(winner="B", win_by_wickets=10) | {"format": "T20"}
    assert "Collapse to under 80" in match_tags(low, [_inn("A", 19, 10, 44), _inn("B", 23, 0, 5, 120)])
    test = _row(winner="A", win_by_innings=1, win_by_runs=31) | {"format": "Test"}
    tags = match_tags(test, [_inn("A", 600, 8, 900), _inn("B", 90, 10, 200), _inn("B", 479, 10, 700)])
    assert {"Innings victory", "Follow-on", "550+ total", "Collapse to under 100"} <= set(tags)
    assert "Big margin" not in tags  # an innings win is labelled as such, not by its run margin
    tie = _row(result_special="tie") | {"format": "T20"}
    assert {"Tied", "Super Over"} <= set(match_tags(tie, [_inn("A", 150, 5, 120), _inn("B", 150, 7, 120, 120), _inn("B", 10, 0, 6, so=True)]))


# --- sync filter -------------------------------------------------------------------------

def _zip(files: dict) -> zipfile.ZipFile:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, info in files.items():
            z.writestr(name, json.dumps({"info": info, "innings": []}))
    buf.seek(0)
    return zipfile.ZipFile(buf)


def test_sync_keeps_only_international_tests_odis_t20is(tmp_path):
    from ipl_intelligence.matchcentre.sync import select_international

    (tmp_path / "t20s").mkdir()
    (tmp_path / "t20s" / "3.json").write_text(json.dumps({"info": {"match_type": "T20", "team_type": "international", "v": 1}, "innings": []}))
    archive = _zip({
        "1.json": {"match_type": "Test", "team_type": "international"},
        "2.json": {"match_type": "T20", "team_type": "club"},          # IPL / BBL etc.
        "3.json": {"match_type": "T20", "team_type": "international", "v": 2},  # revised
        "4.json": {"match_type": "MDM", "team_type": "international"},  # not a format we analyse
        "README.txt": {},
    })
    r = select_international(archive, tmp_path)
    assert r.checked == 4 and r.skipped_other == 2
    assert r.added == {"Test": ["1"]} and r.revised == {"T20": ["3"]}
    assert (tmp_path / "tests" / "1.json").exists()
    assert r.changed_formats == ["T20", "Test"]
    again = select_international(archive, tmp_path)  # idempotent
    assert again.added == {} and again.revised == {}


def test_store_rejects_path_tricks(tmp_path):
    from ipl_intelligence.matchcentre.service import load_stored

    with pytest.raises(ValueError):
        load_stored("../secrets", tmp_path)
    assert load_stored("12345", tmp_path) is None


# --- sync status ("Last checked" on the page) ----------------------------------------------

def test_sync_records_newest_published_across_all_competitions(tmp_path):
    from ipl_intelligence.matchcentre.sync import select_international

    archive = _zip({
        "1.json": {"match_type": "T20", "team_type": "club", "dates": ["2026-10-31"]},
        "2.json": {"match_type": "ODI", "team_type": "international", "dates": ["2026-10-25"]},
    })
    assert select_international(archive, tmp_path).newest_published == "2026-10-31"


def test_sync_status_success_then_failure_keeps_last_good_facts(tmp_path, monkeypatch):
    from ipl_intelligence.matchcentre import sync as s

    good = s.SyncResult(checked=61, newest_published="2026-10-25", added={"T20": ["9"]})
    s.write_status(tmp_path, good)
    first = s.read_status(tmp_path)
    assert first["ok"] and first["newest_published"] == "2026-10-25" and first["added"] == 1
    assert first["last_success"] == first["last_checked"]

    def boom(*a, **k):
        raise OSError("network down")

    monkeypatch.setattr(s, "_sync", boom)
    with pytest.raises(OSError):
        s.sync(out_root=tmp_path)
    after = s.read_status(tmp_path)
    assert after["ok"] is False and "network down" in after["error"]
    assert after["newest_published"] == "2026-10-25" and after["last_success"] == first["last_success"]


def test_no_status_before_the_first_sync(tmp_path):
    from ipl_intelligence.matchcentre.sync import read_status

    assert read_status(tmp_path) is None
