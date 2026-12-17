"""Builds a `MatchAnalysis` for one match of the all-format database.

Everything is derived from the rules-enriched columns (CLAUDE.md rule 14):
`is_legal_delivery`, `counts_as_batter_ball`, `bowler_runs_conceded`,
`team_wickets_this_delivery`, `bowler_wickets_this_delivery` -- never recomputed from
raw extras here. One pass over the match's deliveries (a few thousand at most) builds
the scorecards, partnerships, phases, overs and the ball-by-ball replay timeline."""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

import duckdb

from ipl_intelligence.matchcentre.formats import phase_key, phases_for
from ipl_intelligence.matchcentre.model import (
    BatterLine, BatterNow, BowlerLine, BowlerNow, ChaseNow, Extras, FallOfWicket, InningsAnalysis, MatchAnalysis, MatchHeader,
    OverLine, Partnership, PhaseLine, PlayerRef, ScoringBreakdown, TimelineBall,
)
from ipl_intelligence.rules.overs import (
    cricket_notation_value_to_legal_balls, is_maiden_over, legal_balls_to_cricket_notation, legal_balls_to_numeric_overs,
)


class MatchNotFound(LookupError):
    pass


def _n(v) -> int:
    """Missing extras columns arrive as NaN/None -> 0."""
    if v is None:
        return 0
    try:
        return 0 if math.isnan(v) else int(v)
    except TypeError:
        return int(v)


def _rate(runs: int, legal_balls: int) -> float | None:
    return round(runs / legal_balls_to_numeric_overs(legal_balls), 2) if legal_balls else None


def dismissal_text(kind: str, bowler: str | None, fielders: list[str] | None) -> str:
    fielders = [f for f in (fielders or []) if f]
    f = fielders[0] if fielders else None
    b = bowler or ""
    return {
        "caught": f"c {f} b {b}" if f else f"c ? b {b}",
        "caught and bowled": f"c & b {b}",
        "bowled": f"b {b}",
        "lbw": f"lbw b {b}",
        "stumped": f"st {f} b {b}" if f else f"st b {b}",
        "hit wicket": f"hit wicket b {b}",
        "run out": f"run out ({' / '.join(fielders)})" if fielders else "run out",
    }.get(kind, kind)


def result_line(m: dict) -> tuple[str, str]:
    """(result text, result_kind) from the match row."""
    method = " (DLS method)" if m["dls_applied"] else ""
    if m["outcome_method"] == "Awarded" and m["winner"]:
        return f"{m['winner']} were awarded the match", "win"
    if m["winner"]:
        if _present(m.get("win_by_innings")):
            return f"{m['winner']} won by an innings and {int(m['win_by_runs'])} runs", "win"
        if _present(m.get("win_by_runs")):
            r = int(m["win_by_runs"])
            return f"{m['winner']} won by {r} run{'s' if r != 1 else ''}{method}", "win"
        if _present(m.get("win_by_wickets")):
            w = int(m["win_by_wickets"])
            return f"{m['winner']} won by {w} wicket{'s' if w != 1 else ''}{method}", "win"
        return f"{m['winner']} won", "win"
    special = m.get("result_special")
    if special == "tie":
        tail = f" ({m['eliminator_winner']} won the Super Over)" if m.get("eliminator_winner") else ""
        return f"Match tied{tail}", "tie"
    if special == "draw":
        return "Match drawn", "draw"
    return "No result", "no result"


def _present(v) -> bool:
    """A real value -- not None and not pandas' NaN (which is truthy)."""
    return v is not None and not _isnan(v)


def _isnan(v) -> bool:
    try:
        return math.isnan(v)
    except TypeError:
        return False


@dataclass
class _Bat:
    player_id: str | None
    name: str
    order: int
    runs: int = 0
    balls: int = 0
    fours: int = 0
    sixes: int = 0
    dots: int = 0
    out_text: str | None = None
    not_out_status: str | None = None


@dataclass
class _Bowl:
    player_id: str | None
    name: str
    legal: int = 0
    runs: int = 0
    wickets: int = 0
    wides: int = 0
    noballs: int = 0
    dots: int = 0
    overs: dict = field(default_factory=dict)  # over_number -> [legal, bowler_runs]


