"""Shared pytest fixtures.

`synthetic_analytics_db` builds a small in-memory DuckDB database with the exact
shape of `deliveries_resolved`/`dismissals_resolved`/`players`/`teams`/`venues`/
`matches`/`innings_state` (ipl_intelligence.analytics.build), populated with a tiny
hand-constructed scenario -- so Phase 3 analytics functions can be unit tested via
their `connection=` parameter without needing the full real dataset or running the
ingestion/rules/analytics pipeline. Values are deliberately synthetic/unrealistic in
places (e.g. many sixes in a row) purely to reach specific milestone buckets (a
half-century, a century) with the fewest rows -- this tests aggregation arithmetic,
not delivery-level cricket realism, which the golden tests (against the real dataset)
already cover.
"""

from __future__ import annotations

import math
import os

import duckdb
import pytest

# Every API test's TestClient runs the app lifespan; skip the Phase 13 background
# Detective warm-up there (it's covered directly by tests/unit/test_search_api.py).
os.environ.setdefault("IPL_SEARCH_WARMUP", "0")
# Never read a developer's repo-root `.env` during tests -- it may hold a real
# provider key (ai.config.load_env_file); tests inject their own providers.
os.environ["IPL_DOTENV"] = "0"

NA = math.nan


def _delivery(
    match_id,
    innings_number,
    delivery_index,
    batter,
    bowler,
    non_striker="X",
    batter_runs=0,
    total_runs=0,
    wides=NA,
    noballs=NA,
    byes=NA,
    legbyes=NA,
    penalty=NA,
    non_boundary=False,
    is_wicket=False,
    is_super_over=False,
    batting_team="Home",
    bowling_team="Away",
    batting_team_id="home",
    bowling_team_id="away",
    venue_id="test_venue",
    season_raw="2023",
    season_start_year=2023,
    start_date="2023-04-01",
):
    is_legal = (wides != wides or wides == 0) and (noballs != noballs or noballs == 0)  # NaN-safe
    counts_as_batter_ball = wides != wides or wides == 0
    bowler_runs_conceded = batter_runs + (0 if wides != wides else wides) + (0 if noballs != noballs else noballs)
    return dict(
        match_id=match_id,
        innings_number=innings_number,
        delivery_id=f"{match_id}_{innings_number}_{delivery_index}",
        delivery_index=delivery_index,
        over_number=delivery_index // 6,
        delivery_sequence_in_over=delivery_index % 6,
        actual_delivery=f"{delivery_index // 6}.{delivery_index % 6 + 1}",
        batter=batter,
        non_striker=non_striker,
        bowler=bowler,
        batter_runs=batter_runs,
        extras_total=total_runs - batter_runs,
        total_runs=total_runs,
        non_boundary=non_boundary,
        wides=wides,
        noballs=noballs,
        byes=byes,
        legbyes=legbyes,
        penalty=penalty,
        is_wicket=is_wicket,
        is_legal_delivery=is_legal,
        counts_as_batter_ball=counts_as_batter_ball,
        bowler_runs_conceded=bowler_runs_conceded,
        team_wickets_this_delivery=0,
        bowler_wickets_this_delivery=0,
        legal_balls_bowled_before=0,
        legal_ball_number=None,
        innings_runs_after_delivery=0,
        innings_wickets_after_delivery=0,
        is_super_over=is_super_over,
        batter_id=batter,
        bowler_id=bowler,
        non_striker_id=non_striker,
        batting_team=batting_team,
        bowling_team=bowling_team,
        batting_team_id=batting_team_id,
        bowling_team_id=bowling_team_id,
        venue_id=venue_id,
        season_raw=season_raw,
        season_start_year=season_start_year,
        start_date=start_date,
    )


