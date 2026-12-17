"""Golden/reference validation for Phase 13 (Universal Search + Cricket Detective)
against the real local dataset. Every search count below is cross-checked against an
INDEPENDENT SQL query written directly over `innings_state`/`deliveries_resolved`
(not the search code), and specific results against real, documented IPL matches.
Same skip-if-absent pattern as every other golden test file."""

import random
import time
from pathlib import Path

import duckdb
import pytest

from ipl_intelligence.match_intelligence.match import build_match_intelligence, build_match_intelligence_batch
from ipl_intelligence.search import patterns
from ipl_intelligence.search.parser import parse, parse_refinement
from ipl_intelligence.search.service import run_search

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


def test_successful_180_plus_chases_count_matches_sql(con):
    expected = con.execute(
        "SELECT COUNT(*) FROM innings_state WHERE innings_number = 2 AND NOT is_super_over "
        "AND target_runs >= 180 AND rules_total_runs >= target_runs"
    ).fetchone()[0]
    r = run_search(question="Find successful 180+ chases", connection=con)
    assert r.total_count == expected > 100


def test_centuries_count_matches_sql(con):
    expected = con.execute(
        "SELECT COUNT(*) FROM (SELECT match_id, innings_number, batter_id, SUM(batter_runs) AS r FROM deliveries_resolved "
        "WHERE NOT is_super_over GROUP BY ALL HAVING r >= 100)"
    ).fetchone()[0]
    r = run_search(question="find innings with at least 100 runs", connection=con)
    assert r.total_count == expected
    assert r.items[0].summary.startswith("CH Gayle: 175*")  # the IPL record, 2013 vs Pune Warriors


def test_wickets_before_50_matches_sql(con):
    """Independent definition: the most wickets down on any delivery while the score
    was still below 50 (runs never decrease within an innings)."""
    expected = con.execute(
        """
        WITH w AS (
            SELECT d.match_id, d.innings_number,
                   COALESCE(MAX(d.innings_wickets_after_delivery) FILTER (WHERE d.innings_runs_after_delivery < 50), 0) AS wkts_before
            FROM deliveries_resolved d
            JOIN innings_state s ON s.match_id = d.match_id AND s.innings_number = d.innings_number
            WHERE NOT s.is_super_over AND d.innings_number IN (1, 2)
            GROUP BY d.match_id, d.innings_number
        )
        SELECT COUNT(DISTINCT match_id) FROM w WHERE wkts_before >= 4
        """
    ).fetchone()[0]
    r = run_search(question="find matches where 4 wickets fell before 50", connection=con)
    assert r.total_count == expected > 100


def test_season_2020_means_the_2020_21_season(con):
    r = run_search(question="find successful 180+ chases in 2020", connection=con)
    assert r.errors == [] and "season = 2020/21" in " ".join(r.interpretation.conditions_described)
    expected = con.execute(
        "SELECT COUNT(*) FROM innings_state s JOIN matches m USING (match_id) WHERE m.season_raw = '2020/21' AND s.innings_number = 2 "
        "AND NOT s.is_super_over AND s.target_runs >= 180 AND s.rules_total_runs >= s.target_runs"
    ).fetchone()[0]
    assert r.total_count == expected


def test_follow_up_refinements_narrow_consistently(con):
    q1 = parse("Find successful 180+ chases")
    q2 = parse_refinement("Only after 2020", q1)
    q3 = parse_refinement("Only RCB", q2)
    q4 = parse_refinement("Where 3 wickets fell before 50", q3)
    totals = [run_search(query=q, connection=con).total_count for q in (q1, q2, q3, q4)]
    assert totals[0] > totals[1] > totals[2] >= totals[3]
    expected_rcb = con.execute(
        "SELECT COUNT(*) FROM innings_state s JOIN matches m USING (match_id) WHERE s.innings_number = 2 AND NOT s.is_super_over "
        "AND s.target_runs >= 180 AND s.rules_total_runs >= s.target_runs AND CAST(m.start_date AS DATE) >= DATE '2021-01-01' "
        "AND s.batting_team IN ('Royal Challengers Bangalore', 'Royal Challengers Bengaluru')"
    ).fetchone()[0]
    assert totals[2] == expected_rcb


