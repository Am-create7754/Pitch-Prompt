"""Match Centre service: the stored post-match analysis and the daily feed.

A finished analysis is stored once as gzip JSON (`data/processed/world/analysis/
<match_id>.json.gz`) and served from there; a stored file whose `analysis_version` is
older than the code's is rebuilt. The daily feed lists recent matches with
deterministic tags (docs/MATCH_CENTRE.md "Tags")."""

from __future__ import annotations

import gzip
import json
import time
from pathlib import Path

import duckdb
from pydantic import BaseModel, Field

from ipl_intelligence.matchcentre.analysis import build_match_analysis, records, result_line
from ipl_intelligence.matchcentre.comparables import timeline_projections
from ipl_intelligence.matchcentre.context import player_cards, venue_profile
from ipl_intelligence.matchcentre.model import MatchAnalysis

ANALYSIS_VERSION = 3
STORE_DIR = Path("data/processed/world/analysis")


def _path(match_id: str, store: Path) -> Path:
    if not match_id.replace("_", "").isalnum():
        raise ValueError(f"invalid match id {match_id!r}")
    return store / f"{match_id}.json.gz"


def load_stored(match_id: str, store: Path = STORE_DIR) -> MatchAnalysis | None:
    path = _path(match_id, store)
    if not path.exists():
        return None
    data = json.loads(gzip.decompress(path.read_bytes()))
    if data.get("analysis_version") != ANALYSIS_VERSION:
        return None
    return MatchAnalysis.model_validate(data)


def full_analysis(match_id: str, con: duckdb.DuckDBPyConnection, store: Path | None = STORE_DIR, rebuild: bool = False) -> MatchAnalysis:
    """The complete analysis (scorecards, timeline, player cards, venue, projections),
    from the store when present; built and stored otherwise."""
    if store is not None and not rebuild:
        stored = load_stored(match_id, store)
        if stored is not None:
            return stored
    analysis = build_match_analysis(match_id, con)
    analysis.players = player_cards(analysis, con)
    analysis.venue = venue_profile(analysis, con)
    analysis.projections = timeline_projections(analysis, con)
    analysis.analysis_version = ANALYSIS_VERSION
    first = con.execute("SELECT min(start_date) FROM matches WHERE format = ? AND gender = ?",
                        [analysis.header.format, analysis.header.gender]).fetchone()[0]
    analysis.notes.append(f"Career, venue and comparable-match figures use Cricsheet's ball-by-ball records of "
                          f"{'men' if analysis.header.gender == 'male' else 'women'}'s {analysis.header.format} internationals "
                          f"from {str(first)[:10]}, up to the day before this match.")
    if store is not None:
        store.mkdir(parents=True, exist_ok=True)
        path = _path(match_id, store)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(gzip.compress(analysis.model_dump_json().encode("utf-8"), compresslevel=6))
        tmp.replace(path)
    return analysis


class FeedInnings(BaseModel):
    team: str
    team_id: str
    runs: int
    wickets: int
    overs: str
    declared: bool = False
    is_super_over: bool = False
    worm: list[int] = Field(default_factory=list)
    """Score at the end of each over (every 10 overs in a Test) -- for the card sparkline."""


class FeedMatch(BaseModel):
    match_id: str
    date: str
    format: str
    gender: str
    event_name: str
    venue_name: str
    city: str | None
    teams: list[str]
    team_ids: list[str]
    result: str
    result_kind: str
    winner: str | None
    innings: list[FeedInnings]
    tags: list[str] = Field(default_factory=list)
    """Deterministic labels (docs/MATCH_CENTRE.md "Tags"), e.g. "Last-over finish"."""
    analysed: bool
    """True when the full analysis is already stored."""


class FeedDay(BaseModel):
    date: str
    matches: list[FeedMatch]


class Feed(BaseModel):
    days: list[FeedDay]
    latest_date: str | None
    total_matches: int
    formats: dict[str, int]
    generated_ms: float


_FEED_SQL = """
SELECT m.match_id, m.start_date, m.format, m.gender, m.event_name, coalesce(v.display_name, m.venue_raw) AS venue_name, m.city,
       m.teams, m.winner, m.win_by_runs, m.win_by_wickets, m.win_by_innings, m.result_special, m.eliminator_winner,
       m.dls_applied, m.outcome_method,
       list(struct_pack(n := i.innings_number, team := i.batting_team, team_id := coalesce(t.team_id, i.batting_team),
                        runs := i.total_runs + i.penalty_runs_pre + i.penalty_runs_post, wkts := s.rules_team_wickets,
                        balls := s.legal_balls_bowled, overs := s.overs_display, declared := i.declared, so := i.is_super_over,
                        target_balls := CASE WHEN i.target_overs IS NOT NULL
                            THEN CAST(floor(i.target_overs) * 6 + round((i.target_overs - floor(i.target_overs)) * 10) AS INTEGER) END)
            ORDER BY i.innings_number) AS inns
FROM (SELECT * FROM matches WHERE {where} ORDER BY start_date DESC, format, match_id LIMIT ?) m
LEFT JOIN venues v USING (venue_id)
JOIN innings i USING (format, match_id)
JOIN innings_state s USING (format, match_id, innings_number)
LEFT JOIN teams t ON t.raw_name = i.batting_team
GROUP BY ALL
ORDER BY m.start_date DESC, m.format, m.match_id
"""