def _dismissal(match_id, innings_number, delivery_id, kind, player_out, bowler, is_bowler_wicket, is_team_wicket, **kw):
    delivery_index = int(delivery_id.rsplit("_", 1)[-1])
    row = dict(
        match_id=match_id,
        innings_number=innings_number,
        delivery_id=delivery_id,
        dismissal_index=0,
        kind=kind,
        player_out=player_out,
        fielders=[],
        is_bowler_wicket=is_bowler_wicket,
        is_team_wicket=is_team_wicket,
        is_recognized_kind=True,
        player_out_id=player_out,
        bowler=bowler,
        bowler_id=bowler,
        batting_team="Home",
        bowling_team="Away",
        batting_team_id="home",
        bowling_team_id="away",
        venue_id="test_venue",
        season_raw="2023",
        season_start_year=2023,
        start_date="2023-04-01",
        is_super_over=False,
        over_number=delivery_index // 6,
    )
    row.update(kw)
    return row


@pytest.fixture
def synthetic_analytics_db():
    con = duckdb.connect(":memory:")

    deliveries = [
        # Match m1, innings 1: "P1" bats, faces 6 legal balls: 0,4,0,1,6,0 = 11 runs, then out (caught) on 7th.
        _delivery("m1", 1, 0, "P1", "B1", batter_runs=0, total_runs=0),
        _delivery("m1", 1, 1, "P1", "B1", batter_runs=4, total_runs=4),
        _delivery("m1", 1, 2, "P1", "B1", batter_runs=0, total_runs=0),
        _delivery("m1", 1, 3, "P1", "B1", wides=1, total_runs=1),  # illegal, batter can't score
        _delivery("m1", 1, 4, "P1", "B1", batter_runs=1, total_runs=1),
        _delivery("m1", 1, 5, "P1", "B1", batter_runs=6, total_runs=6),
        _delivery("m1", 1, 6, "P1", "B1", batter_runs=0, total_runs=0),
        _delivery("m1", 1, 7, "P1", "B1", noballs=1, byes=2, total_runs=3),
        _delivery("m1", 1, 8, "P1", "B1", batter_runs=0, total_runs=0, is_wicket=True),  # caught
        # Match m2, innings 1: "P1" hits many sixes to reach 102 (tests "hundreds" bucket), not out.
        *[_delivery("m2", 1, i, "P1", "B1", batter_runs=6, total_runs=6) for i in range(17)],
        # Match m3, innings 1: "P1" scores exactly 55 then not out (tests "fifties" bucket, not hundreds).
        *[_delivery("m3", 1, i, "P1", "B1", batter_runs=5, total_runs=5) for i in range(11)],
        # Match m4, innings 1: "P1" run out at the non-striker's end, 0 balls faced (edge case).
        _delivery("m4", 1, 0, "P2", "B1", non_striker="P1", batter_runs=1, total_runs=1),
        _delivery("m4", 1, 1, "P2", "B1", non_striker="P1", batter_runs=0, total_runs=0, is_wicket=True),
        # Match m5, innings 3 (Super Over): P1 scores runs -- must be excluded by default.
        _delivery("m5", 3, 0, "P1", "B1", batter_runs=6, total_runs=6, is_super_over=True),
    ]

    dismissals = [
        _dismissal("m1", 1, "m1_1_8", "caught", "P1", "B1", is_bowler_wicket=True, is_team_wicket=True),
        _dismissal("m4", 1, "m4_1_1", "run out", "P1", "B1", is_bowler_wicket=False, is_team_wicket=True),
    ]

    matches = [
        dict(
            match_id="m1",
            source_file="m1.json",
            source_data_version="1.2.0",
            season_raw="2023",
            season_start_year=2023,
            start_date="2023-04-01",
            dates=["2023-04-01"],
            city=None,
            venue_raw="Test Venue",
            venue_id="test_venue",
            event_name="Test League",
            match_number=1,
            stage=None,
            team_type="club",
            gender="male",
            match_type="T20",
            overs_scheduled=20,
            balls_per_over=6,
            teams=["Home", "Away"],
            toss_winner="Home",
            toss_decision="bat",
            winner="Home",
            win_by_runs=10.0,
            win_by_wickets=None,
            result_special=None,
            eliminator_winner=None,
            dls_applied=False,
            player_of_match=["P1"],
        )
    ]
    for mid in ["m2", "m3", "m4", "m5"]:
        m = dict(matches[0])
        m["match_id"] = mid
        m["source_file"] = f"{mid}.json"
        matches.append(m)

    con.execute("CREATE TABLE deliveries_resolved AS SELECT unnest(?, recursive := true)", [deliveries])
    con.execute("CREATE TABLE dismissals_resolved AS SELECT unnest(?, recursive := true)", [dismissals])
    con.execute("CREATE TABLE matches AS SELECT unnest(?, recursive := true)", [matches])
    # `result_special`/`winner` are always-non-null-or-always-null in this small
    # fixture, so DuckDB infers an untyped NULL column for some of them; force a
    # real type so later UPDATE statements (used by team-result tests) can assign
    # VARCHAR values into them.
    con.execute("ALTER TABLE matches ALTER COLUMN result_special SET DATA TYPE VARCHAR")
    con.execute("ALTER TABLE matches ALTER COLUMN winner SET DATA TYPE VARCHAR")
    con.execute("ALTER TABLE matches ALTER COLUMN eliminator_winner SET DATA TYPE VARCHAR")
    con.execute(
        "CREATE TABLE players AS SELECT * FROM (VALUES "
        "('P1', 'Player One', []), ('P2', 'Player Two', []), ('B1', 'Bowler One', [])) "
        "AS t(player_id, display_name, known_aliases)"
    )
    con.execute(
        "CREATE TABLE teams AS SELECT * FROM (VALUES ('home', 'Home'), ('away', 'Away')) AS t(team_id, raw_name)"
    )
    con.execute(
        "CREATE TABLE venues AS SELECT * FROM (VALUES ('test_venue', 'Test Venue', ['Test Venue'], NULL)) "
        "AS t(venue_id, display_name, raw_names, city)"
    )
    con.execute(
        "CREATE TABLE innings_state AS SELECT "
        "match_id, innings_number, "
        "SUM(CASE WHEN is_legal_delivery THEN 1 ELSE 0 END) AS legal_balls_bowled, "
        "SUM(total_runs) AS rules_total_runs, "
        "0 AS rules_team_wickets, 0 AS rules_bowler_wickets, "
        "COUNT(*) AS rules_delivery_count, "
        "'0.0' AS overs_display, 0.0 AS overs_numeric, "
        "any_value(batting_team) AS batting_team, any_value(is_super_over) AS is_super_over, "
        "SUM(total_runs) AS total_runs, 0 AS total_wickets, COUNT(*) AS delivery_count, "
        "NULL::DOUBLE AS target_runs, NULL::DOUBLE AS target_overs "
        "FROM deliveries_resolved GROUP BY match_id, innings_number"
    )

    yield con
    con.close()


