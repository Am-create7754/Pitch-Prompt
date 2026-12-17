"""Historical-comparables projections (docs/ANALYTICS_SPEC.md "Phase 18: comparables").

At a point of a match we find past innings of the SAME format and gender, from matches
that started BEFORE this one (no hindsight), that passed through a similar state, and
report what happened next:

- chase (limited overs, 2nd innings with a target): same wickets in hand, runs needed
  and balls left within a window -> how many of those chases were won / lost / tied;
- total (limited overs, 1st innings): same wickets down, same balls bowled, score within
  a window -> the 10th / 50th / 90th percentile of the runs those sides added;
- test_fourth (Test 4th innings): same wickets in hand, runs needed within a window and
  similar overs already bowled in the match -> won / drawn / lost.

Each comparable innings counts ONCE (its state nearest to ours inside the window). The
window starts narrow and widens until at least MIN_COMPARABLES innings qualify; the
window used is reported. This is a count of real past innings, not a fitted model --
CLAUDE.md rule 17 -- and its calibration is measured by `backtest()`.
"""

from __future__ import annotations

import duckdb

from ipl_intelligence.matchcentre.model import MatchAnalysis, Projection
from ipl_intelligence.research.stats import wilson

MIN_COMPARABLES = 30
CHASE_WINDOWS = [(5, 6), (10, 12), (15, 18), (25, 30), (40, 48)]
"""(runs needed +/-, balls left +/-), narrowest first."""
TOTAL_WINDOWS = [5, 10, 15, 25, 40]
"""score +/- (same balls bowled, same wickets)."""
TEST_WINDOWS = [(15, 30), (30, 60), (50, 90), (80, 120)]
"""(runs needed +/-, match overs bowled +/-)."""
REGULATION_BALLS = {"T20": 120, "ODI": 300}

BALL_STATES_SQL = """
CREATE OR REPLACE TABLE ball_states AS
WITH inn AS (
    SELECT i.format, i.match_id, i.innings_number, i.batting_team,
           i.target_runs, i.target_overs,
           m.gender, m.start_date, m.overs_scheduled, m.balls_per_over, m.dls_applied, m.winner, m.result_special,
           s.rules_total_runs AS final_runs, s.legal_balls_bowled AS innings_balls,
           coalesce(sum(s.legal_balls_bowled) OVER (PARTITION BY i.format, i.match_id ORDER BY i.innings_number
                    ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), 0) AS balls_before_innings,
           i.total_runs + i.penalty_runs_pre + i.penalty_runs_post AS innings_total
    FROM innings i
    JOIN matches m USING (format, match_id)
    JOIN innings_state s USING (format, match_id, innings_number)
    WHERE NOT i.is_super_over
), test_targets AS (
    SELECT a.format, a.match_id, 4 AS innings_number,
           sum(CASE WHEN b.batting_team <> a.batting_team THEN b.innings_total ELSE 0 END)
         - sum(CASE WHEN b.batting_team = a.batting_team THEN b.innings_total ELSE 0 END) + 1 AS target4
    FROM inn a JOIN inn b ON a.format = b.format AND a.match_id = b.match_id AND b.innings_number <= 3
    WHERE a.format = 'Test' AND a.innings_number = 4
    GROUP BY a.format, a.match_id
)
SELECT inn.format, inn.match_id, inn.innings_number, inn.gender, inn.start_date,
       d.legal_ball_number AS balls, d.innings_runs_after_delivery AS score, d.innings_wickets_after_delivery AS wickets,
       inn.final_runs,
       coalesce(inn.target_runs, t.target4) AS target,
       CASE WHEN inn.target_overs IS NOT NULL
            THEN CAST(floor(inn.target_overs) * inn.balls_per_over + round((inn.target_overs - floor(inn.target_overs)) * 10) AS INTEGER)
            WHEN inn.format <> 'Test' THEN inn.overs_scheduled * inn.balls_per_over END AS target_balls,
       inn.balls_before_innings + d.legal_ball_number AS match_balls,
       inn.dls_applied,
       CASE WHEN inn.overs_scheduled * inn.balls_per_over = CASE inn.format WHEN 'T20' THEN 120 WHEN 'ODI' THEN 300 END
            THEN TRUE ELSE FALSE END AS full_length,
       CASE WHEN inn.winner = inn.batting_team THEN 'won' WHEN inn.winner IS NOT NULL THEN 'lost'
            WHEN inn.result_special = 'tie' THEN 'tied' WHEN inn.result_special = 'draw' THEN 'draw'
            ELSE 'no result' END AS outcome
FROM deliveries_resolved d
JOIN inn USING (format, match_id, innings_number)
LEFT JOIN test_targets t USING (format, match_id, innings_number)
WHERE d.is_legal_delivery AND NOT d.is_super_over
-- Physically sorted so each comparables query (format, gender, innings, wickets fixed)
-- reads only a few row groups.
ORDER BY inn.format, inn.gender, inn.innings_number, d.innings_wickets_after_delivery, d.legal_ball_number
"""


