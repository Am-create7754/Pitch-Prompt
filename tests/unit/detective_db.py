"""Synthetic multi-match database for Phase 13 (Universal Search + Cricket Detective)
tests. Each innings is written as one string per over, one character per LEGAL ball:
a digit is the runs off that ball, "W" is a wicket (0 runs, striker out, next batter
in). Running state (`innings_runs_after_delivery`, `innings_wickets_after_delivery`,
`legal_ball_number`) is computed exactly, the same columns the real Phase 2 pipeline
produces, so `match_intelligence` reconstructs these matches like real ones.

Every scenario below is hand-verifiable from its script -- the tests assert both the
positive case each pattern exists to find AND a near-miss it must NOT flag.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import duckdb


@dataclass
class Inn:
    batting: str
    bowling: str
    overs: list[str]
    target_runs: int | None = None
    target_overs: float | None = None


@dataclass
class M:
    match_id: str
    teams: tuple[str, str]
    innings: list[Inn]
    winner: str | None
    season: str = "2023"
    start_date: str = "2023-04-01"
    win_by_runs: float | None = None
    win_by_wickets: float | None = None
    result_special: str | None = None
    eliminator_winner: str | None = None
    dls_applied: bool = False
    venue_id: str = "v1"


TEAM_IDS = {
    "Chennai Super Kings": "csk", "Mumbai Indians": "mi", "Royal Challengers Bangalore": "rcb_old",
    "Royal Challengers Bengaluru": "rcb_new", "Delhi Capitals": "dc_new", "Deccan Chargers": "deccan",
    "Kolkata Knight Riders": "kkr",
}


def _flat(overs: list[str]) -> list[tuple[int, str]]:
    return [(o, ch) for o, over in enumerate(overs) for ch in over]


def _innings_rows(m: M, number: int, inn: Inn, deliveries: list, dismissals: list, players: set) -> tuple[int, int, int]:
    team_code = TEAM_IDS[inn.batting]
    bowl_code = TEAM_IDS[inn.bowling]
    next_batter = 3
    striker, non_striker = f"{team_code}_b1", f"{team_code}_b2"
    bowler = f"{bowl_code}_bowl"
    players.update({striker, non_striker, bowler})
    score = wickets = legal = 0
    for idx, (over_number, ch) in enumerate(_flat(inn.overs)):
        runs = 0 if ch == "W" else int(ch)
        is_wicket = ch == "W"
        score += runs
        legal += 1
        if is_wicket:
            wickets += 1
        delivery_id = f"{m.match_id}_{number}_{idx}"
        deliveries.append(dict(
            match_id=m.match_id, innings_number=number, delivery_id=delivery_id, delivery_index=idx,
            over_number=over_number, delivery_sequence_in_over=idx % 6, legal_ball_number=legal, is_legal_delivery=True,
            batter_id=striker, non_striker_id=non_striker, bowler_id=bowler, batter=striker, non_striker=non_striker, bowler=bowler,
            batter_runs=runs, total_runs=runs, extras_total=0, is_wicket=is_wicket,
            innings_runs_after_delivery=score, innings_wickets_after_delivery=wickets,
            batting_team=inn.batting, bowling_team=inn.bowling, batting_team_id=team_code, bowling_team_id=bowl_code,
            venue_id=m.venue_id, season_raw=m.season, season_start_year=int(m.season[:4]), start_date=m.start_date,
            counts_as_batter_ball=True, non_boundary=False, bowler_runs_conceded=runs, is_super_over=False,
        ))
        if is_wicket:
            dismissals.append(dict(
                match_id=m.match_id, innings_number=number, delivery_id=delivery_id, kind="bowled", player_out_id=striker,
                bowler_id=bowler, is_bowler_wicket=True, is_team_wicket=True,
            ))
            striker = f"{team_code}_b{next_batter}"
            players.add(striker)
            next_batter += 1
    return score, wickets, legal


def build(matches: list[M]) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:")
    deliveries, dismissals, innings_state, players = [], [], [], set()
    for m in matches:
        for number, inn in enumerate(m.innings, start=1):
            score, wickets, legal = _innings_rows(m, number, inn, deliveries, dismissals, players)
            overs_display = f"{legal // 6}.{legal % 6}" if legal % 6 else f"{legal // 6}.0"
            innings_state.append((m.match_id, number, inn.batting, False, score, wickets, legal, overs_display, inn.target_runs, inn.target_overs))

    con.execute("CREATE TABLE deliveries_resolved AS SELECT unnest(?, recursive := true)", [deliveries])
    if dismissals:
        con.execute("CREATE TABLE dismissals_resolved AS SELECT unnest(?, recursive := true)", [dismissals])
    else:
        con.execute("CREATE TABLE dismissals_resolved (match_id VARCHAR, innings_number INTEGER, delivery_id VARCHAR, kind VARCHAR, "
                    "player_out_id VARCHAR, bowler_id VARCHAR, is_bowler_wicket BOOLEAN, is_team_wicket BOOLEAN)")
    con.execute("CREATE TABLE players (player_id VARCHAR, display_name VARCHAR, known_aliases VARCHAR[])")
    con.executemany("INSERT INTO players VALUES (?, ?, [])", [(p, p.replace("_", " ").title()) for p in sorted(players)])
    con.execute("CREATE TABLE teams (team_id VARCHAR, raw_name VARCHAR)")
    con.executemany("INSERT INTO teams VALUES (?, ?)", [(tid, name) for name, tid in TEAM_IDS.items()])
    con.execute("CREATE TABLE venues AS SELECT * FROM (VALUES ('v1','Test Stadium',['Test Stadium'],'Test City'), "
                "('v2','Other Ground',['Other Ground'],'Other City')) AS t(venue_id, display_name, raw_names, city)")
    con.execute(
        "CREATE TABLE matches (match_id VARCHAR, season_raw VARCHAR, season_start_year INTEGER, start_date VARCHAR, venue_id VARCHAR, "
        "teams VARCHAR[], toss_winner VARCHAR, toss_decision VARCHAR, winner VARCHAR, win_by_runs DOUBLE, win_by_wickets DOUBLE, "
        "result_special VARCHAR, eliminator_winner VARCHAR, dls_applied BOOLEAN, stage VARCHAR, player_of_match VARCHAR[])"
    )
    con.executemany(
        "INSERT INTO matches VALUES (?, ?, ?, ?, ?, ?, ?, 'bat', ?, ?, ?, ?, ?, ?, NULL, [])",
        [(m.match_id, m.season, int(m.season[:4]), m.start_date, m.venue_id, list(m.teams), m.teams[0], m.winner, m.win_by_runs,
          m.win_by_wickets, m.result_special, m.eliminator_winner, m.dls_applied) for m in matches],
    )
    con.execute(
        "CREATE TABLE innings_state (match_id VARCHAR, innings_number INTEGER, batting_team VARCHAR, is_super_over BOOLEAN, "
        "rules_total_runs INTEGER, rules_team_wickets INTEGER, legal_balls_bowled INTEGER, overs_display VARCHAR, "
        "target_runs DOUBLE, target_overs DOUBLE)"
    )
    con.executemany("INSERT INTO innings_state VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", innings_state)
    return con


def even(runs_per_over: int, overs: int) -> list[str]:
    """`overs` overs of evenly spread runs, no wickets (runs_per_over <= 36)."""
    base, extra = divmod(runs_per_over, 6)
    over = "".join(str(base + (1 if i < extra else 0)) for i in range(6))
    return [over] * overs


# ---------------------------------------------------------------------------
# Scenarios. Team A always bats first. Hand-computed totals are in comments.
# ---------------------------------------------------------------------------

CSK, MI, RCB_OLD, RCB_NEW, KKR = "Chennai Super Kings", "Mumbai Indians", "Royal Challengers Bangalore", "Royal Challengers Bengaluru", "Kolkata Knight Riders"

# Collapse (overs 5-6: 42/0 -> 48/4, i.e. first wicket on the 3rd ball of over 5 at
# 42, 4th wicket on the 4th ball of over 6 at 48), slow overs 7-8, then a clear
# acceleration and an unbroken 5th-wicket stand to the end: collapse + recovery +
# partnership rescue.
CR_OVERS = even(8, 5) + ["11W1W1", "2W2W22"] + even(4, 2) + even(12, 3) + even(9, 8)
# runs: 40 + 4 + 8 + 8 + 36 + 72 = 168 ; wickets 4
MATCH_CR = M("cr", (CSK, MI), [
    Inn(CSK, MI, CR_OVERS),
    Inn(MI, CSK, even(7, 20), target_runs=169, target_overs=20.0),  # 140/0, falls short
], winner=CSK, win_by_runs=28.0, start_date="2023-04-01")

# Collapse with NO later acceleration and no 50-run stand after it (a wicket every
# 6 overs at 6/over = 36-run stands): collapse only -- recovery/rescue must NOT fire.
CO_OVERS = even(6, 3) + ["W1W1W1", "W11111"] + even(6, 5) + ["W11111"] + even(6, 5) + ["W11111"] + even(6, 3)
MATCH_COLLAPSE_ONLY = M("co", (MI, CSK), [
    Inn(MI, CSK, CO_OVERS),
    Inn(CSK, MI, even(8, 17) + ["222222"], target_runs=None, target_overs=None),
], winner=CSK, win_by_wickets=10.0, start_date="2023-04-03")

# Near misses: 4 wickets for 26 runs (one run over the 25 threshold) and 3 wickets
# for 3 runs (one wicket short) -- no collapse under the default criteria.
NEAR_OVERS = ["W6666W", "W2W000"] + even(6, 4) + ["W1W1W1"] + even(6, 13)
MATCH_NEAR = M("near", (KKR, MI), [
    Inn(KKR, MI, NEAR_OVERS),
    Inn(MI, KKR, even(5, 20), target_runs=132, target_overs=20.0),  # 100/0
], winner=KKR, win_by_runs=31.0, start_date="2023-04-05")

# Late collapse: 153/0 after 17 overs -> 156/4 (4 wickets for 3 runs, overs 17-18).
LATE_OVERS = even(9, 17) + ["W1W1W1", "W11111", "111111"]  # 153 + 3 + 5 + 6 = 167/4
MATCH_LATE = M("late", (RCB_OLD, CSK), [
    Inn(RCB_OLD, CSK, LATE_OVERS),
    Inn(CSK, RCB_OLD, even(9, 19) + ["000000"], target_runs=None, target_overs=None),
], winner=RCB_OLD, win_by_runs=40.0, start_date="2023-04-07", season="2023")

# Close finishes and their near misses.
MATCH_CLOSE_RUNS = M("close_runs", (CSK, KKR), [Inn(CSK, KKR, even(8, 20)), Inn(KKR, CSK, even(8, 19) + ["111111"], target_runs=161, target_overs=20.0)],
                     winner=CSK, win_by_runs=2.0, start_date="2024-04-01", season="2024")  # 160 vs 158
MATCH_CLOSE_LAST_BALL = M("close_ball", (CSK, MI), [Inn(CSK, MI, even(8, 20)), Inn(MI, CSK, even(8, 19) + ["111114"], target_runs=161, target_overs=20.0)],
                          winner=MI, win_by_wickets=6.0, start_date="2024-04-03", season="2024")  # 161 reached off the 120th ball, 6 wickets in hand (metadata)
MATCH_NOT_CLOSE = M("not_close", (CSK, MI), [Inn(CSK, MI, even(6, 20)), Inn(MI, CSK, even(9, 14), target_runs=121, target_overs=20.0)],
                    winner=MI, win_by_wickets=7.0, start_date="2024-04-05", season="2024")  # 36 balls to spare
MATCH_TIE = M("tie", (CSK, KKR), [Inn(CSK, KKR, even(8, 20)), Inn(KKR, CSK, even(8, 20), target_runs=161, target_overs=20.0)],
              winner=None, result_special="tie", eliminator_winner=KKR, start_date="2024-04-07", season="2024")

# Low-scoring wins: a genuine one, and the same scores in a DLS match / a 10-over match.
MATCH_LOW = M("low", (MI, CSK), [Inn(MI, CSK, even(6, 20) + []), Inn(CSK, MI, even(5, 20), target_runs=121, target_overs=20.0)],
              winner=MI, win_by_runs=20.0, start_date="2025-04-01", season="2025")  # MI 120 defended
MATCH_LOW_DLS = M("low_dls", (MI, CSK), [Inn(MI, CSK, even(6, 20)), Inn(CSK, MI, even(5, 20), target_runs=121, target_overs=20.0)],
                  winner=MI, win_by_runs=20.0, dls_applied=True, start_date="2025-04-03", season="2025")
MATCH_LOW_SHORT = M("low_short", (MI, CSK), [Inn(MI, CSK, even(8, 10)), Inn(CSK, MI, even(6, 10), target_runs=81, target_overs=10.0)],
                    winner=MI, win_by_runs=20.0, start_date="2025-04-05", season="2025")

# Chases: a comeback (start RRR 8.5, climbs to 16+, won), a big target chased evenly
# (start RRR 11.55 -- the old "peak >= 11" rule wrongly called that a comeback), and a
# pressure spike (a maiden over late in a chase).
MATCH_COMEBACK = M("comeback", (KKR, CSK), [
    Inn(KKR, CSK, even(8, 20) + []),  # 160 -> target 170? no: target is set explicitly below
    Inn(CSK, KKR, even(5, 13) + even(18, 5) + ["666666"], target_runs=170, target_overs=20.0),  # 65 + 90 + 36 = 191 >= 170
], winner=CSK, win_by_wickets=10.0, start_date="2025-04-07", season="2025")
MATCH_BIG_EVEN = M("big_even", (KKR, CSK), [
    Inn(KKR, CSK, even(12, 19) + ["444444"]),
    Inn(CSK, KKR, even(12, 20), target_runs=231, target_overs=20.0),  # 240 >= 231, steady 12/over
], winner=CSK, win_by_wickets=10.0, start_date="2025-04-09", season="2025")
MATCH_SPIKE = M("spike", (MI, KKR), [
    Inn(MI, KKR, even(9, 20)),
    Inn(KKR, MI, even(9, 16) + ["000000", "666666", "666666", "66666W"], target_runs=181, target_overs=20.0),
], winner=KKR, win_by_wickets=9.0, start_date="2025-04-11", season="2025")

# Slow start then acceleration (4/over then 11/over) vs a fast start that also
# accelerates (9/over then 14/over -- not a SLOW start).
MATCH_SLOW_START = M("slow", (CSK, RCB_NEW), [
    Inn(CSK, RCB_NEW, even(4, 3) + even(11, 3) + even(8, 14)),
    Inn(RCB_NEW, CSK, even(9, 3) + even(14, 3) + even(8, 14), target_runs=155, target_overs=20.0),
], winner=RCB_NEW, win_by_wickets=10.0, start_date="2024-05-01", season="2024")

ALL_MATCHES = [
    MATCH_CR, MATCH_COLLAPSE_ONLY, MATCH_NEAR, MATCH_LATE, MATCH_CLOSE_RUNS, MATCH_CLOSE_LAST_BALL, MATCH_NOT_CLOSE, MATCH_TIE,
    MATCH_LOW, MATCH_LOW_DLS, MATCH_LOW_SHORT, MATCH_COMEBACK, MATCH_BIG_EVEN, MATCH_SPIKE, MATCH_SLOW_START,
]