def match_tags(row: dict, inns: list[dict]) -> list[str]:
    """Deterministic labels from the result and innings totals (no judgement calls):
    see docs/MATCH_CENTRE.md "Tags" for each rule."""
    tags: list[str] = []
    regular = [i for i in inns if not i["so"]]
    if any(i["so"] for i in inns):
        tags.append("Super Over")
    if row["dls_applied"]:
        tags.append("Rain-affected (DLS)")
    if row["result_special"] == "tie":
        tags.append("Tied")
    if row["win_by_innings"] is not None and row["win_by_innings"] == row["win_by_innings"]:
        tags.append("Innings victory")
    if row["format"] == "Test" and len(regular) >= 3 and regular[1]["team"] == regular[2]["team"]:
        tags.append("Follow-on")
    wk = row["win_by_wickets"]
    rn = row["win_by_runs"]
    if row["format"] != "Test" and wk is not None and wk == wk and len(regular) >= 2:
        chase = regular[1]
        left = (chase["target_balls"] or 0) - chase["balls"] if chase["target_balls"] else None
        if left is not None and left <= 6:
            tags.append("Last-over finish")
        elif wk <= 2:
            tags.append("Narrow win")
    if rn is not None and rn == rn and not (row["win_by_innings"] == row["win_by_innings"] and row["win_by_innings"]):
        if (row["format"] == "T20" and rn <= 5) or (row["format"] == "ODI" and rn <= 10) or (row["format"] == "Test" and rn <= 25):
            tags.append("Narrow win")
        elif (row["format"] == "T20" and rn >= 70) or (row["format"] == "ODI" and rn >= 150) or (row["format"] == "Test" and rn >= 300):
            tags.append("Big margin")
    if wk is not None and wk == wk and wk >= 9 and row["format"] != "Test":
        tags.append("Big margin")
    big = {"T20": 200, "ODI": 350, "Test": 550}[row["format"]]
    if any(i["runs"] >= big for i in regular):
        tags.append(f"{big}+ total")
    low = {"T20": 80, "ODI": 120, "Test": 100}[row["format"]]
    if any(i["runs"] < low and i["wkts"] == 10 for i in regular):
        tags.append("Collapse to under " + str(low))
    if row["format"] != "Test" and len(regular) >= 2 and row["winner"] == regular[1]["team"] and regular[0]["runs"] >= {"T20": 190, "ODI": 320}[row["format"]]:
        tags.append("Big chase")
    return list(dict.fromkeys(tags))


def feed(con: duckdb.DuckDBPyConnection, days: int = 14, limit: int = 200, match_format: str | None = None,
         gender: str | None = None, store: Path = STORE_DIR) -> Feed:
    """The most recent `days` match days in the dataset (Cricsheet publishes after a
    match ends, so "latest" is the newest date present, not today)."""
    started = time.perf_counter()
    latest = con.execute("SELECT max(start_date) FROM matches").fetchone()[0]
    if latest is None:
        return Feed(days=[], latest_date=None, total_matches=0, formats={}, generated_ms=0.0)
    from datetime import date as _date, timedelta

    cutoff = (_date.fromisoformat(str(latest)[:10]) - timedelta(days=days)).isoformat()
    clauses, params = ["start_date > ?"], [cutoff]
    if match_format:
        clauses.append("format = ?")
        params.append(match_format)
    if gender:
        clauses.append("gender = ?")
        params.append(gender)
    rows = records(con.execute(_FEED_SQL.format(where=" AND ".join(clauses)), [*params, limit]))
    worms: dict[tuple[str, int], list[int]] = {}
    if rows:
        ids = [r["match_id"] for r in rows]
        for mid, inn, scores in con.execute(
            "SELECT match_id, innings_number, list(score ORDER BY balls) FROM ball_states "
            "WHERE match_id IN (SELECT unnest(?)) AND balls % CASE WHEN format = 'Test' THEN 60 ELSE 6 END = 0 "
            "GROUP BY 1, 2", [ids]).fetchall():
            worms[(mid, int(inn))] = [int(x) for x in scores]
    by_day: dict[str, list[FeedMatch]] = {}
    formats: dict[str, int] = {}
    for r in rows:
        inns = list(r["inns"])
        text, kind = result_line(r)
        date = str(r["start_date"])[:10]
        formats[r["format"]] = formats.get(r["format"], 0) + 1
        team_ids = {i["team"]: i["team_id"] for i in inns}
        by_day.setdefault(date, []).append(FeedMatch(
            match_id=r["match_id"], date=date, format=r["format"], gender=r["gender"], event_name=r["event_name"] or "",
            venue_name=r["venue_name"], city=r["city"], teams=list(r["teams"]), team_ids=[team_ids.get(t, t) for t in r["teams"]],
            result=text, result_kind=kind, winner=r["winner"],
            innings=[FeedInnings(team=i["team"], team_id=i["team_id"], runs=int(i["runs"]), wickets=int(i["wkts"]), overs=i["overs"],
                                 declared=bool(i["declared"]), is_super_over=bool(i["so"]),
                                 worm=worms.get((r["match_id"], int(i["n"])), [])) for i in inns],
            tags=match_tags(r, inns), analysed=_path(r["match_id"], store).exists(),
        ))
    return Feed(days=[FeedDay(date=d, matches=ms) for d, ms in by_day.items()], latest_date=str(latest)[:10] if latest else None,
                total_matches=len(rows), formats=formats, generated_ms=round((time.perf_counter() - started) * 1000, 1))