def records(cursor) -> list[dict]:
    """Rows as dicts with real None for SQL NULL (pandas would turn them into a truthy
    NaN in mixed columns)."""
    cols = [c[0] for c in cursor.description]
    return [dict(zip(cols, row)) for row in cursor.fetchall()]


def _load(match_id: str, con: duckdb.DuckDBPyConnection):
    m = records(con.execute("SELECT * FROM matches WHERE match_id = ?", [match_id]))
    if not m:
        raise MatchNotFound(match_id)
    match = m[0]
    innings = records(con.execute("SELECT * FROM innings WHERE match_id = ? ORDER BY innings_number", [match_id]))
    deliveries = records(con.execute("SELECT * FROM deliveries_resolved WHERE match_id = ? ORDER BY innings_number, delivery_index",
                                     [match_id]))
    dismissals = records(con.execute(
        "SELECT * FROM dismissals_resolved WHERE match_id = ? ORDER BY innings_number, delivery_id, dismissal_index", [match_id]))
    venue = con.execute("SELECT display_name, city FROM venues WHERE venue_id = ?", [match["venue_id"]]).fetchone()
    teams = dict(con.execute("SELECT raw_name, team_id FROM teams WHERE raw_name IN (?, ?)", list(match["teams"])).fetchall())
    reg = dict(con.execute("SELECT raw_name, player_id FROM player_registry WHERE match_id = ?", [match_id]).fetchall())
    return match, innings, deliveries, dismissals, venue, teams, reg


def _targets(match: dict, innings_rows: list[dict]) -> dict[int, int]:
    """Runs needed to win when each chasing innings starts. Limited overs: the source's
    (DLS-adjusted) target. Test: the 4th innings needs (opponent total - own earlier
    total + 1), every total including penalty runs."""
    out: dict[int, int] = {}
    totals = [(r["batting_team"], int(r["total_runs"]) + int(r["penalty_runs_pre"]) + int(r["penalty_runs_post"]))
              for r in innings_rows]
    for idx, r in enumerate(innings_rows):
        if r["is_super_over"]:
            if r.get("target_runs") is not None and not _isnan(r["target_runs"]):
                out[r["innings_number"]] = int(r["target_runs"])
            continue
        if match["format"] != "Test":
            if r.get("target_runs") is not None and not _isnan(r["target_runs"]):
                out[r["innings_number"]] = int(r["target_runs"])
        elif idx == 3:
            team = r["batting_team"]
            own = sum(t for b, t in totals[:3] if b == team)
            opp = sum(t for b, t in totals[:3] if b != team)
            out[r["innings_number"]] = opp - own + 1
    return out


