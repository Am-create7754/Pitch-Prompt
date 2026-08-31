"""Golden/reference validation for Phase 8 (`match_intelligence`) against several real
IPL matches from the local dataset, chosen to cover distinct scenarios (this phase's
requirement 35): a high-scoring successful chase, a failed chase with a major
collapse, a DLS-adjusted match, a Super Over/tie match, and a low-scoring match. Same
skip-if-absent pattern as every other golden test file. Every reconstructed value is
cross-checked either against an internal invariant (partnership runs sum to the final
score, over-state cumulative totals match `innings_state`) or a real, independently
documented IPL fact.
"""

from pathlib import Path

import duckdb
import pytest

from ipl_intelligence.match_intelligence.collapses import detect_collapses
from ipl_intelligence.match_intelligence.match import build_match_intelligence
from ipl_intelligence.match_intelligence.models import CollapseCriteria
from ipl_intelligence.match_intelligence.state import reconstruct_innings_deliveries

DB_PATH = Path("data/processed/ipl.duckdb")

pytestmark = pytest.mark.skipif(
    not DB_PATH.exists()
    or not duckdb.connect(str(DB_PATH), read_only=True).execute(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = 'deliveries_resolved'"
    ).fetchone()[0],
    reason="Real processed + analytics-built dataset not present locally -- run "
    "`python -m ipl_intelligence.ingestion --download`, `python -m ipl_intelligence.rules`, "
    "then `python -m ipl_intelligence.analytics build` first.",
)


@pytest.fixture(scope="module")
def con():
    connection = duckdb.connect(str(DB_PATH), read_only=True)
    yield connection
    connection.close()


def _assert_partnership_runs_sum_to_final_score(mi, innings_number):
    innings = next(i for i in mi.innings if i.innings_number == innings_number)
    partnership_total = sum(p.runs for p in mi.partnerships if p.innings_number == innings_number)
    assert partnership_total == innings.runs


# 1. Major collapse / failed chase -- SRH 207/4 vs RCB, RCB collapse from 154/5 to 172 all out.
def test_major_collapse_failed_chase(con):
    mi = build_match_intelligence("1082591", connection=con)
    assert mi.teams == ["Sunrisers Hyderabad", "Royal Challengers Bangalore"]
    assert mi.winner == "Sunrisers Hyderabad"
    assert mi.innings[0].runs == 207 and mi.innings[0].wickets == 4
    assert mi.innings[1].runs == 172 and mi.innings[1].wickets == 10
    assert mi.innings[1].is_chase and mi.innings[1].chase_successful is False
    _assert_partnership_runs_sum_to_final_score(mi, 1)
    _assert_partnership_runs_sum_to_final_score(mi, 2)

    collapses = detect_collapses(reconstruct_innings_deliveries("1082591", 2, con), CollapseCriteria(min_wickets=5, max_runs=20))
    assert len(collapses) == 1
    assert collapses[0].start_score == 154
    assert collapses[0].end_score == 172
    assert collapses[0].wickets_lost == 5


# 2. High-scoring successful chase.
def test_high_scoring_successful_chase(con):
    mi = build_match_intelligence("1529278", connection=con)
    chase = next(i for i in mi.innings if i.is_chase)
    assert chase.runs == 265
    assert chase.chase_successful is True
    assert mi.chase_pressure  # pressure evidence reconstructed for the chase
    assert mi.chase_pressure[-1].runs_required == 0
    _assert_partnership_runs_sum_to_final_score(mi, chase.innings_number)


# 3. DLS-adjusted match -- target correctly reconstructed from Cricsheet's own revised target.
def test_dls_adjusted_match(con):
    mi = build_match_intelligence("1082648", connection=con)
    assert mi.dls_applied is True
    chase = next(i for i in mi.innings if i.is_chase)
    assert chase.target_runs == 48
    assert chase.target_legal_balls == 36  # 6.0 revised overs, not the original 20
    assert chase.chase_successful is True


# 4. Super Over / tie match.
def test_super_over_tie_match(con):
    mi = build_match_intelligence("1082625", connection=con)
    assert mi.result_special == "tie"
    assert len(mi.innings) == 4  # 2 regulation + 2 Super Over innings
    super_over_innings = [i for i in mi.innings if i.is_super_over]
    assert len(super_over_innings) == 2
    regulation = [i for i in mi.innings if not i.is_super_over]
    assert regulation[0].runs == regulation[1].runs == 153  # the tied regulation score


# 5. Low-scoring match.
def test_low_scoring_match(con):
    mi = build_match_intelligence("1082626", connection=con)
    assert mi.innings[0].runs == 67
    assert mi.innings[1].runs == 68
    assert mi.innings[1].chase_successful is True
    _assert_partnership_runs_sum_to_final_score(mi, 1)


# 6. Cross-match invariant: over_states' cumulative totals always match `innings_state`.
@pytest.mark.parametrize("match_id", ["1082591", "1529278", "1082648", "1082625", "1082626"])
def test_over_states_cumulative_totals_match_innings_state(con, match_id):
    mi = build_match_intelligence(match_id, connection=con)
    for innings in mi.innings:
        overs = [o for o in mi.over_states if o.innings_number == innings.innings_number]
        if not overs:
            continue
        assert overs[-1].cumulative_runs == innings.runs
        assert overs[-1].cumulative_wickets == innings.wickets
        assert overs[-1].cumulative_legal_balls == innings.legal_balls_bowled