@pytest.fixture
def resolution_db():
    """A tiny in-memory DB with only `players`/`teams`/`venues`/`matches` populated --
    entity resolution (tests/unit/test_query_engine_resolution.py,
    test_query_engine_normalize.py, test_query_engine_pipeline.py) never touches
    delivery-level tables, so this is deliberately separate from
    `synthetic_analytics_db`. Covers exact/alias/case/surname/ambiguous/not-found
    scenarios for players, full-name/abbreviation/historical-identity scenarios for
    teams, and exact/substring/ambiguous scenarios for venues.
    """
    con = duckdb.connect(":memory:")

    con.execute(
        "CREATE TABLE players AS SELECT * FROM (VALUES "
        "('p1', 'V Kohli', []), "
        "('p2', 'T Kohli', []), "
        "('p3', 'MS Dhoni', ['Mahi']), "
        "('p4', 'RG Sharma', []), "
        "('p5', 'R Sharma', []), "
        "('p6', 'SK Raina', [])"
        ") AS t(player_id, display_name, known_aliases)"
    )
    con.execute(
        "CREATE TABLE teams AS SELECT * FROM (VALUES "
        "('csk', 'Chennai Super Kings'), "
        "('mi', 'Mumbai Indians'), "
        "('rcb_old', 'Royal Challengers Bangalore'), "
        "('rcb_new', 'Royal Challengers Bengaluru')"
        ") AS t(team_id, raw_name)"
    )
    con.execute(
        "CREATE TABLE venues AS SELECT * FROM (VALUES "
        "('wankhede', 'Wankhede Stadium', ['Wankhede Stadium', 'Wankhede Stadium, Mumbai'], 'Mumbai'), "
        "('chinnaswamy', 'M Chinnaswamy Stadium', ['M Chinnaswamy Stadium'], 'Bangalore'), "
        "('eden', 'Eden Gardens', ['Eden Gardens'], 'Kolkata')"
        ") AS t(venue_id, display_name, raw_names, city)"
    )
    con.execute(
        "CREATE TABLE matches AS SELECT * FROM (VALUES "
        "('m1', '2016', 2016), "
        "('m2', '2007/08', 2007), "
        "('m3', '2019', 2019)"
        ") AS t(match_id, season_raw, season_start_year)"
    )

    yield con
    con.close()


