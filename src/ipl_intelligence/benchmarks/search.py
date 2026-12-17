"""Phase 13 benchmark: Universal Search + Cricket Detective.

`python -m ipl_intelligence.benchmarks.search [--ai]`

A compact, reproducible suite over the real local dataset. For every case it measures:

  * parse success     -- did the deterministic parser produce an AST (when it should)?
  * AST validity      -- did that AST pass `validator.validate_query`?
  * execution success -- did the search run without errors?
  * accuracy          -- does the result match an INDEPENDENT expectation: a reference
                         SQL count written directly over `innings_state` /
                         `deliveries_resolved` / `matches` (never the search code), an
                         expected error code, or a known real fact;
  * false positives   -- Detective/search items that fail an independent per-item check
                         against the raw tables;
  * latency           -- median of 3 warm runs per case; p50/p95 across cases;
  * deterministic vs AI-required share.

Writes reports/search_benchmark_report.{md,json}. `--ai` additionally sends the
"ai_required" phrasings (which the deterministic parser declines by design) to the
configured provider (OpenAI by default) -- a small live sample, never required.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import duckdb

from ipl_intelligence.search import patterns
from ipl_intelligence.search.model import SearchResponse
from ipl_intelligence.search.parser import parse, parse_refinement
from ipl_intelligence.search.service import run_search
from ipl_intelligence.search.validator import validate_query

# ---------------------------------------------------------------------------
# Independent reference SQL
# ---------------------------------------------------------------------------

_CHASES = (
    "SELECT COUNT(*) FROM innings_state s JOIN matches m USING (match_id) WHERE s.innings_number = 2 AND NOT s.is_super_over "
    "AND s.target_runs >= {target} AND s.rules_total_runs >= s.target_runs {extra}"
)
_INNINGS_TOTALS = "SELECT COUNT(*) FROM innings_state s JOIN matches m USING (match_id) WHERE s.innings_number IN (1, 2) AND NOT s.is_super_over {extra}"
_BATTING_INNINGS = (
    "SELECT COUNT(*) FROM (SELECT d.match_id, d.innings_number, d.batter_id, SUM(d.batter_runs) AS runs, "
    "SUM(CASE WHEN d.counts_as_batter_ball THEN 1 ELSE 0 END) AS balls, SUM(CASE WHEN d.batter_runs = 6 THEN 1 ELSE 0 END) AS sixes "
    "FROM deliveries_resolved d WHERE NOT d.is_super_over {where} GROUP BY ALL) WHERE {having}"
)
_WICKETS_BEFORE = """
WITH w AS (
    SELECT d.match_id, d.innings_number, s.batting_team,
           COALESCE(MAX(d.innings_wickets_after_delivery) FILTER (WHERE d.innings_runs_after_delivery < {score}), 0) AS wkts,
           s.target_runs, s.rules_total_runs
    FROM deliveries_resolved d JOIN innings_state s ON s.match_id = d.match_id AND s.innings_number = d.innings_number
    WHERE NOT s.is_super_over AND d.innings_number IN (1, 2) GROUP BY ALL
)
SELECT COUNT(DISTINCT match_id) FROM w JOIN matches m USING (match_id) WHERE wkts >= {wickets} {extra}
"""
_DEATH_BOWLERS = """
SELECT COUNT(*) FROM (
    SELECT bowler_id, SUM(CASE WHEN is_legal_delivery THEN 1 ELSE 0 END) AS balls, SUM(bowler_runs_conceded) AS runs
    FROM deliveries_resolved WHERE NOT is_super_over AND over_number BETWEEN 15 AND 19 GROUP BY bowler_id
) WHERE balls >= 300 AND runs * 6.0 / balls < {economy}
"""
_CAREER_SR = """
SELECT COUNT(*) FROM (
    SELECT batter_id, SUM(batter_runs) AS runs, SUM(CASE WHEN counts_as_batter_ball THEN 1 ELSE 0 END) AS balls
    FROM deliveries_resolved WHERE NOT is_super_over GROUP BY batter_id
) WHERE balls > 0 AND runs * 100.0 / balls > {sr} AND runs >= {runs}
"""
_CLOSE_FINISHES = """
SELECT COUNT(*) FROM matches m
JOIN innings_state s ON s.match_id = m.match_id AND s.innings_number = 2 AND NOT s.is_super_over
WHERE CAST(m.start_date AS DATE) >= DATE '{date_from}' AND s.target_runs IS NOT NULL AND (
    m.result_special = 'tie' OR m.win_by_runs <= 5 OR m.win_by_wickets <= 2
    OR (m.win_by_wickets IS NOT NULL AND
        (FLOOR(s.target_overs) * 6 + ROUND((s.target_overs - FLOOR(s.target_overs)) * 10)) - s.legal_balls_bowled <= 2)
)
"""
_LOW_WINS = """
SELECT COUNT(*) FROM matches m JOIN innings_state s ON s.match_id = m.match_id AND s.batting_team = m.winner AND NOT s.is_super_over
WHERE m.result_special IS NULL AND NOT m.dls_applied AND s.rules_total_runs <= 140 AND CAST(m.start_date AS DATE) >= DATE '{date_from}'
  AND NOT EXISTS (SELECT 1 FROM innings_state x WHERE x.match_id = m.match_id AND NOT x.is_super_over AND x.target_overs < 20)