def build_ball_states(con: duckdb.DuckDBPyConnection) -> None:
    """One row per legal delivery of every regular innings (state AFTER the ball)."""
    con.execute(BALL_STATES_SQL)


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def chase_comparables(con, fmt: str, gender: str, before: str, runs_needed: int, balls_left: int, wickets_left: int,
                      exclude_match: str | None = None) -> Projection | None:
    for rw, bw in CHASE_WINDOWS:
        row = con.execute(
            """
            WITH c AS (
                SELECT match_id, outcome,
                       row_number() OVER (PARTITION BY match_id ORDER BY abs((target - score) - ?) + abs((target_balls - balls) - ?)) AS rk
                FROM ball_states
                WHERE format = ? AND gender = ? AND start_date < ? AND innings_number = 2 AND target IS NOT NULL
                  AND NOT dls_applied AND full_length AND outcome IN ('won', 'lost', 'tied') AND match_id <> ?
                  AND 10 - wickets = ? AND abs((target - score) - ?) <= ? AND abs((target_balls - balls) - ?) <= ?
            )
            SELECT count(*), count(*) FILTER (WHERE outcome = 'won'), count(*) FILTER (WHERE outcome = 'lost'),
                   count(*) FILTER (WHERE outcome = 'tied')
            FROM c WHERE rk = 1
            """,
            [runs_needed, balls_left, fmt, gender, before, exclude_match or "", wickets_left, runs_needed, rw, balls_left, bw],
        ).fetchone()
        n, won, lost, tied = (int(x) for x in row)
        if n >= MIN_COMPARABLES:
            lo, hi = wilson(won, n)
            return Projection(i=-1, innings=2, kind="chase", comparables=n,
                              window=f"runs needed within {rw}, balls left within {bw}, same wickets in hand",
                              won=won, lost=lost, tied_or_drawn=tied, win_rate=round(won / n, 4), win_low=round(lo, 4), win_high=round(hi, 4),
                              current=f"needing {runs_needed} off {_plural(balls_left, 'ball')} with {_plural(wickets_left, 'wicket')} in hand")
    return None


def total_comparables(con, fmt: str, gender: str, before: str, balls: int, score: int, wickets: int, exclude_match: str | None = None
                      ) -> Projection | None:
    for sw in TOTAL_WINDOWS:
        row = con.execute(
            """
            WITH c AS (
                SELECT match_id, final_runs - score AS added,
                       row_number() OVER (PARTITION BY match_id ORDER BY abs(score - ?)) AS rk
                FROM ball_states
                WHERE format = ? AND gender = ? AND start_date < ? AND innings_number = 1 AND full_length AND NOT dls_applied
                  AND outcome <> 'no result' AND match_id <> ? AND balls = ? AND wickets = ? AND abs(score - ?) <= ?
            )
            SELECT count(*), quantile_cont(added, 0.1), quantile_cont(added, 0.5), quantile_cont(added, 0.9) FROM c WHERE rk = 1
            """,
            [score, fmt, gender, before, exclude_match or "", balls, wickets, score, sw],
        ).fetchone()
        n = int(row[0])
        if n >= MIN_COMPARABLES:
            return Projection(i=-1, innings=1, kind="total", comparables=n,
                              window=f"same balls bowled and wickets, score within {sw}",
                              total_p10=score + round(row[1]), total_p50=score + round(row[2]), total_p90=score + round(row[3]),
                              current=f"{score}/{wickets} after {balls} balls")
    return None


