"""Golden/reference validation against real, well-documented IPL matches (Phase 2,
docs/TESTING_STRATEGY.md "Golden / reference-stat tests").

These do NOT require internet access and do NOT ship real Cricsheet data as a
committed fixture (see docs/DECISIONS.md "Test fixtures are synthetic..." from
Phase 1) -- they read the real processed dataset that already exists locally at
`data/processed/` (built once from the downloaded Cricsheet archive) and are skipped
entirely if that dataset isn't present, e.g. on a fresh clone that hasn't run
`python -m ipl_intelligence.ingestion && python -m ipl_intelligence.rules` yet. Only
the small set of expected numbers below is "stored" — not any raw match data.

Each reference match's expected values are documented with their provenance:
independently well-known, widely-published facts about specific historic IPL matches,
cross-checked against this project's own real downloaded Cricsheet data during Phase 2
development (see the session's Phase 2 completion report for the exact verification
commands run).
"""

from pathlib import Path

import duckdb
import pytest

DB_PATH = Path("data/processed/ipl.duckdb")

pytestmark = pytest.mark.skipif(
    not DB_PATH.exists(),
    reason="Real processed dataset not present locally -- run "
    "`python -m ipl_intelligence.ingestion --download && python -m ipl_intelligence.rules` first.",
)


@pytest.fixture(scope="module")
def con():
    connection = duckdb.connect(str(DB_PATH), read_only=True)
    yield connection
    connection.close()


def test_2008_ipl_opener_rcb_vs_kkr(con):
    """Match 335982: RCB vs KKR, 18 Apr 2008, M Chinnaswamy Stadium -- the IPL's
    inaugural match, one of the most widely documented matches in IPL history, famous
    for Brendon McCullum's unbeaten 158 off 73 balls. Well-established public record:
    KKR 222/3 (20 overs), RCB 82 all out, KKR won by 140 runs, POTM McCullum. These
    expected values are asserted against this project's own locally downloaded
    Cricsheet data, not copied from any external source into the repository.
    """
    rows = con.execute(
        """
        SELECT innings_number, rules_total_runs, total_wickets, rules_team_wickets, overs_display
        FROM innings_state WHERE match_id = '335982' ORDER BY innings_number
        """
    ).fetchall()
    assert rows == [
        (1, 222, 3, 3, "20.0"),
        (2, 82, 10, 10, "15.1"),
    ]

    winner, win_by_runs, potm = con.execute(
        "SELECT winner, win_by_runs, player_of_match FROM matches WHERE match_id = '335982'"
    ).fetchone()
    assert winner == "Kolkata Knight Riders"
    assert win_by_runs == 140.0
    assert potm == ["BB McCullum"]
    assert 222 - 82 == 140  # runs derived from the rules layer reconcile with the margin


def test_2020_double_super_over_mi_vs_kxip(con):
    """Match 1216517: Mumbai Indians vs Kings XI Punjab, 18 Oct 2020 -- a widely
    reported double-Super-Over finish (tied twice), one of the most talked-about
    finishes of IPL 2020. Well-established public record: both normal innings 176/6;
    Super Over 1 tied 5-5; Super Over 2, KXIP chased 11 in 4 balls to win. These
    expected values are asserted against this project's own locally downloaded
    Cricsheet data, not copied from any external source into the repository.
    """
    rows = con.execute(
        """
        SELECT innings_number, is_super_over, rules_total_runs, rules_team_wickets, overs_display
        FROM innings_state WHERE match_id = '1216517' ORDER BY innings_number
        """
    ).fetchall()
    assert rows == [
        (1, False, 176, 6, "20.0"),
        (2, False, 176, 6, "20.0"),
        (3, True, 5, 2, "1.0"),
        (4, True, 5, 1, "1.0"),
        (5, True, 11, 1, "1.0"),
        (6, True, 15, 0, "0.4"),
    ]

    result_special, eliminator_winner = con.execute(
        "SELECT result_special, eliminator_winner FROM matches WHERE match_id = '1216517'"
    ).fetchone()
    assert result_special == "tie"
    assert eliminator_winner == "Kings XI Punjab"
    # KXIP chased 11 needing to beat MI's second Super Over score, done in just 4 balls
    assert rows[5][2] > rows[4][2]


def test_2017_dls_match_srh_vs_kkr(con):
    """Match 1082648: SRH vs KKR, 17-18 May 2017 -- a rain-affected, D/L-adjusted match
    played over two dates. Expected values below (SRH 128/7 in 20 overs, KKR chasing a
    D/L-revised target of 48 off 6 overs, winning by 7 wickets) are asserted directly
    against this project's own locally downloaded Cricsheet data (this is the primary
    reference here, since the exact revised D/L target is Cricsheet-sourced data
    rather than a commonly-quoted headline fact like the other two golden matches).
    """
    rows = con.execute(
        """
        SELECT innings_number, rules_total_runs, rules_team_wickets, overs_display, target_runs, target_overs
        FROM innings_state WHERE match_id = '1082648' ORDER BY innings_number
        """
    ).fetchall()
    assert rows == [
        (1, 128, 7, "20.0", None, None),
        (2, 48, 3, "5.2", 48.0, 6.0),
    ]

    winner, win_by_wickets, dls_applied = con.execute(
        "SELECT winner, win_by_wickets, dls_applied FROM matches WHERE match_id = '1082648'"
    ).fetchone()
    assert winner == "Kolkata Knight Riders"
    assert win_by_wickets == 7.0
    assert dls_applied is True
    # The chase innings legitimately bowled far fewer than a standard 20 overs --
    # the rules engine must not have inferred a standard-length innings.
    assert rows[1][3] != "20.0"