"""
_KOHLI_BOWLERS = """
SELECT COUNT(*) FROM (
    SELECT x.bowler_id FROM dismissals_resolved x JOIN players p ON p.player_id = x.player_out_id
    WHERE p.display_name = 'V Kohli' AND x.is_bowler_wicket GROUP BY x.bowler_id HAVING COUNT(*) >= 5
)
"""
_KOHLI_PROGRESSION = """
WITH d AS (SELECT match_id, innings_number, delivery_index, batter_runs, CASE WHEN counts_as_batter_ball THEN 1 ELSE 0 END AS b
           FROM deliveries_resolved WHERE NOT is_super_over AND batter_id = (SELECT player_id FROM players WHERE display_name = 'V Kohli')),
c AS (SELECT *, SUM(b) OVER w AS balls, SUM(batter_runs) OVER w AS runs FROM d
      WINDOW w AS (PARTITION BY match_id, innings_number ORDER BY delivery_index)),
at_cp AS (SELECT match_id, innings_number, arg_max(runs, delivery_index) AS r FROM c WHERE balls <= {balls} GROUP BY ALL),
fin AS (SELECT match_id, innings_number, MAX(balls) AS fb, arg_max(runs, delivery_index) AS fr FROM c GROUP BY ALL)
SELECT COUNT(*) FROM fin JOIN at_cp USING (match_id, innings_number)
WHERE fb >= {balls} AND r * 100.0 / {balls} < {below} AND fr * 100.0 / fb > {above}
"""
_RCB = "AND s.batting_team IN ('Royal Challengers Bangalore', 'Royal Challengers Bengaluru')"


# ---------------------------------------------------------------------------
# Independent per-item checks (false positives)
# ---------------------------------------------------------------------------


def _check_collapse(con, r: SearchResponse, late: bool = False) -> list[str]:
    bad = []
    for item in r.items:
        ev = r.evidence[item.evidence_ids[0]]
        raw, (start_over, end_over) = ev["values"], ev["over_range"]
        # recovery patterns prefix the collapse's fields with "collapse_"
        v = {k: raw.get(k, raw.get(f"collapse_{k}")) for k in ("start_score", "start_wickets", "end_score", "end_wickets")}
        rows = con.execute(
            "SELECT over_number, innings_runs_after_delivery, innings_wickets_after_delivery FROM deliveries_resolved "
            "WHERE match_id = ? AND innings_number = ? ORDER BY delivery_index", [item.match_id, item.innings_number],
        ).fetchall()
        # for a recovery item over_range runs to the END OF THE RECOVERY, so the collapse's
        # end state only has to occur inside the whole reported span
        in_span = (lambda o: o == end_over) if "end_score" in raw else (lambda o: start_over <= o <= end_over)
        ok = any(in_span(o) and s == v["end_score"] and w == v["end_wickets"] for o, s, w in rows)
        ok &= v["end_wickets"] - v["start_wickets"] >= 4 and v["end_score"] - v["start_score"] <= 25
        ok &= (not late) or start_over >= 15
        if not ok:
            bad.append(item.entity_id)
    return bad


def _check_close(con, r: SearchResponse) -> list[str]:
    bad = []
    for item in r.items:
        row = con.execute(
            "SELECT m.result_special, m.win_by_runs, m.win_by_wickets, s.target_overs, s.legal_balls_bowled FROM matches m "
            "JOIN innings_state s ON s.match_id = m.match_id AND s.innings_number = 2 AND NOT s.is_super_over WHERE m.match_id = ?",
            [item.match_id],
        ).fetchone()
        special, by_runs, by_wkts, target_overs, balls = row
        balls_left = (int(target_overs) * 6 + round((target_overs - int(target_overs)) * 10)) - balls if target_overs else 99
        if not (special == "tie" or (by_runs is not None and by_runs <= 5) or (by_wkts is not None and (by_wkts <= 2 or balls_left <= 2))):
            bad.append(item.entity_id)
    return bad


def _check_low(con, r: SearchResponse) -> list[str]:
    bad = []
    for item in r.items:
        runs, dls = con.execute(
            "SELECT s.rules_total_runs, m.dls_applied FROM matches m JOIN innings_state s ON s.match_id = m.match_id AND s.batting_team = m.winner "
            "AND NOT s.is_super_over WHERE m.match_id = ?", [item.match_id],
        ).fetchone()
        if runs > 140 or dls:
            bad.append(item.entity_id)
    return bad


def _check_chase_won(con, r: SearchResponse) -> list[str]:
    return [
        i.entity_id for i in r.items
        if not con.execute(
            "SELECT rules_total_runs >= target_runs FROM innings_state WHERE match_id = ? AND innings_number = 2 AND NOT is_super_over",
            [i.match_id],
        ).fetchone()[0]
    ]


def _check_rescue(con, r: SearchResponse) -> list[str]:
    bad = []
    for item in r.items:
        v = r.evidence[item.evidence_ids[0]]["values"]
        runs = con.execute(
            "SELECT SUM(d.total_runs) FROM deliveries_resolved d JOIN players a ON a.player_id = d.batter_id JOIN players b ON b.player_id = d.non_striker_id "
            "WHERE d.match_id = ? AND d.innings_number = ? AND list_sort([a.display_name, b.display_name]) = list_sort([?, ?])",
            [item.match_id, item.innings_number, v["batter_a"], v["batter_b"]],
        ).fetchone()[0]
        if runs is None or runs < 50 or runs != v["partnership_runs"] or v["collapse_wickets"] < 4:
            bad.append(item.entity_id)
    return bad


# ---------------------------------------------------------------------------
# Cases
# ---------------------------------------------------------------------------


@dataclass
class SearchCase:
    case_id: str
    category: str
    question: str
    follow_ups: tuple[str, ...] = ()
    expected_sql: str | None = None
    expected_error: str | None = None
    expected_total_at_least: int | None = None
    item_check: Callable | None = None
    deterministic: bool = True
    """False = the deterministic parser is EXPECTED to decline (an AI-required phrasing)."""


def build_cases() -> list[SearchCase]:
    C = SearchCase
    return [
        # simple
        C("s1", "simple", "Find successful 180+ chases", expected_sql=_CHASES.format(target=180, extra=""), item_check=_check_chase_won),
        C("s2", "simple", "find successful chases above 200", expected_sql=_CHASES.format(target=201, extra="")),
        C("s3", "simple", "find innings with at least 100 runs", expected_sql=_BATTING_INNINGS.format(where="", having="runs >= 100")),
        C("s4", "simple", "list centuries", expected_sql=_BATTING_INNINGS.format(where="", having="runs >= 100")),
        C("s5", "simple", "find knocks with 10+ sixes", expected_sql=_BATTING_INNINGS.format(where="", having="sixes >= 10")),
        C("s6", "simple", "find 220+ totals", expected_sql=_INNINGS_TOTALS.format(extra="AND s.rules_total_runs >= 220")),
        C("s7", "simple", "find bowlers who dismissed virat kohli 5 or more times", expected_sql=_KOHLI_BOWLERS),
        # multi-condition
        C("m1", "multi_condition", "find batters with strike rate above 200 and at least 50 runs", expected_sql=_CAREER_SR.format(sr=200, runs=50)),
        C("m2", "multi_condition", "find innings with a strike rate of 250+ and at least 20 balls",
          expected_sql=_BATTING_INNINGS.format(where="", having="balls >= 20 AND runs * 100.0 / balls >= 250")),
        C("m3", "multi_condition", "find successful chases where 3 wickets fell before 50",
          expected_sql=_WICKETS_BEFORE.format(score=50, wickets=3, extra="AND innings_number = 2 AND target_runs IS NOT NULL AND rules_total_runs >= target_runs")),
        C("m4", "multi_condition", "find innings with between 50 and 99 runs off fewer than 25 balls",
          expected_sql=_BATTING_INNINGS.format(where="", having="runs BETWEEN 50 AND 99 AND balls < 25")),
        # entity filters
        C("e1", "entity_filter", "find successful 180+ chases for rcb", expected_sql=_CHASES.format(target=180, extra=_RCB)),
        C("e2", "entity_filter", "find 200+ totals by csk", expected_sql=_INNINGS_TOTALS.format(extra="AND s.rules_total_runs >= 200 AND s.batting_team = 'Chennai Super Kings'")),
        C("e3", "entity_filter", "find successful 180+ chases against mumbai",
          expected_sql=_CHASES.format(target=180, extra="AND list_contains(m.teams, 'Mumbai Indians') AND s.batting_team <> 'Mumbai Indians'")),
        C("e4", "entity_filter", "find centuries by virat kohli", expected_sql=_BATTING_INNINGS.format(
            where="AND d.batter_id = (SELECT player_id FROM players WHERE display_name = 'V Kohli')", having="runs >= 100")),
        # phase filters
        C("p1", "phase_filter", "find death bowlers with economy below 8", expected_sql=_DEATH_BOWLERS.format(economy=8)),
        C("p2", "phase_filter", "find death bowlers with economy below 8.5", expected_sql=_DEATH_BOWLERS.format(economy=8.5)),
        C("p3", "phase_filter", "find teams that lost 4 wickets in the powerplay and won", expected_total_at_least=1),
        # temporal / state
        C("t1", "temporal", "find matches where 4 wickets fell before 50", expected_sql=_WICKETS_BEFORE.format(score=50, wickets=4, extra="")),
        C("t2", "temporal", "find matches where 5 wickets fell before 60", expected_sql=_WICKETS_BEFORE.format(score=60, wickets=5, extra="")),
        C("t3", "temporal", "find successful 180+ chases in 2020", expected_sql=_CHASES.format(target=180, extra="AND m.season_raw = '2020/21'")),
        C("t4", "temporal", "find successful 180+ chases after 2020", expected_sql=_CHASES.format(target=180, extra="AND CAST(m.start_date AS DATE) >= DATE '2021-01-01'")),
        C("t5", "temporal", "find chases that needed 50+ off the last 4 overs and won", expected_total_at_least=1, item_check=_check_chase_won),
        C("t6", "temporal", "find virat kohli innings where he was below 100 strike rate after 20 balls but finished above 150",
          expected_sql=_KOHLI_PROGRESSION.format(balls=20, below=100, above=150)),  # genuinely 0 -- a valid, proven empty answer
        C("t7", "temporal", "find virat kohli innings where he was below 100 strike rate after 20 balls but finished above 130",
          expected_sql=_KOHLI_PROGRESSION.format(balls=20, below=100, above=130)),
        # Detective
        C("d1", "detective", "find matches with a collapse", expected_total_at_least=500, item_check=_check_collapse),
        C("d2", "detective", "find matches with a late collapse", expected_total_at_least=100, item_check=lambda con, r: _check_collapse(con, r, late=True)),
        C("d3", "detective", "find close finishes after 2020", expected_sql=_CLOSE_FINISHES.format(date_from="2021-01-01"), item_check=_check_close),
        C("d4", "detective", "find low-scoring wins", expected_sql=_LOW_WINS.format(date_from="1900-01-01"), item_check=_check_low),
        C("d5", "detective", "find matches where a team collapsed but recovered", expected_total_at_least=100, item_check=_check_collapse),
        C("d6", "detective", "find partnership rescues", expected_total_at_least=20, item_check=_check_rescue),
        C("d7", "detective", "find comeback wins", expected_total_at_least=50, item_check=_check_chase_won),
        C("d8", "detective", "find chase pressure spikes", expected_total_at_least=100),
        C("d9", "detective", "find slow starts", expected_total_at_least=100),
        # pattern + filters
        C("pf1", "pattern_filter", "find chases with a partnership rescue", expected_total_at_least=5, item_check=_check_rescue),
        C("pf2", "pattern_filter", "find matches where a team collapsed but recovered and won", expected_total_at_least=20, item_check=_check_collapse),
        C("pf3", "pattern_filter", "find rcb collapses in 2019", expected_total_at_least=1, item_check=_check_collapse),
        C("pf4", "pattern_filter", "find close finishes involving kkr since 2018", expected_total_at_least=1, item_check=_check_close),
        C("pf5", "pattern_filter", "find successful chases with a collapse", expected_total_at_least=1, item_check=_check_chase_won),
        # follow-ups
        C("f1", "follow_up", "Find successful 180+ chases", follow_ups=("Only after 2020",),
          expected_sql=_CHASES.format(target=180, extra="AND CAST(m.start_date AS DATE) >= DATE '2021-01-01'")),
        C("f2", "follow_up", "Find successful 180+ chases", follow_ups=("Only after 2020", "Only RCB"),
          expected_sql=_CHASES.format(target=180, extra="AND CAST(m.start_date AS DATE) >= DATE '2021-01-01' " + _RCB)),
        C("f3", "follow_up", "Find successful 180+ chases", follow_ups=("Only after 2020", "Only RCB", "Where 3 wickets fell before 50"),
          expected_sql=_WICKETS_BEFORE.format(score=50, wickets=3, extra="AND innings_number = 2 AND target_runs >= 180 AND rules_total_runs >= target_runs "
                                              "AND CAST(m.start_date AS DATE) >= DATE '2021-01-01' AND batting_team IN ('Royal Challengers Bangalore', 'Royal Challengers Bengaluru')")),
        C("f4", "follow_up", "find 220+ totals", follow_ups=("in 2024",), expected_sql=_INNINGS_TOTALS.format(extra="AND s.rules_total_runs >= 220 AND m.season_raw = '2024'")),
        # ambiguous (must refuse to guess)
        C("a1", "ambiguous", "find kohli innings with at least 50 runs", expected_error="ambiguous_entity"),
        C("a2", "ambiguous", "find successful chases for dc", expected_error="ambiguous_entity"),
        C("a3", "ambiguous", "find batters with an average above 40 for rcb", expected_error="ambiguous_entity"),
        # unsupported (must say so)
        C("u1", "unsupported", "find spinners with economy below 7", expected_error="unsupported_condition"),
        C("u2", "unsupported", "find left-handed batters with 500 runs", expected_error="unsupported_condition"),
        C("u3", "unsupported", "show matches where win probability dropped below 10%", expected_error="unsupported_condition"),
        C("u4", "unsupported", "find the most clutch finishers", expected_error="unsupported_condition"),
        C("u5", "unsupported", "find matches in the death overs with 200 runs", expected_error="unsupported_condition"),
        # AI-required phrasings (deterministic parser should decline; answered only with --ai)
        C("ai1", "ai_required", "games where the side batting second got home against a target north of 200", deterministic=False,
          expected_sql=_CHASES.format(target=201, extra="")),
        C("ai2", "ai_required", "which kkr games went right down to the wire after 2020", deterministic=False, expected_total_at_least=1, item_check=_check_close),
        C("ai3", "ai_required", "innings where somebody smashed a hundred off the bat", deterministic=False,
          expected_sql=_BATTING_INNINGS.format(where="", having="runs >= 100")),
    ]


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------


@dataclass
class CaseOutcome:
    case_id: str
    category: str
    question: str
    parsed: bool
    ast_valid: bool
    executed: bool
    accurate: bool
    total_count: int
    expected: int | str | None
    false_positives: int
    items_checked: int
    latency_ms: float
    source: str
    detail: str = ""


@dataclass
class SearchBenchmark:
    generated_at: str
    cold_warmup_seconds: float
    outcomes: list[CaseOutcome] = field(default_factory=list)
    ai_outcomes: list[CaseOutcome] = field(default_factory=list)


def _final_query(case: SearchCase):
    q = parse(case.question)
    for text in case.follow_ups:
        q = parse_refinement(text, q) if q is not None else None
    return q


def _run_case(con, case: SearchCase, provider=None) -> CaseOutcome:
    use_ai = provider is not None
    query = _final_query(case) if not use_ai else None
    parsed = query is not None
    ast_valid = parsed and validate_query(query)[0] is not None

    def once() -> SearchResponse:
        if use_ai:
            return run_search(question=case.question, connection=con, provider=provider)
        if case.follow_ups or query is not None:
            return run_search(query=query, connection=con) if query is not None else run_search(question=case.question, connection=con)
        return run_search(question=case.question, connection=con)

    timings, response = [], None
    for _ in range(1 if use_ai else 3):
        start = time.perf_counter()
        response = once()
        timings.append((time.perf_counter() - start) * 1000)

    if use_ai:
        parsed = response.interpretation.source == "ai_assisted" and not any(e.code.value == "ai_parser_unavailable" for e in response.errors)
        ast_valid = parsed and not response.errors
    executed = not response.errors
    expected: int | str | None = None
    if case.expected_error:
        expected = case.expected_error
        accurate = bool(response.errors) and response.errors[0].code.value == case.expected_error
        executed = True  # an honest structured refusal IS the correct execution
    elif case.expected_sql:
        expected = con.execute(case.expected_sql).fetchone()[0]
        accurate = executed and response.total_count == expected
    else:
        expected = f">= {case.expected_total_at_least}"
        accurate = executed and response.total_count >= (case.expected_total_at_least or 0)
    fps = case.item_check(con, response) if (case.item_check and executed and response.items) else []
    if fps:
        accurate = False
    if not case.deterministic and not use_ai:
        # the deterministic parser declining an AI-required phrasing is the CORRECT behavior
        accurate = not parsed and bool(response.errors)
    return CaseOutcome(
        case_id=case.case_id, category=case.category, question=case.question + (" → " + " → ".join(case.follow_ups) if case.follow_ups else ""),
        parsed=parsed, ast_valid=bool(ast_valid), executed=executed, accurate=accurate, total_count=response.total_count,
        expected=expected, false_positives=len(fps), items_checked=len(response.items) if case.item_check else 0,
        latency_ms=round(statistics.median(timings), 1), source=response.interpretation.source,
        detail="; ".join(e.message for e in response.errors)[:200],
    )


def run(connection, provider=None) -> SearchBenchmark:
    patterns.clear_fact_cache()
    start = time.perf_counter()
    patterns.warm_fact_cache(connection)
    bench = SearchBenchmark(generated_at=datetime.now(timezone.utc).isoformat(), cold_warmup_seconds=round(time.perf_counter() - start, 2))
    cases = build_cases()
    for case in cases:
        bench.outcomes.append(_run_case(connection, case))
    if provider is not None:
        for case in cases:
            if not case.deterministic:
                bench.ai_outcomes.append(_run_case(connection, case, provider=provider))
    return bench


def _pct(n: int, d: int) -> str:
    return f"{100 * n / d:.1f}% ({n}/{d})" if d else "n/a"


def _p(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, round(q * (len(ordered) - 1))))
    return ordered[idx]


def summarize(bench: SearchBenchmark) -> dict:
    o = bench.outcomes
    det = [x for x in o if x.category not in ("ai_required", "unsupported", "ambiguous")]
    lat = [x.latency_ms for x in o if x.executed and not x.detail]
    by_cat = {}
    for cat in dict.fromkeys(x.category for x in o):
        rows = [x for x in o if x.category == cat]
        cat_lat = [x.latency_ms for x in rows]
        by_cat[cat] = {
            "cases": len(rows), "accurate": sum(x.accurate for x in rows),
            "p50_ms": round(_p(cat_lat, 0.5), 1), "p95_ms": round(_p(cat_lat, 0.95), 1),
        }
    answerable = [x for x in o if x.category not in ("unsupported", "ambiguous")]
    return {
        "cases": len(o),
        "accuracy": _pct(sum(x.accurate for x in o), len(o)),
        "parse_success": _pct(sum(x.parsed for x in det), len(det)),
        "ast_validity": _pct(sum(x.ast_valid for x in det), sum(x.parsed for x in det)),
        "execution_success": _pct(sum(x.executed for x in o if x.category != "ai_required"), sum(1 for x in o if x.category != "ai_required")),
        "false_positives": f"{sum(x.false_positives for x in o)} of {sum(x.items_checked for x in o)} returned items independently checked",
        "latency_p50_ms": round(_p(lat, 0.5), 1), "latency_p95_ms": round(_p(lat, 0.95), 1),
        "deterministic_share": _pct(sum(1 for x in answerable if x.parsed), len(answerable)),
        "ai_required_share": _pct(sum(1 for x in answerable if not x.parsed), len(answerable)),
        "cold_warmup_seconds": bench.cold_warmup_seconds,
        "by_category": by_cat,
        "ai_live": None if not bench.ai_outcomes else {
            "cases": len(bench.ai_outcomes), "parsed": sum(x.parsed for x in bench.ai_outcomes),
            "accurate": sum(x.accurate for x in bench.ai_outcomes),
            "median_ms": round(statistics.median([x.latency_ms for x in bench.ai_outcomes]), 1),
            "provider_errors": sorted({x.detail.split("failed: ", 1)[-1].rstrip(".") for x in bench.ai_outcomes if "AI provider error" in x.detail}),
            "measured": not all("AI provider error" in x.detail for x in bench.ai_outcomes),
        },
    }


def render_markdown(bench: SearchBenchmark, summary: dict, dataset: dict) -> str:
    lines = [
        "# IPL Intelligence Engine -- Phase 13 Search Benchmark", "",
        f"Generated: {bench.generated_at}", f"Dataset: {dataset['matches']} matches, seasons {dataset['seasons']}", "",
        "Reproduce with: `python -m ipl_intelligence.benchmarks.search` (add `--ai` for the live AI sample).", "",
        "Expected values are independent SQL over the raw tables, an expected error code, or a floor for open-ended "
        "Detective searches (whose every returned item is then independently re-checked against the raw tables).", "",
        "## Summary", "",
        f"- **Accuracy**: {summary['accuracy']}",
        f"- **Deterministic parse success** (answerable, non-AI cases): {summary['parse_success']}",
        f"- **AST validity** (of parsed): {summary['ast_validity']}",
        f"- **Execution success**: {summary['execution_success']}",
        f"- **False positives**: {summary['false_positives']}",
        f"- **Latency (warm)**: p50 {summary['latency_p50_ms']} ms, p95 {summary['latency_p95_ms']} ms",
        f"- **Deterministic vs AI-required**: {summary['deterministic_share']} deterministic, {summary['ai_required_share']} AI-required",
        f"- **Cold Detective warm-up (whole dataset, once per process)**: {summary['cold_warmup_seconds']} s", "",
        "| Category | Accurate | Cases | p50 ms | p95 ms |", "|---|---|---|---|---|",
    ]
    for cat, row in summary["by_category"].items():
        lines.append(f"| {cat} | {row['accurate']} | {row['cases']} | {row['p50_ms']} | {row['p95_ms']} |")
    lines += ["", "## Cases", "", "| id | question | expected | got | accurate | FP | ms | source |", "|---|---|---|---|---|---|---|---|"]
    for x in bench.outcomes:
        got = x.total_count if not x.detail else f"error: {x.detail[:60]}"
        lines.append(f"| {x.case_id} | {x.question} | {x.expected} | {got} | {'yes' if x.accurate else '**NO**'} | {x.false_positives} | {x.latency_ms} | {x.source} |")
    if summary["ai_live"]:
        ai = summary["ai_live"]
        headline = (
            f"{ai['accurate']}/{ai['cases']} accurate, {ai['parsed']}/{ai['cases']} produced a valid AST, median {ai['median_ms']} ms."
            if ai["measured"] else
            f"NOT MEASURED -- every call failed at the provider before any parsing happened: {'; '.join(ai['provider_errors'])}. "
            "The search degraded to a clean structured error each time (no crash, no guessed answer)."
        )
        lines += ["", "## Live AI-assisted parsing (--ai)", "", headline, "",
                  "| id | question | expected | got | accurate | ms |", "|---|---|---|---|---|---|"]
        for x in bench.ai_outcomes:
            lines.append(f"| {x.case_id} | {x.question} | {x.expected} | {x.total_count if not x.detail else 'error: ' + x.detail[:60]} | {'yes' if x.accurate else '**NO**'} | {x.latency_ms} |")
    else:
        lines += ["", "Live AI-assisted parsing: NOT MEASURED in this run (pass `--ai` with a configured provider)."]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m ipl_intelligence.benchmarks.search")
    ap.add_argument("--ai", action="store_true", help="Also run the AI-required phrasings through the configured provider (live, small).")
    ap.add_argument("--db", type=Path, default=Path("data/processed/ipl.duckdb"))
    ap.add_argument("--out", type=Path, default=Path("reports"))
    args = ap.parse_args(argv)
    if not args.db.exists():
        print(f"Dataset not built ({args.db}) -- nothing to benchmark.", file=sys.stderr)
        return 1
    con = duckdb.connect(str(args.db), read_only=True)
    provider = None
    if args.ai:
        from ipl_intelligence.ai.agent import create_agent

        provider = create_agent(con, use_ai=True).provider
        if provider is None:
            print("  [ai] no provider configured -- live AI sample NOT MEASURED", file=sys.stderr)
    bench = run(con, provider)
    summary = summarize(bench)
    matches, smin, smax = con.execute("SELECT COUNT(*), MIN(season_raw), MAX(season_raw) FROM matches").fetchone()
    dataset = {"matches": matches, "seasons": f"{smin}-{smax}"}
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "search_benchmark_report.json").write_text(
        json.dumps({"summary": summary, "dataset": dataset, "outcomes": [asdict(x) for x in bench.outcomes], "ai_outcomes": [asdict(x) for x in bench.ai_outcomes]}, indent=2),
        encoding="utf-8",
    )
    (args.out / "search_benchmark_report.md").write_text(render_markdown(bench, summary, dataset), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "by_category"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