def test_fourth_comparables(con, gender: str, before: str, runs_needed: int, wickets_left: int, match_balls: int,
                            exclude_match: str | None = None) -> Projection | None:
    for rw, ow in TEST_WINDOWS:
        row = con.execute(
            """
            WITH c AS (
                SELECT match_id, outcome,
                       row_number() OVER (PARTITION BY match_id ORDER BY abs((target - score) - ?)) AS rk
                FROM ball_states
                WHERE format = 'Test' AND gender = ? AND start_date < ? AND innings_number = 4 AND target IS NOT NULL
                  AND outcome IN ('won', 'lost', 'draw', 'tied') AND match_id <> ?
                  AND 10 - wickets = ? AND abs((target - score) - ?) <= ? AND abs(match_balls - ?) <= ?
            )
            SELECT count(*), count(*) FILTER (WHERE outcome = 'won'), count(*) FILTER (WHERE outcome = 'lost'),
                   count(*) FILTER (WHERE outcome IN ('draw', 'tied'))
            FROM c WHERE rk = 1
            """,
            [runs_needed, gender, before, exclude_match or "", wickets_left, runs_needed, rw, match_balls, ow * 6],
        ).fetchone()
        n, won, lost, drawn = (int(x) for x in row)
        if n >= MIN_COMPARABLES:
            lo, hi = wilson(won, n)
            return Projection(i=-1, innings=4, kind="test_fourth", comparables=n,
                              window=f"runs needed within {rw}, match overs within {ow}, same wickets in hand",
                              won=won, lost=lost, tied_or_drawn=drawn, win_rate=round(won / n, 4), win_low=round(lo, 4), win_high=round(hi, 4),
                              current=f"needing {runs_needed} with {_plural(wickets_left, 'wicket')} in hand")
    return None


def timeline_projections(analysis: MatchAnalysis, con: duckdb.DuckDBPyConnection, every_overs: int | None = None) -> list[Projection]:
    """Projections at the end of every over (limited overs) or every 10 overs of a Test's
    4th innings -- each using only matches that started before this one."""
    h = analysis.header
    before = h.dates[0]
    step = every_overs or (10 if h.format == "Test" else 1)
    out: list[Projection] = []
    innings_meta = {i.innings_number: i for i in analysis.innings}
    balls_before = {}
    acc = 0
    for inn in analysis.innings:
        balls_before[inn.innings_number] = acc
        acc += inn.legal_balls
    for t in analysis.timeline:
        inn = innings_meta[t.innings]
        if inn.is_super_over or not t.legal:
            continue
        legal_after = _legal_from_overs(t.overs)
        if legal_after == 0 or legal_after % (6 * step):
            continue
        p = None
        if h.format != "Test":
            if inn.target is not None and inn.target_balls and t.chase is not None and t.chase.balls_left and t.chase.runs_needed > 0:
                p = chase_comparables(con, h.format, h.gender, before, t.chase.runs_needed, t.chase.balls_left, 10 - t.wickets, h.match_id)
            elif t.innings == 1 and h.overs_scheduled and h.outcome_method != "D/L" and "DLS" not in h.result and legal_after < REGULATION_BALLS.get(h.format, 0) and t.wickets < 10:
                p = total_comparables(con, h.format, h.gender, before, legal_after, t.score, t.wickets, h.match_id)
        elif t.innings == 4 and inn.target is not None and t.chase is not None and t.chase.runs_needed > 0 and t.wickets < 10:
            p = test_fourth_comparables(con, h.gender, before, t.chase.runs_needed, 10 - t.wickets,
                                        balls_before[t.innings] + legal_after, h.match_id)
        if p is not None:
            out.append(p.model_copy(update={"i": t.i, "innings": t.innings}))
    return out