@pytest.fixture
def match_intelligence_db():
    """A tiny hand-constructed 4-over-per-innings match ("mi1") with fully correct
    running state (`legal_ball_number`, `innings_runs_after_delivery`,
    `innings_wickets_after_delivery`) for testing `match_intelligence` -- unlike
    `synthetic_analytics_db`, whose `_delivery()` helper hardcodes these running-state
    columns to 0 (fine for Phase 3/4's independent SQL aggregation, not for Phase 8's
    reconstruction, which reads them directly as source of truth).

    Innings 1 (Home, 4 overs = 24 legal balls, no extras):
      over0-1: P1 (striker throughout) & P2 (non-striker throughout, 0 balls faced)
        add 18 runs, ending in a RUN OUT of the non-striker P2 (tests non-striker
        dismissal handling -- CLAUDE.md rule 15's "0 balls faced" case, here for a
        partnership rather than a leaderboard).
      over2: P1 & P3 add 2 runs (a deliberately slow patch), ending with P1 CAUGHT --
        together with the P2 run-out, this is a 2-wickets-for-8-runs stretch across
        overs 1-2 (score 12 -> 20), a clean, hand-verified collapse-detection case.
      over3: P3 & P4 add 16 runs, unbeaten at the end of the innings (36/2).
    Innings 2 (Away, chasing 37, target_overs=4.0 = 24 legal balls): P5 & P6 add 22
      runs (over0-2), P5 caught on the last ball of over2; P6 & P7 add the remaining
      15 runs, reaching the target on the very last ball of the innings (37/1) -- a
      clean successful last-ball chase.
    """
    con = duckdb.connect(":memory:")

    def build_innings(match_id: str, innings_number: int, overs: list[list[dict]], batting_team_id: str, bowling_team_id: str):
        deliveries, dismissals = [], []
        score = wickets = legal_balls = 0
        idx = 0
        for over_number, over_balls in enumerate(overs):
            for seq, ball in enumerate(over_balls):
                score += ball["runs"]
                is_wicket = ball.get("wicket", False)
                if is_wicket:
                    wickets += 1
                legal_balls += 1
                delivery_id = f"{match_id}_{innings_number}_{idx}"
                deliveries.append(
                    dict(
                        match_id=match_id, innings_number=innings_number, delivery_id=delivery_id, delivery_index=idx,
                        over_number=over_number, delivery_sequence_in_over=seq, is_legal_delivery=True,
                        legal_ball_number=legal_balls, batter_id=ball["batter"], non_striker_id=ball["non_striker"],
                        bowler_id=ball["bowler"], batter_runs=ball["runs"], total_runs=ball["runs"], is_wicket=is_wicket,
                        innings_runs_after_delivery=score, innings_wickets_after_delivery=wickets,
                        batting_team_id=batting_team_id, bowling_team_id=bowling_team_id,
                        venue_id="test_venue", season_raw="2023", start_date="2023-04-01",
                        counts_as_batter_ball=True, non_boundary=False, bowler_runs_conceded=ball["runs"],
                        is_super_over=False,
                    )
                )
                if is_wicket:
                    dismissals.append(
                        dict(
                            match_id=match_id, innings_number=innings_number, delivery_id=delivery_id,
                            kind=ball["kind"], player_out_id=ball["player_out"], bowler_id=ball["bowler"],
                            is_bowler_wicket=ball["kind"] != "run out", is_team_wicket=True,
                        )
                    )
                idx += 1
        return deliveries, dismissals, score, wickets, legal_balls

    innings1_overs = [
        [dict(batter="P1", non_striker="P2", bowler="B1", runs=r) for r in [1, 1, 4, 0, 6, 0]],
        [
            *[dict(batter="P1", non_striker="P2", bowler="B1", runs=r) for r in [0, 1, 1, 4, 0]],
            dict(batter="P1", non_striker="P2", bowler="B1", runs=0, wicket=True, kind="run out", player_out="P2"),
        ],
        [
            *[dict(batter="P1", non_striker="P3", bowler="B1", runs=r) for r in [0, 0, 1, 0, 1]],
            dict(batter="P1", non_striker="P3", bowler="B1", runs=0, wicket=True, kind="caught", player_out="P1"),
        ],
        [dict(batter="P3", non_striker="P4", bowler="B2", runs=r) for r in [4, 4, 1, 6, 0, 1]],
    ]
    innings2_overs = [
        [dict(batter="P5", non_striker="P6", bowler="B2", runs=r) for r in [2, 1, 1, 2, 1, 1]],
        [dict(batter="P5", non_striker="P6", bowler="B2", runs=r) for r in [1, 1, 4, 1, 1, 1]],
        [
            *[dict(batter="P5", non_striker="P6", bowler="B1", runs=r) for r in [1, 1, 1, 1, 1]],
            dict(batter="P5", non_striker="P6", bowler="B1", runs=0, wicket=True, kind="caught", player_out="P5"),
        ],
        [dict(batter="P6", non_striker="P7", bowler="B1", runs=r) for r in [4, 4, 4, 1, 1, 1]],
    ]

    d1, w1, score1, wkts1, balls1 = build_innings("mi1", 1, innings1_overs, "home", "away")
    d2, w2, score2, wkts2, balls2 = build_innings("mi1", 2, innings2_overs, "away", "home")
    assert score1 == 36 and wkts1 == 2 and balls1 == 24
    assert score2 == 37 and wkts2 == 1 and balls2 == 24

    con.execute("CREATE TABLE deliveries_resolved AS SELECT unnest(?, recursive := true)", [d1 + d2])
    con.execute("CREATE TABLE dismissals_resolved AS SELECT unnest(?, recursive := true)", [w1 + w2])
    con.execute(
        "CREATE TABLE players AS SELECT * FROM (VALUES "
        "('P1','Player One',[]),('P2','Player Two',[]),('P3','Player Three',[]),('P4','Player Four',[]),"
        "('P5','Player Five',[]),('P6','Player Six',[]),('P7','Player Seven',[]),"
        "('B1','Bowler One',[]),('B2','Bowler Two',[])) AS t(player_id, display_name, known_aliases)"
    )
    con.execute("CREATE TABLE teams AS SELECT * FROM (VALUES ('home','Home'),('away','Away')) AS t(team_id, raw_name)")
    con.execute(
        "CREATE TABLE venues AS SELECT * FROM (VALUES ('test_venue','Test Venue',['Test Venue'],'Test City')) "
        "AS t(venue_id, display_name, raw_names, city)"
    )
    con.execute(
        "CREATE TABLE matches AS SELECT * FROM (VALUES ("
        "'mi1', '2023', '2023-04-01', 'test_venue', ['Home','Away'], 'Home', 'bat', 'Away', NULL, 9.0, "
        "NULL, NULL, false, NULL, ['P6']"
        ")) AS t(match_id, season_raw, start_date, venue_id, teams, toss_winner, toss_decision, winner, "
        "win_by_runs, win_by_wickets, result_special, eliminator_winner, dls_applied, stage, player_of_match)"
    )
    con.execute(
        "CREATE TABLE innings_state AS SELECT * FROM (VALUES "
        f"('mi1', 1, 'Home', false, {score1}, {wkts1}, {balls1}, '4.0', NULL, NULL), "
        f"('mi1', 2, 'Away', false, {score2}, {wkts2}, {balls2}, '4.0', 37.0, 4.0)"
        ") AS t(match_id, innings_number, batting_team, is_super_over, rules_total_runs, rules_team_wickets, "
        "legal_balls_bowled, overs_display, target_runs, target_overs)"
    )

    yield con
    con.close()