def test_mumbai_7_for_4_recovery_2017(con):
    """MI vs RCB, 14 April 2017: MI chasing 143 slumped to 7/4, then recovered and won
    (Pollard/Krunal Pandya) -- a real, well-documented collapse-and-recovery."""
    r = run_search(question="find matches where a team collapsed but recovered and won", connection=con)
    item = next(i for i in r.items if i.summary.startswith("Mumbai Indians: collapsed 7/0 → 7/4"))
    assert item.result == "won" and item.match_id is not None
    ev = r.evidence[item.evidence_ids[0]]
    assert ev["values"]["collapse_end_score"] == 7 and ev["values"]["collapse_end_wickets"] == 4


def test_de_villiers_kohli_229_partnership_matches_raw_deliveries(con):
    r = run_search(question="find century partnerships for rcb", connection=con)
    top = r.items[0]
    assert top.metrics[0].value == 229 and "AB de Villiers" in top.display_label and "V Kohli" in top.display_label
    raw = con.execute(
        """
        SELECT SUM(d.total_runs) FROM deliveries_resolved d
        JOIN players a ON a.player_id = d.batter_id
        JOIN players b ON b.player_id = d.non_striker_id
        WHERE d.match_id = ? AND d.innings_number = ?
          AND list_sort([a.display_name, b.display_name]) = ['AB de Villiers', 'V Kohli']
        """,
        [top.match_id, top.innings_number],
    ).fetchone()[0]
    assert raw == 229


def test_detective_collapses_verified_against_raw_deliveries(con):
    """For a sample of real collapse results, re-derive the reported score states
    straight from `deliveries_resolved`."""
    r = run_search(query=parse("find matches with a collapse").model_copy(update={"limit": 25}), connection=con)
    assert r.total_count > 500
    for item in r.items:
        ev = r.evidence[item.evidence_ids[0]]["values"]
        start_over, end_over = r.evidence[item.evidence_ids[0]]["over_range"]
        rows = con.execute(
            "SELECT over_number, innings_runs_after_delivery, innings_wickets_after_delivery FROM deliveries_resolved "
            "WHERE match_id = ? AND innings_number = ? ORDER BY delivery_index", [item.match_id, item.innings_number],
        ).fetchall()
        # the collapse's end state appears in this innings, inside the reported overs
        assert any(o == end_over and s == ev["end_score"] and w == ev["end_wickets"] for o, s, w in rows)
        # the start state is the state immediately before a wicket inside the start over
        assert any(s == ev["start_score"] and w == ev["start_wickets"] for o, s, w in rows if o <= start_over) or (ev["start_score"], ev["start_wickets"]) == (0, 0)
        assert ev["end_wickets"] - ev["start_wickets"] == ev["wickets_lost"] >= 4
        assert ev["end_score"] - ev["start_score"] == ev["runs_added"] <= 25


def test_batched_match_intelligence_equals_single_builder(con):
    """The Detective's batched reconstruction must be indistinguishable from Phase 8's
    per-match builder (except the documented top_scorer/top_bowler omission) --
    including every super-over match and a sample of DLS matches."""
    ids = [r[0] for r in con.execute("SELECT match_id FROM matches ORDER BY match_id").fetchall()]
    super_over = [r[0] for r in con.execute("SELECT DISTINCT match_id FROM innings_state WHERE is_super_over").fetchall()]
    dls = [r[0] for r in con.execute("SELECT match_id FROM matches WHERE dls_applied ORDER BY match_id LIMIT 8").fetchall()]
    sample = sorted(set(random.Random(13).sample(ids, 25) + super_over + dls))
    batch = build_match_intelligence_batch(sample, con)
    for match_id in sample:
        single = build_match_intelligence(match_id, connection=con).model_dump()
        for inn in single["innings"]:
            inn["top_scorer"] = inn["top_bowler"] = None
        assert batch[match_id].model_dump() == single, match_id


def test_warm_detective_scan_is_interactive(con):
    """Performance guard (generous bound; measured ~1-4ms per pattern when warm)."""
    patterns.warm_fact_cache(con)
    ids = [r[0] for r in con.execute("SELECT match_id FROM matches").fetchall()]
    start = time.perf_counter()
    for pattern in patterns.PatternType:
        patterns.scan_patterns(pattern, ids, con)
    assert time.perf_counter() - start < 2.0