def _legal_from_overs(overs: str) -> int:
    whole, _, part = overs.partition(".")
    return int(whole) * 6 + (int(part) if part else 0)


def backtest(con: duckdb.DuckDBPyConnection, fmt: str, gender: str = "male", since: str = "2023-01-01", every_overs: int = 5,
             limit: int | None = None) -> dict:
    """Calibration of the projections on matches since `since`, each projected only from
    matches that started before it. Chase: Brier score vs the base-rate baseline (the
    league's chase win rate before `since`) and reliability by predicted-rate bin.
    Total: share of final totals inside the projected 10th-90th percentile range."""
    from ipl_intelligence.matchcentre.analysis import build_match_analysis

    ids = [r[0] for r in con.execute(
        "SELECT match_id FROM matches WHERE format = ? AND gender = ? AND start_date >= ? AND NOT dls_applied "
        # Tests keep their draws (a 4th-innings side that draws did not win); limited overs
        # drop no-results, which the projection pool excludes too.
        "AND (winner IS NOT NULL OR (format = 'Test' AND result_special IN ('draw', 'tie'))) ORDER BY start_date",
        [fmt, gender, since]).fetchall()]
    if limit:
        ids = ids[:: max(1, len(ids) // limit)][:limit]
    base = con.execute(
        "SELECT avg(CASE WHEN outcome = 'won' THEN 1.0 ELSE 0.0 END) FROM (SELECT DISTINCT match_id, outcome FROM ball_states "
        "WHERE format = ? AND gender = ? AND start_date < ? AND innings_number = CASE WHEN ? = 'Test' THEN 4 ELSE 2 END "
        "AND outcome IN ('won', 'lost', 'tied', 'draw'))",
        [fmt, gender, since, fmt]).fetchone()[0]
    chase, totals = [], []
    for mid in ids:
        a = build_match_analysis(mid, con)
        finals = {i.innings_number: i.runs - (i.extras.penalty if i.extras else 0) for i in a.innings}
        won = {i.innings_number: (a.header.winner == i.batting_team) for i in a.innings}
        for p in timeline_projections(a, con, every_overs=every_overs):
            if p.kind in ("chase", "test_fourth") and p.win_rate is not None:
                chase.append((p.win_rate, 1.0 if won[p.innings] else 0.0))
            elif p.kind == "total":
                totals.append((p.total_p10, p.total_p90, finals[p.innings]))
    out = {"format": fmt, "gender": gender, "since": since, "matches": len(ids), "base_rate": round(base, 4) if base is not None else None}
    if chase:
        n = len(chase)
        brier = sum((p - y) ** 2 for p, y in chase) / n
        brier_base = sum((base - y) ** 2 for _, y in chase) / n
        bins = []
        for lo in (0.0, 0.2, 0.4, 0.6, 0.8):
            sel = [(p, y) for p, y in chase if lo <= p < lo + 0.2 or (lo == 0.8 and p == 1.0)]
            if sel:
                bins.append({"bin": f"{int(lo * 100)}-{int(lo * 100) + 20}%", "points": len(sel),
                             "mean_projected": round(sum(p for p, _ in sel) / len(sel), 4), "actual": round(sum(y for _, y in sel) / len(sel), 4)})
        out["chase"] = {"points": n, "brier": round(brier, 4), "brier_base_rate": round(brier_base, 4),
                        "skill": round(1 - brier / brier_base, 4) if brier_base else None, "bins": bins}
    if totals:
        inside = sum(1 for lo, hi, f in totals if lo <= f <= hi)
        out["total"] = {"points": len(totals), "inside_p10_p90": round(inside / len(totals), 4)}
    return out