def build_match_analysis(match_id: str, con: duckdb.DuckDBPyConnection) -> MatchAnalysis:
    match, innings_rows, deliveries, dismissals, venue, team_ids, reg = _load(match_id, con)
    fmt = match["format"]
    bpo = int(match["balls_per_over"])
    text, kind = result_line(match)
    header = MatchHeader(
        match_id=match_id, format=fmt, gender=match["gender"], event_name=match["event_name"] or "",
        match_number=None if _isnan(match["match_number"]) or match["match_number"] is None else int(match["match_number"]),
        match_type_number=None if match["match_type_number"] is None or _isnan(match["match_type_number"]) else int(match["match_type_number"]),
        season=str(match["season_raw"]), dates=[str(d)[:10] for d in match["dates"]], venue_id=match["venue_id"],
        venue_name=venue[0] if venue else match["venue_raw"], city=match["city"] or (venue[1] if venue else None),
        teams=list(match["teams"]), team_ids=[team_ids.get(t, t) for t in match["teams"]],
        toss_winner=match["toss_winner"], toss_decision=match["toss_decision"], result=text, result_kind=kind,
        winner=match["winner"], outcome_method=match["outcome_method"],
        player_of_match=[PlayerRef(player_id=reg.get(p), name=p) for p in (list(match["player_of_match"]) if match["player_of_match"] is not None else [])],
        overs_scheduled=None if match["overs_scheduled"] is None or _isnan(match["overs_scheduled"]) else int(match["overs_scheduled"]),
    )

    dis_by_delivery = defaultdict(list)
    for d in dismissals:
        dis_by_delivery[d["delivery_id"]].append(d)
    by_innings = defaultdict(list)
    for d in deliveries:
        by_innings[int(d["innings_number"])].append(d)
    targets = _targets(match, innings_rows)

    innings_out: list[InningsAnalysis] = []
    timeline: list[TimelineBall] = []
    prev_team = None
    for idx, inn in enumerate(innings_rows):
        n = int(inn["innings_number"])
        balls = by_innings.get(n, [])
        bat_team = inn["batting_team"]
        bowl_team = next((t for t in match["teams"] if t != bat_team), "")
        follow_on = fmt == "Test" and idx == 2 and prev_team == bat_team
        prev_team = bat_team
        phases = phases_for(fmt, list(inn["powerplays"]) if inn.get("powerplays") is not None else None, bool(inn["is_super_over"]))
        target = targets.get(n)
        target_balls = None
        if target is not None and fmt != "Test":
            if inn.get("target_overs") is not None and not _isnan(inn["target_overs"]):
                target_balls = cricket_notation_value_to_legal_balls(float(inn["target_overs"]))
            elif header.overs_scheduled:
                target_balls = header.overs_scheduled * bpo
        penalty = int(inn["penalty_runs_pre"]) + int(inn["penalty_runs_post"])

        bats: dict[str, _Bat] = {}
        bowls: dict[str, _Bowl] = {}
        extras = Extras(penalty=penalty)
        scoring = defaultdict(int)
        fow: list[FallOfWicket] = []
        partnerships: list[Partnership] = []
        phase_acc = {p.key: defaultdict(int) for p in phases}
        overs_acc: dict[int, dict] = {}
        score, wkts, legal = int(inn["penalty_runs_pre"]), 0, 0
        pair: tuple[str, str] | None = None
        p_runs = p_balls = 0
        p_wicket = 1
        p_contrib: dict[str, list[int]] = defaultdict(lambda: [0, 0])

        def bat(name, pid):
            if name not in bats:
                bats[name] = _Bat(pid, name, len(bats) + 1)
                return True
            return False

        def close_partnership(unbroken: bool):
            if pair is None:
                return
            a, b = pair
            partnerships.append(Partnership(
                wicket=p_wicket, runs=p_runs, balls=p_balls,
                batter1=PlayerRef(player_id=bats[a].player_id, name=a), batter1_runs=p_contrib[a][0], batter1_balls=p_contrib[a][1],
                batter2=PlayerRef(player_id=bats[b].player_id, name=b), batter2_runs=p_contrib[b][0], batter2_balls=p_contrib[b][1],
                unbroken=unbroken,
            ))

        for d in balls:
            events: list[str] = []
            striker, ns, bowler = d["batter"], d["non_striker"], d["bowler"]
            if bat(striker, d["batter_id"]):
                events.append("new_batter")
            if bat(ns, d["non_striker_id"]):
                events.append("new_batter")
            if bowler not in bowls:
                bowls[bowler] = _Bowl(d["bowler_id"], bowler)
                events.append("new_bowler")
            new_pair = tuple(sorted((striker, ns)))
            if pair != new_pair:
                close_partnership(False)
                pair, p_runs, p_balls, p_contrib = new_pair, 0, 0, defaultdict(lambda: [0, 0])
                p_wicket = wkts + 1  # a stand broken by a retirement continues for the same wicket

            is_legal = bool(d["is_legal_delivery"])
            faced = bool(d["counts_as_batter_ball"])
            br = int(d["batter_runs"])
            total = int(d["total_runs"])
            boundary = not bool(d["non_boundary"])
            w, nb, b, lb, pen = _n(d["wides"]), _n(d["noballs"]), _n(d["byes"]), _n(d["legbyes"]), _n(d["penalty"])
            bowler_runs = int(d["bowler_runs_conceded"])
            team_w = int(d["team_wickets_this_delivery"])
            bowl_w = int(d["bowler_wickets_this_delivery"])
            over = int(d["over_number"])

            s = bats[striker]
            before = s.runs
            s.runs += br
            if faced:
                s.balls += 1
                if br == 0:
                    s.dots += 1
                    scoring["dots"] += 1
                elif br in (1, 2, 3):
                    scoring[{1: "ones", 2: "twos", 3: "threes"}[br]] += 1
                elif br == 4 and boundary:
                    scoring["fours"] += 1
                elif br == 6 and boundary:
                    scoring["sixes"] += 1
                else:
                    scoring["other"] += 1
            if br == 4 and boundary:
                s.fours += 1
                events.append("four")
            elif br == 6 and boundary:
                s.sixes += 1
                events.append("six")
            for mark, tag in ((50, "fifty"), (100, "hundred"), (150, "one_fifty"), (200, "double_hundred"), (250, "two_fifty"), (300, "triple_hundred")):
                if before < mark <= s.runs:
                    events.append(tag)

            bw = bowls[bowler]
            bw.runs += bowler_runs
            bw.wickets += bowl_w
            bw.wides += w
            bw.noballs += nb
            if is_legal:
                bw.legal += 1
                if bowler_runs == 0:
                    bw.dots += 1
            o = bw.overs.setdefault(over, [0, 0])
            o[0] += int(is_legal)
            o[1] += bowler_runs

            extras.byes += b
            extras.legbyes += lb
            extras.wides += w
            extras.noballs += nb
            extras.penalty += pen

            p_before = p_runs
            p_runs += total
            p_balls += int(is_legal)
            p_contrib[striker][0] += br
            p_contrib[striker][1] += int(faced)
            for mark, tag in ((50, "partnership_50"), (100, "partnership_100"), (150, "partnership_150"), (200, "partnership_200")):
                if p_before < mark <= p_runs:
                    events.append(tag)

            score_before = score
            score += total
            legal += int(is_legal)
            step = 100 if fmt == "Test" else 50
            for mark in range((score_before // step + 1) * step, score + 1, step):
                if mark > 0:
                    events.append(f"team_{mark}")

            ph = phase_acc[phase_key(phases, over)]
            ph["runs"] += total
            ph["legal"] += int(is_legal)
            ph["wickets"] += team_w
            ph["fours"] += int(br == 4 and boundary)
            ph["sixes"] += int(br == 6 and boundary)
            ph["dots"] += int(is_legal and total == 0)
            oa = overs_acc.setdefault(over, {"runs": 0, "wickets": 0, "bowlers": []})
            oa["runs"] += total
            oa["wickets"] += team_w
            if bowler not in oa["bowlers"]:
                oa["bowlers"].append(bowler)

            wicket_info = None
            for dis in dis_by_delivery.get(d["delivery_id"], []):
                out_name = dis["player_out"]
                fielders = list(dis["fielders"]) if dis["fielders"] is not None else []
                txt = dismissal_text(dis["kind"], dis["bowler"], fielders)
                bat(out_name, dis["player_out_id"])
                if dis["is_team_wicket"]:
                    bats[out_name].out_text = txt
                    wkts += 1
                    fow.append(FallOfWicket(wicket=wkts, runs=score, overs=legal_balls_to_cricket_notation(legal),
                                            player_id=dis["player_out_id"], name=out_name))
                    wicket_info = {"player_id": dis["player_out_id"], "name": out_name, "kind": dis["kind"], "text": txt}
                    events.append("wicket")
                else:
                    bats[out_name].not_out_status = dis["kind"]
            if wicket_info is not None:
                close_partnership(False)
                pair = None

            chase = None
            if target is not None:
                need = target - score
                left = None if target_balls is None else target_balls - legal
                chase = ChaseNow(runs_needed=max(need, 0), balls_left=left,
                                 required_rate=round(need * 6 / left, 2) if left and left > 0 and need > 0 else None)
            nsb = bats.get(ns)
            timeline.append(TimelineBall(
                i=len(timeline), innings=n, over_label=str(d["actual_delivery"]), legal=is_legal,
                batter_id=d["batter_id"], non_striker_id=d["non_striker_id"], bowler_id=d["bowler_id"],
                runs_batter=br, extras=total - br, total=total,
                extra_type="wd" if w else "nb" if nb else "b" if b else "lb" if lb else "pen" if pen else None,
                wicket=wicket_info, score=score, wickets=wkts, overs=legal_balls_to_cricket_notation(legal),
                striker=BatterNow(player_id=s.player_id, runs=s.runs, balls=s.balls),
                non_striker=BatterNow(player_id=nsb.player_id if nsb else None, runs=nsb.runs if nsb else 0, balls=nsb.balls if nsb else 0),
                bowler=BowlerNow(player_id=bw.player_id, overs=legal_balls_to_cricket_notation(bw.legal), legal_balls=bw.legal,
                                 runs=bw.runs, wickets=bw.wickets),
                partnership_runs=p_runs if pair else 0, partnership_balls=p_balls if pair else 0, chase=chase, events=events,
            ))
        close_partnership(True)
        score += int(inn["penalty_runs_post"])
        extras.total = extras.byes + extras.legbyes + extras.wides + extras.noballs + extras.penalty

        batting = []
        for bline in sorted(bats.values(), key=lambda x: x.order):
            dismissal = bline.out_text or (bline.not_out_status or "not out")
            batting.append(BatterLine(
                player_id=bline.player_id, name=bline.name, order=bline.order, runs=bline.runs, balls=bline.balls,
                fours=bline.fours, sixes=bline.sixes, strike_rate=round(100 * bline.runs / bline.balls, 2) if bline.balls else None,
                dismissal=dismissal, not_out=bline.out_text is None,
            ))
        bowling = []
        for bl in bowls.values():
            shared = {ov for ov in bl.overs if sum(1 for other in bowls.values() if ov in other.overs) > 1}
            maidens = sum(1 for ov, (lg, r) in bl.overs.items() if is_maiden_over(lg, r, bpo, single_bowler=ov not in shared))
            bowling.append(BowlerLine(
                player_id=bl.player_id, name=bl.name, overs=legal_balls_to_cricket_notation(bl.legal), legal_balls=bl.legal,
                maidens=maidens, runs=bl.runs, wickets=bl.wickets, economy=_rate(bl.runs, bl.legal),
                wides=bl.wides, noballs=bl.noballs, dots=bl.dots,
            ))
        phase_lines = []
        for p in phases:
            a = phase_acc[p.key]
            if not a["legal"] and not a["runs"]:
                continue
            phase_lines.append(PhaseLine(key=p.key, label=p.label, first_over=p.first + 1, last_over=None if p.last is None else p.last + 1,
                                         runs=a["runs"], wickets=a["wickets"], legal_balls=a["legal"], run_rate=_rate(a["runs"], a["legal"]),
                                         fours=a["fours"], sixes=a["sixes"], dots=a["dots"]))
        overs_detail, cr, cw = [], int(inn["penalty_runs_pre"]), 0
        for ov in sorted(overs_acc):
            a = overs_acc[ov]
            cr += a["runs"]
            cw += a["wickets"]
            overs_detail.append(OverLine(over=ov + 1, runs=a["runs"], wickets=a["wickets"], cumulative_runs=cr, cumulative_wickets=cw,
                                         bowlers=a["bowlers"]))
        boundary_runs = 4 * scoring["fours"] + 6 * scoring["sixes"]
        innings_out.append(InningsAnalysis(
            innings_number=n, batting_team=bat_team, batting_team_id=team_ids.get(bat_team, bat_team), bowling_team=bowl_team,
            is_super_over=bool(inn["is_super_over"]), runs=score, wickets=wkts, legal_balls=legal,
            overs=legal_balls_to_cricket_notation(legal), run_rate=_rate(score, legal), declared=bool(inn["declared"]),
            follow_on=follow_on, target=target, target_balls=target_balls, extras=extras, batting=batting, bowling=bowling,
            fall_of_wickets=fow, partnerships=partnerships, phases=phase_lines, overs_detail=overs_detail,
            scoring=ScoringBreakdown(dots=scoring["dots"], ones=scoring["ones"], twos=scoring["twos"], threes=scoring["threes"],
                                     fours=scoring["fours"], sixes=scoring["sixes"], other=scoring["other"], extras=extras.total,
                                     boundary_runs=boundary_runs, boundary_share=round(boundary_runs / score, 4) if score else None),
        ))

    notes = ["Shot direction and pitch position aren't recorded in this data, so there is no wagon wheel or pitch map."]
    if fmt == "Test":
        notes.append("Session and day boundaries aren't recorded ball by ball, so the Test is analysed by innings and ball age.")
    if match["dls_applied"]:
        notes.append("Rain-affected: the chase target and overs were revised (DLS).")
    return MatchAnalysis(header=header, innings=innings_out, timeline=timeline, notes=notes)


def day_before(iso: str) -> str:
    return (date.fromisoformat(iso[:10]) - timedelta(days=1)).isoformat()
