"""Research designs. A study turns a resolved question into testable hypotheses and
tool steps, may add follow-up steps from what it observes (still within the budget),
and evaluates the collected evidence with explicit, documented rules -- including the
counter-checks. Nothing here queries the database: every number comes from a tool
output (`research.tools`). Wording follows CLAUDE.md rule 18: measured associations,
never "caused".

Verdict rules (docs/RESEARCH_AGENT.md "Evidence and verdicts"):
  comparison hypotheses -- SUPPORTED when the entity is worse than the baseline (Holm-
  adjusted p < 0.05) AND the measure separates its failures from its successes;
  MIXED when only one holds; NOT_SUPPORTED when neither; INCONCLUSIVE below the
  minimum sample.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from ipl_intelligence.research.executor import ExecutionState
from ipl_intelligence.research.model import (
    Evidence,
    Example,
    Hypothesis,
    HypothesisFinding,
    PlanStep,
    Scope,
    Statement,
    Test,
    Verdict,
)
from ipl_intelligence.research.stats import (
    binomial_two_sided,
    holm,
    p_text,
    permutation_mean_diff,
    permutation_ratio_diff,
    two_proportion,
    wilson,
)
from ipl_intelligence.visualization.spec import DataSeries, ReferenceLine, SeriesPoint, VisualizationSpec

ALPHA = 0.05
MIN_CHASES = 10
MIN_GROUP = 5
MIN_TEAM_INNINGS = 8
PHASE_LABEL = {"powerplay": "Powerplay", "middle": "Middle overs", "death": "Death overs"}


@dataclass
class StudyResult:
    executive: str
    findings: list[HypothesisFinding] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)
    synthesis: list[Statement] = field(default_factory=list)
    examples: list[Example] = field(default_factory=list)
    charts: dict[str, VisualizationSpec] = field(default_factory=dict)
    limitations: list[str] = field(default_factory=list)


class EvidenceLog:
    def __init__(self) -> None:
        self.items: list[Evidence] = []

    def add(self, **kw) -> str:
        eid = f"E{len(self.items) + 1}"
        self.items.append(Evidence(id=eid, **kw))
        return eid


def _f(v: float | None, d: int = 2) -> str:
    return "—" if v is None else f"{v:.{d}f}"


def _pct(k: int, n: int) -> str:
    return f"{100 * k / n:.1f}%" if n else "—"


def _rr(line) -> float | None:
    """Run rate for one phase of one innings; None below one over of legal balls."""
    return line.runs / (line.legal_balls / 6) if line.legal_balls >= 6 else None


def _poss(name: str) -> str:
    """"Mumbai Indians'" / "Kohli's"."""
    return f"{name}'" if name.endswith("s") else f"{name}'s"


def _match_title(prefix: str, match_id: str, rows) -> str:
    """"Collapse — Chennai Super Kings vs Gujarat Titans, 29 May 2023": a match named
    by its teams and date (from the innings rows already fetched), never by its id."""
    from datetime import date

    row = next((r for r in rows if r["match_id"] == match_id), None)
    if row is None:
        return prefix
    when = date.fromisoformat(str(row["start_date"])[:10])
    return f"{prefix} — {' vs '.join(row['teams'])}, {when.day} {when:%b %Y}"


def _step(sid, tool, args, purpose, hyps=(), deps=(), expensive=False) -> PlanStep:
    return PlanStep(id=sid, tool=tool, arguments=args, purpose=purpose, hypotheses=list(hyps), depends_on=list(deps), expensive=expensive)


def _inconclusive(h: Hypothesis, why: str) -> HypothesisFinding:
    return HypothesisFinding(hypothesis_id=h.id, statement=h.statement, verdict=Verdict.INCONCLUSIVE, summary=why, limitation=why)


# ---------------------------------------------------------------------------
# Study 1: why did a team struggle (or do well) in chases?
# ---------------------------------------------------------------------------

CHASE_METRICS = [
    # key, hypothesis wording, label, unit, extractor, worse ("lower"/"higher")
    ("pp_rr", "scored more slowly in the powerplay", "Powerplay run rate", "runs per over", lambda p: _rr(p.phases["powerplay"]), "lower"),
    ("pp_wkts", "lost more powerplay wickets", "Powerplay wickets lost", "wickets", lambda p: float(p.phases["powerplay"].wickets), "higher"),
    ("mid_rr", "scored more slowly in the middle overs", "Middle-overs run rate", "runs per over", lambda p: _rr(p.phases["middle"]), "lower"),
    ("mid_wkts", "lost more middle-overs wickets", "Middle-overs wickets lost", "wickets", lambda p: float(p.phases["middle"].wickets), "higher"),
    ("death_rr", "scored more slowly in the death overs", "Death-overs run rate", "runs per over", lambda p: _rr(p.phases["death"]), "lower"),
    ("rrr15", "were further behind the rate after 15 overs", "Required run rate after 15 overs", "runs per over",
     lambda p: p.required_rate_after_middle, "higher"),
]


class ChaseDiagnosis:
    key = "chase_diagnosis"
    label = "Chase diagnosis"

    def hypotheses(self, s: Scope) -> list[Hypothesis]:
        team = s.team_label
        hs = [Hypothesis(
            id="H0", statement=f"{team} won a smaller share of their chases than other teams did ({s.period_label}).",
            metric="chase win rate", evidence_required=[f"{_poss(team)} chases won / played", "other teams' chases won / played"],
            counter_checks=["their chase win rate is at or above other teams'"], tools=["innings_scan"],
        )]
        for i, (key, words, label, unit, _, worse) in enumerate(CHASE_METRICS, start=1):
            hs.append(Hypothesis(
                id=f"H{i}", statement=f"In chases, {team} {words} than other teams.", metric=label,
                evidence_required=[f"{label} in {_poss(team)} chases vs other teams' chases", f"{label} in {_poss(team)} lost vs won chases"],
                counter_checks=[f"{label} no worse than other teams'", f"{label} no different in the chases they won"],
                tools=["innings_scan", "phase_profiles"],
            ))
        hs.append(Hypothesis(
            id="H7", statement=f"{_poss(team)} chases contained more batting collapses than other teams' chases.", metric="share of chases with a collapse",
            evidence_required=["Detective collapses in chase innings"], counter_checks=["collapse share no higher than other teams'",
                                                                                      "collapses equally common in chases they won"],
            tools=["detective_scan"],
        ))
        hs.append(Hypothesis(
            id="H8", statement=f"{team} faced bigger targets than other teams (an alternative explanation).", metric="target",
            evidence_required=["mean target in their chases vs other teams'"], counter_checks=["targets no bigger than other teams'"],
            tools=["innings_scan"],
        ))
        return hs

    def steps(self, s: Scope) -> list[PlanStep]:
        dates = {"date_from": s.date_from, "date_to": s.date_to}
        return [
            _step("S1", "innings_scan", {"team_ids": s.team_ids, "chases_only": True, **dates}, f"{_poss(s.team_label)} chases", ["H0", "H8"]),
            _step("S2", "innings_scan", {"chases_only": True, **dates}, "every team's chases (baseline)", ["H0", "H8"]),
            _step("S3", "phase_profiles", {"match_ids": {"$match_ids": "S2"}}, "phase-by-phase shape of every chase",
                  [f"H{i}" for i in range(1, 7)], ["S2"], expensive=True),
            _step("S4", "detective_scan", {"pattern": "collapse", "match_ids": {"$match_ids": "S1"}}, f"collapses in {_poss(s.team_label)} chases",
                  ["H7"], ["S1"], expensive=True),
            _step("S5", "detective_scan", {"pattern": "collapse", "match_ids": {"$match_ids": "S2"}}, "collapses in every chase (baseline)",
                  ["H7"], ["S2"], expensive=True),
        ]

    def stopping(self, s: Scope) -> list[str]:
        return [f"Stop with every hypothesis inconclusive if {s.team_label} has fewer than {MIN_CHASES} chases in the period.",
                "Stop when the tool-call, time or match-rebuild budget is reached (remaining hypotheses: inconclusive).",
                "One worked example (Phase 9 loss analysis of the heaviest failed chase) at most."]

    def followup(self, s: Scope, state: ExecutionState) -> list[PlanStep]:
        if "S1" not in state.outputs or "S3" not in state.outputs:
            return []
        lost = [r for r in state.outputs["S1"].data if r["result"] == "loss" and r["target_runs"]]
        if not lost:
            return []
        worst = max(lost, key=lambda r: r["target_runs"] - r["runs"])
        return [_step("S6", "match_investigation", {"match_id": worst["match_id"], "team": worst["batting_team"]},
                      "worked example: the heaviest failed chase", [], ["S1"])]

    def evaluate(self, s: Scope, state: ExecutionState, hyps: list[Hypothesis]) -> StudyResult:
        ev = EvidenceLog()
        H = {h.id: h for h in hyps}
        team = s.team_label
        out = state.outputs
        filters = {"team": team, "period": s.period_label, "innings": "chases (2nd innings), full 20-over matches with a result"}
        if "S1" not in out or "S2" not in out:
            return StudyResult(executive="The chase data couldn't be collected, so nothing was concluded.",
                               findings=[_inconclusive(h, "Required data unavailable.") for h in hyps])
        mine = out["S1"].data
        others = [r for r in out["S2"].data if r["batting_team_id"] not in s.team_ids]
        if len(mine) < MIN_CHASES:
            return StudyResult(
                executive=f"Only {len(mine)} {team} chases in {s.period_label} — below the {MIN_CHASES} needed, so nothing was concluded.",
                findings=[_inconclusive(h, f"{len(mine)} chases (minimum {MIN_CHASES}).") for h in hyps],
                limitations=[f"Too few chases ({len(mine)}) for any comparison."],
            )
        won = lambda r: r["result"] == "win"  # noqa: E731
        k1, n1 = sum(map(won, mine)), len(mine)
        k2, n2 = sum(map(won, others)), len(others)
        z, p0 = two_proportion(k1, n1, k2, n2)
        findings, charts, synthesis, examples, limitations = [], {}, [], [], []

        # H0 -- the premise itself.
        e0 = ev.add(hypothesis_id="H0", direction="supports" if (k1 / n1 < k2 / n2 and p0 < ALPHA) else "contradicts",
                    statement=f"{team} won {k1} of {n1} chases ({_pct(k1, n1)}); other teams won {k2} of {n2} ({_pct(k2, n2)}).",
                    metric="chase win rate", value=round(100 * k1 / n1, 2), comparison_label="other teams", comparison_value=round(100 * k2 / n2, 2),
                    unit="% of chases won", sample=n1, sample_unit="chases", filters=filters, source_tool="innings_scan", source_steps=["S1", "S2"],
                    entities=[team], test=Test(name="two-proportion z-test", statistic=round(z, 3), p_value=p0))
        if k1 / n1 < k2 / n2 and p0 < ALPHA:
            f0 = HypothesisFinding(hypothesis_id="H0", statement=H["H0"].statement, verdict=Verdict.SUPPORTED, supporting=[e0],
                                   summary=f"Yes — {_pct(k1, n1)} of chases won against {_pct(k2, n2)} for other teams ({p_text(p0)}).")
        else:
            gap = "higher" if k1 / n1 >= k2 / n2 else "lower, but not significantly"
            f0 = HypothesisFinding(hypothesis_id="H0", statement=H["H0"].statement, verdict=Verdict.NOT_SUPPORTED, counter=[e0],
                                   summary=f"Not by the numbers — their chase win rate ({_pct(k1, n1)}) was {gap} than other teams' "
                                           f"({_pct(k2, n2)}, {p_text(p0)}). The factors below describe their failed chases, not an overall struggle.")
        findings.append(f0)
        premise_holds = f0.verdict == Verdict.SUPPORTED

        # H1-H6 -- phase and pressure measures (profiles from the Detective fact cache).
        profiles = out["S3"].data if "S3" in out else None
        metric_findings = []
        if profiles is None:
            findings += [_inconclusive(H[f"H{i}"], "Phase profiles unavailable (budget or tool failure).") for i in range(1, 7)]
        else:
            def chase_profile(r):
                return next((p for p in profiles.get(r["match_id"], []) if p.innings_number == 2), None)

            tests = []
            for i, (key, words, label, unit, get, worse) in enumerate(CHASE_METRICS, start=1):
                def values(rows, get=get):
                    return [v for r in rows if (p := chase_profile(r)) is not None and (v := get(p)) is not None]
                mv, ov = values(mine), values(others)
                mv_won, mv_lost = values([r for r in mine if won(r)]), values([r for r in mine if not won(r)])
                diff, p = permutation_mean_diff(mv, ov)
                wdiff, wp = permutation_mean_diff(mv_lost, mv_won) if len(mv_lost) >= MIN_GROUP and len(mv_won) >= MIN_GROUP else (None, None)
                tests.append((i, key, label, unit, worse, mv, ov, mv_won, mv_lost, diff, p, wdiff, wp))
            adjusted = holm([t[10] for t in tests])
            for (i, key, label, unit, worse, mv, ov, mv_won, mv_lost, diff, p, wdiff, wp), p_adj in zip(tests, adjusted):
                h = H[f"H{i}"]
                if len(mv) < MIN_CHASES:
                    findings.append(_inconclusive(h, f"Only {len(mv)} chases reached this point (minimum {MIN_CHASES})."))
                    continue
                sign = -1 if worse == "lower" else 1
                mean = lambda xs: sum(xs) / len(xs) if xs else None  # noqa: E731
                worse_than_league = sign * diff > 0 and p_adj < ALPHA
                separates = wdiff is not None and sign * wdiff > 0 and wp < ALPHA
                e_league = ev.add(
                    hypothesis_id=h.id, direction="supports" if worse_than_league else "contradicts",
                    statement=f"{label}: {team} {_f(mean(mv))} vs other teams {_f(mean(ov))} {unit} ({len(mv)} vs {len(ov)} chases).",
                    metric=label, value=round(mean(mv), 3), comparison_label="other teams' chases", comparison_value=round(mean(ov), 3),
                    unit=unit, sample=len(mv), sample_unit="chases", filters=filters, source_tool="phase_profiles", source_steps=["S2", "S3"],
                    entities=[team], test=Test(name="permutation test (difference in means)", statistic=round(diff, 3), p_value=p, adjusted_p_value=p_adj),
                )
                sup, con = ([e_league], []) if worse_than_league else ([], [e_league])
                if wdiff is not None:
                    e_split = ev.add(
                        hypothesis_id=h.id, direction="supports" if separates else "contradicts",
                        statement=f"{label} in {_poss(team)} lost chases {_f(mean(mv_lost))} vs won chases {_f(mean(mv_won))} {unit} "
                                  f"({len(mv_lost)} lost, {len(mv_won)} won).",
                        metric=label, value=round(mean(mv_lost), 3), comparison_label="their won chases", comparison_value=round(mean(mv_won), 3),
                        unit=unit, sample=len(mv_lost) + len(mv_won), sample_unit="chases", filters=filters, source_tool="phase_profiles",
                        source_steps=["S1", "S3"], entities=[team], test=Test(name="permutation test (difference in means)", statistic=round(wdiff, 3), p_value=wp),
                    )
                    (sup if separates else con).append(e_split)
                verdict = Verdict.SUPPORTED if (worse_than_league and separates) else Verdict.MIXED if (worse_than_league or separates) else Verdict.NOT_SUPPORTED
                summary = {
                    Verdict.SUPPORTED: f"Worse than other teams (adjusted {p_text(p_adj)}) and worse in the chases they lost than in those they won.",
                    Verdict.MIXED: ("Worse than other teams, but no different between their won and lost chases." if worse_than_league
                                    else "Worse in their lost chases than their won ones, but not worse than other teams overall."),
                    Verdict.NOT_SUPPORTED: f"No measurable disadvantage against other teams (adjusted {p_text(p_adj)}), and it doesn't separate their wins from losses.",
                }[verdict]
                interp = None
                if verdict == Verdict.SUPPORTED:
                    interp = f"{label} is a measurable weak point that coincided with their failed chases — an association, not proof of cause."
                elif verdict == Verdict.MIXED and separates:
                    interp = f"{label} tracks match outcomes (as it would for most teams) rather than marking out {team}."
                finding = HypothesisFinding(hypothesis_id=h.id, statement=h.statement, verdict=verdict, summary=summary,
                                            supporting=sup, counter=con, interpretation=interp)
                findings.append(finding)
                metric_findings.append((finding, label, mean(mv), mean(ov), mean(mv_lost) if mv_lost else None, mean(mv_won) if mv_won else None, unit))

            charts["research_chase_phase_rates"] = _phase_chart(
                "Run rate by phase in chases", "runs per over", team,
                {ph: [_rr(p.phases[ph]) for r in mine if won(r) and (p := chase_profile(r))] for ph in PHASE_LABEL},
                {ph: [_rr(p.phases[ph]) for r in mine if not won(r) and (p := chase_profile(r))] for ph in PHASE_LABEL},
                {ph: [_rr(p.phases[ph]) for r in others if (p := chase_profile(r))] for ph in PHASE_LABEL},
            )
            charts["research_chase_phase_wickets"] = _phase_chart(
                "Wickets lost by phase in chases", "wickets per innings", team,
                {ph: [float(p.phases[ph].wickets) for r in mine if won(r) and (p := chase_profile(r)) and p.phases[ph].legal_balls] for ph in PHASE_LABEL},
                {ph: [float(p.phases[ph].wickets) for r in mine if not won(r) and (p := chase_profile(r)) and p.phases[ph].legal_balls] for ph in PHASE_LABEL},
                {ph: [float(p.phases[ph].wickets) for r in others if (p := chase_profile(r)) and p.phases[ph].legal_balls] for ph in PHASE_LABEL},
            )

            # Player-level contribution in the team's chases (from partnership records).
            by_player: dict[str, dict] = defaultdict(lambda: {"name": "", "won": [], "lost": []})
            for r in mine:
                p = chase_profile(r)
                if p is None:
                    continue
                for pid, name, runs in p.batter_runs:
                    by_player[pid]["name"] = name
                    by_player[pid]["won" if won(r) else "lost"].append(runs)
            top = sorted(by_player.items(), key=lambda kv: -(sum(kv[1]["won"]) + sum(kv[1]["lost"])))[:4]
            for pid, d in top:
                w, lst = d["won"], d["lost"]
                examples.append(Example(
                    kind="player", player_id=pid, title=d["name"],
                    detail=f"{sum(w) + sum(lst)} runs in {len(w) + len(lst)} chases; {_f(sum(w) / len(w) if w else None, 1)} per innings in won chases, "
                           f"{_f(sum(lst) / len(lst) if lst else None, 1)} in lost chases.",
                ))

        # H7 -- collapses (Cricket Detective).
        if "S4" in out and "S5" in out:
            mine_keys = {(r["match_id"], 2) for r in mine}
            other_keys = {(r["match_id"], 2) for r in others}
            coll = {(m.match_id, m.innings_number) for m in out["S5"].data} | {(m.match_id, m.innings_number) for m in out["S4"].data}
            c1, c2 = len(mine_keys & coll), len(other_keys & coll)
            z7, p7 = two_proportion(c1, len(mine_keys), c2, len(other_keys))
            lost_keys = {(r["match_id"], 2) for r in mine if not won(r)}
            won_keys = mine_keys - lost_keys
            cl, cw = len(lost_keys & coll), len(won_keys & coll)
            more = c1 / len(mine_keys) > c2 / len(other_keys) and p7 < ALPHA
            e7 = ev.add(hypothesis_id="H7", direction="supports" if more else "contradicts",
                        statement=f"A collapse (4+ wickets for 25 or fewer runs) occurred in {c1} of {len(mine_keys)} {team} chases ({_pct(c1, len(mine_keys))}) "
                                  f"vs {_pct(c2, len(other_keys))} of other teams' chases.",
                        metric="share of chases with a collapse", value=round(100 * c1 / len(mine_keys), 2), comparison_label="other teams",
                        comparison_value=round(100 * c2 / len(other_keys), 2), unit="% of chases", sample=len(mine_keys), sample_unit="chases",
                        filters=filters, source_tool="detective_scan", source_steps=["S4", "S5"], entities=[team],
                        test=Test(name="two-proportion z-test", statistic=round(z7, 3), p_value=p7))
            e7b = ev.add(hypothesis_id="H7", direction="context",
                         statement=f"Collapses in {cl} of {len(lost_keys)} lost chases and {cw} of {len(won_keys)} won chases.",
                         metric="collapses by outcome", sample=len(mine_keys), sample_unit="chases", filters=filters,
                         source_tool="detective_scan", source_steps=["S4"], entities=[team])
            findings.append(HypothesisFinding(
                hypothesis_id="H7", statement=H["H7"].statement, verdict=Verdict.SUPPORTED if more else Verdict.NOT_SUPPORTED,
                summary=(f"Yes — {_pct(c1, len(mine_keys))} vs {_pct(c2, len(other_keys))} ({p_text(p7)})." if more
                         else f"No — {_pct(c1, len(mine_keys))} vs {_pct(c2, len(other_keys))} for other teams ({p_text(p7)})."),
                supporting=[e7] if more else [], counter=[e7b] if more else [e7, e7b],
            ))
            for m in sorted(out["S4"].data, key=lambda m: -m.strength)[:2]:
                examples.append(Example(kind="match", match_id=m.match_id, title=_match_title("Collapse", m.match_id, mine), detail=m.description))
        else:
            findings.append(_inconclusive(H["H7"], "Collapse scan unavailable (budget or tool failure)."))

        # H8 -- the alternative explanation: harder targets.
        tm = [float(r["target_runs"]) for r in mine if r["target_runs"]]
        to = [float(r["target_runs"]) for r in others if r["target_runs"]]
        d8, p8 = permutation_mean_diff(tm, to)
        harder = d8 > 0 and p8 < ALPHA
        e8 = ev.add(hypothesis_id="H8", direction="supports" if harder else "contradicts",
                    statement=f"Average target in {_poss(team)} chases {_f(sum(tm) / len(tm), 1)} vs {_f(sum(to) / len(to), 1)} for other teams.",
                    metric="target", value=round(sum(tm) / len(tm), 2), comparison_label="other teams", comparison_value=round(sum(to) / len(to), 2),
                    unit="runs", sample=len(tm), sample_unit="chases", filters=filters, source_tool="innings_scan", source_steps=["S1", "S2"],
                    entities=[team], test=Test(name="permutation test (difference in means)", statistic=round(d8, 3), p_value=p8))
        findings.append(HypothesisFinding(
            hypothesis_id="H8", statement=H["H8"].statement, verdict=Verdict.SUPPORTED if harder else Verdict.NOT_SUPPORTED,
            summary=(f"Yes — targets averaged {d8:.1f} runs more ({p_text(p8)}); part of any struggle may reflect the targets rather than the batting."
                     if harder else f"No — targets were not measurably bigger (difference {d8:+.1f} runs, {p_text(p8)})."),
            supporting=[e8] if harder else [], counter=[] if harder else [e8],
            interpretation="Bigger targets are an alternative explanation that competes with the batting measures above." if harder else None,
        ))

        charts["research_chase_win_rate_by_season"] = _season_rate_chart(team, mine, others)

        # Worked example (Phase 9 investigation of the heaviest failed chase).
        if "S6" in out:
            inv = out["S6"].data
            examples.insert(0, Example(kind="match", match_id=inv.match_id, title=_match_title("Heaviest failed chase", inv.match_id, mine), detail=inv.conclusion))

        # Synthesis.
        synthesis.append(Statement(kind="observed", text=findings[0].summary, evidence_ids=[e0]))
        strong = [(f, label, m, o, lo, w, unit) for f, label, m, o, lo, w, unit in metric_findings if f.verdict == Verdict.SUPPORTED]
        partial = [(f, label) for f, label, *_ in metric_findings if f.verdict == Verdict.MIXED]
        for f, label, m, o, lo, w, unit in strong:
            synthesis.append(Statement(kind="observed", text=f"{label}: {_f(m)} vs {_f(o)} {unit} for other teams; {_f(lo)} in their lost chases vs {_f(w)} in won ones.",
                                       evidence_ids=f.supporting))
        if strong:
            names = ", ".join(label.lower() for _, label, *_ in strong)
            synthesis.append(Statement(kind="interpretation", text=f"The clearest measurable weak points in {_poss(team)} chases were {names}: worse than other teams "
                                       f"and worse in the chases they lost. These coincided with the failures; the data doesn't show they caused them."))
        elif partial:
            synthesis.append(Statement(kind="interpretation", text="No single measure was both worse than other teams and different between their won and lost "
                                       f"chases; the evidence is mixed ({', '.join(label.lower() for _, label in partial)})."))
        else:
            synthesis.append(Statement(kind="interpretation", text=f"None of the measured phase factors marked {team} out from other teams in chases."))
        if harder:
            synthesis.append(Statement(kind="interpretation", text="Their targets were also bigger than other teams', which competes with any batting explanation.", evidence_ids=[e8]))

        limitations += [
            "Associations only: the data shows what coincided with won and lost chases, not what caused them.",
            "Rain-reduced chases and no-results are excluded; phase figures only count innings that reached that phase.",
            f"The {len(CHASE_METRICS)} phase/pressure comparisons with other teams are Holm-adjusted together.",
        ] + s.notes
        synthesis += [Statement(kind="limitation", text=t) for t in limitations[:2]]

        if strong:
            executive = (f"{'Yes' if premise_holds else 'Not overall'} — {team} {'won fewer chases than other teams' if premise_holds else 'did not win fewer chases than other teams'} "
                         f"({_pct(k1, n1)} vs {_pct(k2, n2)}). Measurable weak points: " + "; ".join(
                             f"{label.lower()} {_f(m)} vs {_f(o)}" for _, label, m, o, *_ in strong) + ".")
        else:
            executive = (f"{team} won {_pct(k1, n1)} of chases vs {_pct(k2, n2)} for other teams "
                         f"({'a significant gap' if premise_holds else 'no significant gap'}); no single measured phase factor was clearly responsible.")
        return StudyResult(executive=executive, findings=findings, evidence=ev.items, synthesis=synthesis, examples=examples,
                           charts=charts, limitations=limitations)


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 2) if xs else None


def _phase_chart(title, unit, team, won, lost, other) -> VisualizationSpec:
    cats = list(PHASE_LABEL.values())
    series = []
    for name, data in ((f"{team} — won chases", won), (f"{team} — lost chases", lost), ("Other teams' chases", other)):
        series.append(DataSeries(kind="bar", name=name, points=[
            SeriesPoint(x=PHASE_LABEL[ph], y=_mean(data[ph]), label=f"{name} — {PHASE_LABEL[ph]}: {_f(_mean(data[ph]))} {unit} ({len([v for v in data[ph] if v is not None])} innings)")
            for ph in PHASE_LABEL]))
    return VisualizationSpec(spec_type="research_phase_comparison", title=title, x_label="Phase", y_label=unit, series=series, category_labels=cats,
                             source={"team": team})


def _season_rate_chart(team, mine, others) -> VisualizationSpec:
    def by_year(rows):
        d = defaultdict(lambda: [0, 0])
        for r in rows:
            y = str(r["start_date"])[:4]
            d[y][1] += 1
            d[y][0] += r["result"] == "win"
        return d
    a, b = by_year(mine), by_year(others)
    years = sorted(a)
    series = [
        DataSeries(kind="line", name=f"{team}", points=[SeriesPoint(x=y, y=round(100 * a[y][0] / a[y][1], 1), label=f"{team} {y}: {a[y][0]} of {a[y][1]} chases won")
                                                        for y in years]),
        DataSeries(kind="line", name="Other teams", points=[SeriesPoint(x=y, y=round(100 * b[y][0] / b[y][1], 1), label=f"Other teams {y}: {b[y][0]} of {b[y][1]}")
                                                            for y in years if b[y][1]]),
    ]
    return VisualizationSpec(spec_type="research_trend", title="Chase win rate by season", x_label="Season", y_label="% of chases won",
                             series=series, category_labels=years)


# ---------------------------------------------------------------------------
# Study 2: which teams recovered most often after early wickets?
# ---------------------------------------------------------------------------


class RecoveryFrequency:
    key = "recovery_frequency"
    label = "Recovery after early wickets"

    def _desc(self, s: Scope) -> str:
        return f"{s.parameters.get('wickets', 3)}+ wickets inside the {PHASE_LABEL[s.parameters.get('phase', 'powerplay')].lower()}"

    def hypotheses(self, s: Scope) -> list[Hypothesis]:
        d = self._desc(s)
        return [
            Hypothesis(id="H1", statement=f"Some teams won after losing {d} more often than the league as a whole.", metric="win rate after the early wickets",
                       evidence_required=["per team: innings, wins, rate, confidence interval", "league rate"],
                       counter_checks=["team rates within chance of the league rate (binomial test, Holm-adjusted)"], tools=["innings_scan", "phase_profiles"]),
            Hypothesis(id="H2", statement=f"Recovering from {d} was more common batting first than chasing.", metric="win rate by innings",
                       evidence_required=["win rate batting first vs chasing"], counter_checks=["no difference"], tools=["innings_scan", "phase_profiles"]),
            Hypothesis(id="H3", statement="Recoveries more often contained a rescue partnership (Cricket Detective).", metric="share with a rescue partnership",
                       evidence_required=["rescue partnerships in won vs lost such innings"], counter_checks=["no difference"], tools=["detective_scan"]),
        ]

    def steps(self, s: Scope) -> list[PlanStep]:
        dates = {"date_from": s.date_from, "date_to": s.date_to}
        return [
            _step("S1", "innings_scan", dates, "every innings in the period", ["H1", "H2"]),
            _step("S2", "phase_profiles", {"match_ids": {"$match_ids": "S1"}}, "wickets lost in each phase", ["H1", "H2"], ["S1"], expensive=True),
            _step("S3", "detective_scan", {"pattern": "partnership_rescue", "match_ids": {"$match_ids": "S1"}}, "rescue partnerships", ["H3"], ["S1"], expensive=True),
        ]

    def stopping(self, s: Scope) -> list[str]:
        return [f"Teams with fewer than {MIN_TEAM_INNINGS} such innings are listed but not tested.", "Stop at the budget."]

    def followup(self, s, state):
        return []

    def evaluate(self, s: Scope, state: ExecutionState, hyps: list[Hypothesis]) -> StudyResult:
        ev = EvidenceLog()
        H = {h.id: h for h in hyps}
        out = state.outputs
        n_w, phase = s.parameters.get("wickets", 3), s.parameters.get("phase", "powerplay")
        d = self._desc(s)
        if "S1" not in out or "S2" not in out:
            return StudyResult(executive="The innings data couldn't be collected.", findings=[_inconclusive(h, "Data unavailable.") for h in hyps])
        prof = out["S2"].data
        rows = []
        for r in out["S1"].data:
            p = next((p for p in prof.get(r["match_id"], []) if p.innings_number == r["innings_number"]), None)
            if p is not None and p.phases[phase].wickets >= n_w:
                rows.append((r, p))
        filters = {"period": s.period_label, "condition": f"lost {d}", "recovered": "won the match"}
        if len(rows) < MIN_TEAM_INNINGS:
            return StudyResult(executive=f"Only {len(rows)} innings with {d} — too few to compare teams.",
                               findings=[_inconclusive(h, "Too few innings.") for h in hyps])
        k_all = sum(r["result"] == "win" for r, _ in rows)
        n_all = len(rows)
        league = k_all / n_all
        by_team = defaultdict(lambda: [0, 0, ""])
        for r, _ in rows:
            t = by_team[r["batting_team_id"]]
            t[0] += r["result"] == "win"
            t[1] += 1
            t[2] = r["batting_team"]
        tested = [(tid, k, n, name) for tid, (k, n, name) in by_team.items() if n >= MIN_TEAM_INNINGS]
        pvals = [binomial_two_sided(k, n, league) for _, k, n, _ in tested]
        adj = holm(pvals) if pvals else []
        sup, con = [], []
        ranked = sorted(zip(tested, pvals, adj), key=lambda t: -(t[0][1] / t[0][2]))
        for (tid, k, n, name), p, pa in ranked:
            lo, hi = wilson(k, n)
            above = k / n > league and pa < ALPHA
            eid = ev.add(hypothesis_id="H1", direction="supports" if above else "context",
                         statement=f"{name}: won {k} of {n} ({_pct(k, n)}, 95% interval {100 * lo:.0f}–{100 * hi:.0f}%) vs the league's {_pct(k_all, n_all)}.",
                         metric="win rate after early wickets", value=round(100 * k / n, 2), comparison_label="league", comparison_value=round(100 * league, 2),
                         unit="% won", sample=n, sample_unit="innings", filters=filters, source_tool="phase_profiles", source_steps=["S1", "S2"],
                         entities=[name], test=Test(name="exact binomial test vs league rate", p_value=p, adjusted_p_value=pa))
            (sup if above else con).append(eid)
        untested = [(name, k, n) for tid, (k, n, name) in by_team.items() if n < MIN_TEAM_INNINGS]
        v1 = Verdict.SUPPORTED if sup else Verdict.NOT_SUPPORTED
        best = ranked[0] if ranked else None
        findings = [HypothesisFinding(
            hypothesis_id="H1", statement=H["H1"].statement, verdict=v1, supporting=sup, counter=con,
            summary=(f"{len(sup)} team(s) recovered significantly more often than the league after correction." if sup else
                     f"Highest rate: {best[0][3]} ({_pct(best[0][1], best[0][2])} of {best[0][2]}), but no team differs from the league's "
                     f"{_pct(k_all, n_all)} once {len(tested)} teams are compared (Holm-adjusted)." if best else "No team had enough innings to test."),
            limitation=f"{len(untested)} team(s) had fewer than {MIN_TEAM_INNINGS} such innings and weren't tested." if untested else None,
        )]
        # H2: batting first vs chasing.
        first = [(r, p) for r, p in rows if r["innings_number"] == 1]
        chase = [(r, p) for r, p in rows if r["innings_number"] == 2]
        kf, nf = sum(r["result"] == "win" for r, _ in first), len(first)
        kc, nc = sum(r["result"] == "win" for r, _ in chase), len(chase)
        z2, p2 = two_proportion(kf, nf, kc, nc)
        e2 = ev.add(hypothesis_id="H2", direction="supports" if (nf and nc and kf / nf > kc / nc and p2 < ALPHA) else "contradicts",
                    statement=f"Batting first: won {kf} of {nf} ({_pct(kf, nf)}); chasing: won {kc} of {nc} ({_pct(kc, nc)}).",
                    metric="win rate by innings", sample=n_all, sample_unit="innings", filters=filters, source_tool="phase_profiles", source_steps=["S1", "S2"],
                    test=Test(name="two-proportion z-test", statistic=round(z2, 3), p_value=p2))
        h2 = bool(nf and nc and kf / nf > kc / nc and p2 < ALPHA)
        findings.append(HypothesisFinding(hypothesis_id="H2", statement=H["H2"].statement, verdict=Verdict.SUPPORTED if h2 else Verdict.NOT_SUPPORTED,
                                          summary=f"{_pct(kf, nf)} batting first vs {_pct(kc, nc)} chasing ({p_text(p2)}).",
                                          supporting=[e2] if h2 else [], counter=[] if h2 else [e2]))
        # H3: rescue partnerships.
        if "S3" in out:
            rescued = {(m.match_id, m.innings_number) for m in out["S3"].data}
            won_keys = [(r["match_id"], r["innings_number"]) for r, _ in rows if r["result"] == "win"]
            lost_keys = [(r["match_id"], r["innings_number"]) for r, _ in rows if r["result"] != "win"]
            a = sum(k in rescued for k in won_keys)
            b = sum(k in rescued for k in lost_keys)
            z3, p3 = two_proportion(a, len(won_keys), b, len(lost_keys))
            more = won_keys and lost_keys and a / len(won_keys) > b / len(lost_keys) and p3 < ALPHA
            e3 = ev.add(hypothesis_id="H3", direction="supports" if more else "contradicts",
                        statement=f"A rescue partnership in {a} of {len(won_keys)} recoveries ({_pct(a, len(won_keys))}) vs {b} of {len(lost_keys)} "
                                  f"innings that didn't recover ({_pct(b, len(lost_keys))}).",
                        metric="share with a rescue partnership", sample=n_all, sample_unit="innings", filters=filters, source_tool="detective_scan",
                        source_steps=["S3"], test=Test(name="two-proportion z-test", statistic=round(z3, 3), p_value=p3))
            findings.append(HypothesisFinding(hypothesis_id="H3", statement=H["H3"].statement, verdict=Verdict.SUPPORTED if more else Verdict.NOT_SUPPORTED,
                                              summary=f"{_pct(a, len(won_keys))} vs {_pct(b, len(lost_keys))} ({p_text(p3)}).",
                                              supporting=[e3] if more else [], counter=[] if more else [e3],
                                              interpretation="Recoveries are associated with a big partnership after the early wickets." if more else None))
        else:
            findings.append(_inconclusive(H["H3"], "Rescue-partnership scan unavailable."))

        chart = VisualizationSpec(
            spec_type="research_team_rates", title=f"Won after losing {d}", x_label="", y_label="% of such innings won",
            series=[DataSeries(kind="bar", name="Win rate", points=[
                SeriesPoint(x=name, y=round(100 * k / n, 1), label=f"{name}: {k} of {n}") for (tid, k, n, name), _, _ in ranked])],
            reference_lines=[ReferenceLine(value=round(100 * league, 1), label=f"League {100 * league:.1f}%")],
            category_labels=[name for (tid, k, n, name), _, _ in ranked],
        )
        synthesis = [
            Statement(kind="observed", text=f"{n_all} innings lost {d}; the batting side went on to win {k_all} ({_pct(k_all, n_all)}).", evidence_ids=[]),
            Statement(kind="observed", text=findings[0].summary, evidence_ids=sup or con[:3]),
            Statement(kind="interpretation", text=("Some teams' higher recovery rates are larger than chance would explain." if sup else
                                                   "Differences between teams' recovery rates are within what chance would produce at these sample sizes.")),
            Statement(kind="limitation", text="'Recovered' means the batting side won the match — which also depends on its bowling."),
        ]
        return StudyResult(
            executive=findings[0].summary, findings=findings, evidence=ev.items, synthesis=synthesis, charts={"research_team_rates": chart},
            examples=[Example(kind="team", title=name, detail=f"{k} of {n} ({_pct(k, n)})") for (tid, k, n, name), _, _ in ranked[:3]],
            limitations=["'Recovered' = won the match (batting and bowling both matter).", "Rain-reduced matches and no-results excluded.",
                         f"Teams are compared against the league rate with an exact binomial test, Holm-adjusted across {len(tested)} teams."] + s.notes,
        )


# ---------------------------------------------------------------------------
# Study 3: did a player's phase performance really change?
# ---------------------------------------------------------------------------


class PlayerPhaseChange:
    key = "player_phase_change"
    label = "Player change over time"

    def _phase_words(self, s):
        return f"{PHASE_LABEL[s.phase].lower()} " if s.phase else ""

    def hypotheses(self, s: Scope) -> list[Hypothesis]:
        pw = self._phase_words(s)
        who = s.player_label
        return [
            Hypothesis(id="H1", statement=f"{_poss(who)} {pw}strike rate changed between the earlier and later periods.", metric="strike rate",
                       evidence_required=["innings-level runs and balls in each period"], counter_checks=["difference within chance (permutation test)"],
                       tools=["player_phase_innings"]),
            Hypothesis(id="H2", statement=f"The change is larger than the league-wide change in {pw}strike rates over the same periods.", metric="league-adjusted strike rate",
                       evidence_required=["league strike rate in each period"], counter_checks=["league moved as much"], tools=["league_phase_rate"]),
            Hypothesis(id="H3", statement=f"{who} was dismissed less often per ball in the later period.", metric="balls per dismissal",
                       evidence_required=["dismissals and balls in each period"], counter_checks=["no difference"], tools=["player_phase_innings"]),
            Hypothesis(id="H4", statement="The change held in most of the later seasons, not just one.", metric="seasons above the earlier level",
                       evidence_required=["season-by-season strike rate"], counter_checks=["only one or two seasons drive the change"], tools=["player_season_trend"]),
        ]

    def steps(self, s: Scope) -> list[PlanStep]:
        return [_step("S1", "player_season_trend", {"player_id": s.player_id, "phase": s.phase}, "season-by-season record", ["H4"])]

    def stopping(self, s: Scope) -> list[str]:
        return ["If no split year is given, the later period is the player's last three seasons with data.",
                "Inconclusive when either period has fewer than 60 balls."]

    def followup(self, s: Scope, state: ExecutionState) -> list[PlanStep]:
        if "S2" in state.outputs or "S1" not in state.outputs:
            return []
        split = s.parameters.get("split_date")
        if not split:
            # "compared with his earlier seasons": the later period is the last three
            # seasons with data, split on the calendar year the first of them was played.
            by = state.outputs["S1"].data
            seasons = [season for season, st in by.items() if st.balls_faced]
            if len(seasons) < 4:
                return []
            s.parameters["later_seasons"] = seasons[-3:]
            year = int(seasons[-3][:4])
            split = s.parameters["split_date"] = f"{year}-01-01"
            s.parameters["split_date_end"] = f"{year - 1}-12-31"
        day_before = s.parameters["split_date_end"]
        return [
            _step("S2", "player_phase_innings", {"player_id": s.player_id, "phase": s.phase, "date_to": day_before}, "earlier innings", ["H1", "H3"]),
            _step("S3", "player_phase_innings", {"player_id": s.player_id, "phase": s.phase, "date_from": split}, "later innings", ["H1", "H3"]),
            _step("S4", "league_phase_rate", {"phase": s.phase, "date_to": day_before}, "league, earlier period", ["H2"]),
            _step("S5", "league_phase_rate", {"phase": s.phase, "date_from": split}, "league, later period", ["H2"]),
        ]

    def evaluate(self, s: Scope, state: ExecutionState, hyps: list[Hypothesis]) -> StudyResult:
        ev = EvidenceLog()
        H = {h.id: h for h in hyps}
        out = state.outputs
        who, pw = s.player_label, self._phase_words(s)
        if "S2" not in out:
            return StudyResult(executive=f"Not enough seasons of {_poss(who)} data to split into earlier and later periods.",
                               findings=[_inconclusive(h, "Fewer than 4 seasons with data, or the data couldn't be collected.") for h in hyps])
        if "S3" not in out:
            return StudyResult(executive=f"{_poss(who)} later-period innings couldn't be collected.", findings=[_inconclusive(h, "Data unavailable.") for h in hyps])
        early, late = out["S2"].data, out["S3"].data
        year = s.parameters["split_date"][:4]
        period = (f"before {year}", f"from {year}" + (f" (last three seasons: {', '.join(s.parameters['later_seasons'])})" if s.parameters.get("later_seasons") else ""))
        league = (out["S4"].data if "S4" in out else None, out["S5"].data if "S5" in out else None)
        filters = {"player": who, "phase": s.phase or "all", "earlier": period[0], "later": period[1]}
        eb, lb = sum(i.balls_faced for i in early), sum(i.balls_faced for i in late)
        if eb < 60 or lb < 60:
            return StudyResult(executive=f"Too few balls ({eb} earlier, {lb} later) to test a change.",
                               findings=[_inconclusive(h, "Below 60 balls in a period.") for h in hyps])
        ra, rb, diff, p = permutation_ratio_diff([i.runs for i in late], [i.balls_faced for i in late], [i.runs for i in early], [i.balls_faced for i in early])
        sig = p < ALPHA
        e1 = ev.add(hypothesis_id="H1", direction="supports" if sig else "contradicts",
                    statement=f"{pw.capitalize()}strike rate {_f(rb)} {period[0]} ({eb} balls, {len(early)} innings) vs {_f(ra)} {period[1]} ({lb} balls, {len(late)} innings).",
                    metric="strike rate", value=round(ra, 2), comparison_label=period[0], comparison_value=round(rb, 2), unit="runs per 100 balls",
                    sample=eb + lb, sample_unit="balls", filters=filters, source_tool="player_phase_innings", source_steps=["S2"] + (["S3"] if "S3" in out else []),
                    entities=[who], test=Test(name="permutation test (innings resampled)", statistic=round(diff, 3), p_value=p))
        findings = [HypothesisFinding(hypothesis_id="H1", statement=H["H1"].statement, verdict=Verdict.SUPPORTED if sig else Verdict.NOT_SUPPORTED,
                                      supporting=[e1] if sig else [], counter=[] if sig else [e1],
                                      summary=(f"Yes — {diff:+.2f} runs per 100 balls ({p_text(p)})." if sig else
                                               f"Not significant — {diff:+.2f} runs per 100 balls could be chance ({p_text(p)})."))]
        # H2: league adjustment.
        if league[0] and league[1] and league[0]["balls"] and league[1]["balls"]:
            l_e = 100 * league[0]["runs"] / league[0]["balls"]
            l_l = 100 * league[1]["runs"] / league[1]["balls"]
            factor = l_l / l_e
            _, _, adj_diff, p2 = permutation_ratio_diff([i.runs for i in late], [i.balls_faced for i in late],
                                                        [i.runs * factor for i in early], [i.balls_faced for i in early])
            beyond = adj_diff > 0 and p2 < ALPHA if diff > 0 else adj_diff < 0 and p2 < ALPHA
            e2 = ev.add(hypothesis_id="H2", direction="supports" if beyond else "contradicts",
                        statement=f"League {pw}strike rate moved from {_f(l_e)} to {_f(l_l)} over the same periods (×{factor:.3f}); "
                                  f"scaled for that, {_poss(who)} change is {adj_diff:+.2f}.",
                        metric="league-adjusted strike rate change", value=round(adj_diff, 2), unit="runs per 100 balls", sample=league[1]["balls"] + league[0]["balls"],
                        sample_unit="league balls", filters=filters, source_tool="league_phase_rate", source_steps=["S4", "S5"], entities=[who],
                        test=Test(name="permutation test on league-scaled innings", statistic=round(adj_diff, 3), p_value=p2))
            findings.append(HypothesisFinding(hypothesis_id="H2", statement=H["H2"].statement, verdict=Verdict.SUPPORTED if beyond else Verdict.NOT_SUPPORTED,
                                              supporting=[e2] if beyond else [], counter=[] if beyond else [e2],
                                              summary=(f"Yes — still {adj_diff:+.2f} after scaling for the league-wide change ({p_text(p2)})." if beyond else
                                                       f"No — after scaling for the league-wide change the difference is {adj_diff:+.2f} ({p_text(p2)})."),
                                              interpretation=None if beyond else "Part or all of the change matches how scoring moved across the league."))
        else:
            findings.append(_inconclusive(H["H2"], "League data unavailable."))
        # H3: dismissal rate.
        ed, ld = sum(i.is_out for i in early), sum(i.is_out for i in late)
        z3, p3 = two_proportion(ld, lb, ed, eb)
        better = (ld / lb < ed / eb) and p3 < ALPHA
        e3 = ev.add(hypothesis_id="H3", direction="supports" if better else "contradicts",
                    statement=f"Dismissed every {eb / ed:.1f} balls earlier vs every {lb / ld:.1f} balls later." if ed and ld else f"{ed} dismissals earlier, {ld} later.",
                    metric="balls per dismissal", sample=eb + lb, sample_unit="balls", filters=filters, source_tool="player_phase_innings",
                    source_steps=["S2"], entities=[who], test=Test(name="two-proportion z-test (dismissals per ball)", statistic=round(z3, 3), p_value=p3))
        findings.append(HypothesisFinding(hypothesis_id="H3", statement=H["H3"].statement, verdict=Verdict.SUPPORTED if better else Verdict.NOT_SUPPORTED,
                                          supporting=[e3] if better else [], counter=[] if better else [e3],
                                          summary=(f"Yes — once every {lb / ld:.1f} balls later vs every {eb / ed:.1f} earlier ({p_text(p3)})." if better and ed and ld else
                                                   f"No clear change — once every {eb / ed:.1f} balls earlier, every {lb / ld:.1f} later ({p_text(p3)})." if ed and ld else
                                                   f"{ed} dismissals earlier, {ld} later ({p_text(p3)}).")))
        # H4: consistency across later seasons.
        chart = None
        if "S1" in out:
            by = out["S1"].data
            later_seasons = [x for x in by if by[x].balls_faced and _season_after(x, s)]
            above = [x for x in later_seasons if by[x].balls_faced >= 30 and by[x].strike_rate and by[x].strike_rate > rb]
            counted = [x for x in later_seasons if by[x].balls_faced >= 30]
            held = bool(counted) and len(above) > len(counted) / 2
            e4 = ev.add(hypothesis_id="H4", direction="supports" if held else "contradicts",
                        statement=f"{len(above)} of {len(counted)} later seasons (30+ balls) had a {pw}strike rate above the earlier period's {_f(rb)}.",
                        metric="seasons above the earlier level", sample=len(counted), sample_unit="seasons", filters=filters,
                        source_tool="player_season_trend", source_steps=["S1"], entities=[who])
            findings.append(HypothesisFinding(hypothesis_id="H4", statement=H["H4"].statement, verdict=Verdict.SUPPORTED if held else Verdict.NOT_SUPPORTED,
                                              supporting=[e4] if held else [], counter=[] if held else [e4], summary=f"{len(above)} of {len(counted)} later season{'s' if len(counted) != 1 else ''} with 30+ balls {'was' if len(above) == 1 else 'were'} above the earlier level ({_f(rb)})."))
            seasons = [x for x in by if by[x].balls_faced]
            chart = VisualizationSpec(
                spec_type="research_trend", title=f"{who} — {pw}strike rate by season", x_label="Season", y_label="Strike rate",
                series=[DataSeries(kind="line", name=who, points=[SeriesPoint(x=x, y=round(by[x].strike_rate, 2), label=f"{x}: {_f(by[x].strike_rate)} ({by[x].balls_faced} balls)")
                                                                  for x in seasons if by[x].strike_rate is not None])],
                reference_lines=[ReferenceLine(value=round(rb, 2), label=f"Earlier period {_f(rb)}"), ReferenceLine(value=round(ra, 2), label=f"Later period {_f(ra)}")],
                category_labels=seasons,
            )
        v = findings[0].verdict
        executive = (f"{'Yes' if v == Verdict.SUPPORTED else 'Not clearly'} — {_poss(who)} {pw}strike rate went from {_f(rb)} to {_f(ra)} ({diff:+.2f}, {p_text(p)})."
                     + (" " + findings[1].summary if len(findings) > 1 and findings[1].verdict != Verdict.INCONCLUSIVE else ""))
        synthesis = [Statement(kind="observed", text=e.statement, evidence_ids=[e.id]) for e in ev.items]
        synthesis.append(Statement(kind="interpretation", text=(
            "The change is larger than chance and holds up against the league-wide shift." if all(f.verdict == Verdict.SUPPORTED for f in findings[:2])
            else "The raw change alone doesn't establish a real improvement: see which checks it failed above.")))
        synthesis.append(Statement(kind="limitation", text="Innings are resampled as units; role, batting position and opposition changes between periods aren't controlled."))
        return StudyResult(executive=executive, findings=findings, evidence=ev.items, synthesis=synthesis,
                           charts={"research_player_trend": chart} if chart else {},
                           limitations=["Role, batting position and opposition changes between periods aren't controlled.",
                                        "A significant change is a measured difference, not a cause."] + s.notes)


def _season_after(season_raw: str, s: Scope) -> bool:
    year = int(season_raw[:4])
    return year >= int(s.parameters["split_date"][:4]) if s.parameters.get("split_date") else False


# ---------------------------------------------------------------------------
# Study 4: teams that looked on course in chases but collapsed late
# ---------------------------------------------------------------------------

ON_TRACK_MAX_RRR = 10.0
ON_TRACK_MAX_WICKETS = 4


class LateCollapse:
    key = "late_collapse"
    label = "Late collapses in chases"

    def hypotheses(self, s: Scope) -> list[Hypothesis]:
        return [
            Hypothesis(id="H1", statement="Some teams collapsed late in on-course chases more often than the league.", metric="late-collapse rate",
                       evidence_required=["per team: on-course chases, late collapses", "league rate"],
                       counter_checks=["rates within chance of the league (exact binomial, Holm-adjusted)"], tools=["innings_scan", "phase_profiles", "detective_scan"]),
            Hypothesis(id="H2", statement="On-course chases that had a late collapse were lost more often than those that didn't.", metric="loss rate with vs without a late collapse",
                       evidence_required=["loss rate in on-course chases with and without a late collapse"], counter_checks=["no difference"],
                       tools=["detective_scan"]),
        ]

    def steps(self, s: Scope) -> list[PlanStep]:
        dates = {"date_from": s.date_from, "date_to": s.date_to}
        return [
            _step("S1", "innings_scan", {"chases_only": True, **dates}, "every chase", ["H1", "H2"]),
            _step("S2", "phase_profiles", {"match_ids": {"$match_ids": "S1"}}, "state after 15 overs", ["H1"], ["S1"], expensive=True),
            _step("S3", "detective_scan", {"pattern": "late_collapse", "match_ids": {"$match_ids": "S1"}}, "late collapses (Detective)", ["H1", "H2"], ["S1"], expensive=True),
        ]

    def stopping(self, s):
        return [f"Teams with fewer than {MIN_TEAM_INNINGS} on-course chases aren't tested.", "Stop at the budget."]

    def followup(self, s, state):
        return []

    def evaluate(self, s: Scope, state: ExecutionState, hyps: list[Hypothesis]) -> StudyResult:
        ev = EvidenceLog()
        H = {h.id: h for h in hyps}
        out = state.outputs
        if not all(k in out for k in ("S1", "S2", "S3")):
            return StudyResult(executive="The chase data couldn't be collected.", findings=[_inconclusive(h, "Data unavailable.") for h in hyps])
        late = {(m.match_id, m.innings_number) for m in out["S3"].data}
        on_track = []
        for r in out["S1"].data:
            p = next((p for p in out["S2"].data.get(r["match_id"], []) if p.innings_number == 2), None)
            if p is None or p.required_rate_after_middle is None:
                continue
            wk = p.phases["powerplay"].wickets + p.phases["middle"].wickets
            if p.required_rate_after_middle <= ON_TRACK_MAX_RRR and wk <= ON_TRACK_MAX_WICKETS:
                on_track.append((r, (r["match_id"], 2) in late))
        filters = {"period": s.period_label, "on course": f"after 15 overs: required rate <= {ON_TRACK_MAX_RRR:.0f}, {ON_TRACK_MAX_WICKETS} or fewer wickets down",
                   "late collapse": "Detective collapse starting in the death overs"}
        n_all = len(on_track)
        k_all = sum(c for _, c in on_track)
        if n_all < MIN_TEAM_INNINGS or k_all == 0:
            return StudyResult(executive=f"{n_all} on-course chases, {k_all} late collapses — too few to compare teams.",
                               findings=[_inconclusive(h, "Too few cases.") for h in hyps])
        league = k_all / n_all
        by = defaultdict(lambda: [0, 0, ""])
        for r, c in on_track:
            t = by[r["batting_team_id"]]
            t[0] += c
            t[1] += 1
            t[2] = r["batting_team"]
        tested = [(tid, k, n, name) for tid, (k, n, name) in by.items() if n >= MIN_TEAM_INNINGS]
        pv = [binomial_two_sided(k, n, league) for _, k, n, _ in tested]
        adj = holm(pv) if pv else []
        ranked = sorted(zip(tested, pv, adj), key=lambda t: -(t[0][1] / t[0][2]))
        sup, con = [], []
        for (tid, k, n, name), p, pa in ranked:
            higher = k / n > league and pa < ALPHA
            eid = ev.add(hypothesis_id="H1", direction="supports" if higher else "context",
                         statement=f"{name}: late collapse in {k} of {n} on-course chases ({_pct(k, n)}) vs league {_pct(k_all, n_all)}.",
                         metric="late-collapse rate", value=round(100 * k / n, 2), comparison_label="league", comparison_value=round(100 * league, 2),
                         unit="% of on-course chases", sample=n, sample_unit="chases", filters=filters, source_tool="detective_scan", source_steps=["S1", "S2", "S3"],
                         entities=[name], test=Test(name="exact binomial test vs league rate", p_value=p, adjusted_p_value=pa))
            (sup if higher else con).append(eid)
        top = ranked[0] if ranked else None
        findings = [HypothesisFinding(
            hypothesis_id="H1", statement=H["H1"].statement, verdict=Verdict.SUPPORTED if sup else Verdict.NOT_SUPPORTED, supporting=sup, counter=con[:5],
            summary=(f"{len(sup)} team(s) collapsed late significantly more often than the league." if sup else
                     f"Highest: {top[0][3]} ({_pct(top[0][1], top[0][2])} of {top[0][2]}), but no team stands out from the league's {_pct(k_all, n_all)} "
                     f"after comparing {len(tested)} teams." if top else "No team had enough on-course chases."),
        )]
        with_c = [r for r, c in on_track if c]
        without = [r for r, c in on_track if not c]
        lw = sum(r["result"] != "win" for r in with_c)
        lo = sum(r["result"] != "win" for r in without)
        z, p = two_proportion(lw, len(with_c), lo, len(without))
        e2 = ev.add(hypothesis_id="H2", direction="supports" if (lw / len(with_c) > lo / max(1, len(without)) and p < ALPHA) else "contradicts",
                    statement=f"On-course chases with a late collapse were lost {lw} of {len(with_c)} times ({_pct(lw, len(with_c))}); without one, {lo} of {len(without)} ({_pct(lo, len(without))}).",
                    metric="loss rate", sample=n_all, sample_unit="chases", filters=filters, source_tool="detective_scan", source_steps=["S3"],
                    test=Test(name="two-proportion z-test", statistic=round(z, 3), p_value=p))
        h2 = bool(p < ALPHA and lw / len(with_c) > lo / max(1, len(without)))
        findings.append(HypothesisFinding(hypothesis_id="H2", statement=H["H2"].statement, verdict=Verdict.SUPPORTED if h2 else Verdict.NOT_SUPPORTED,
                                          summary=f"{_pct(lw, len(with_c))} lost with a late collapse vs {_pct(lo, len(without))} without ({p_text(p)}).",
                                          supporting=[e2] if h2 else [], counter=[] if h2 else [e2]))
        chart = VisualizationSpec(
            spec_type="research_team_rates", title="Late collapses in on-course chases", x_label="", y_label="% of on-course chases",
            series=[DataSeries(kind="bar", name="Late-collapse rate", points=[SeriesPoint(x=name, y=round(100 * k / n, 1), label=f"{name}: {k} of {n}")
                                                                           for (tid, k, n, name), _, _ in ranked])],
            reference_lines=[ReferenceLine(value=round(100 * league, 1), label=f"League {100 * league:.1f}%")],
            category_labels=[name for (tid, k, n, name), _, _ in ranked],
        )
        examples = [Example(kind="match", match_id=m.match_id, title=_match_title("Late collapse", m.match_id, out["S1"].data), detail=m.description)
                    for m in sorted(out["S3"].data, key=lambda m: -m.strength)
                    if any((m.match_id, 2) == (r["match_id"], 2) for r in with_c)][:3]
        synthesis = [
            Statement(kind="observed", text=f"{n_all} chases were on course after 15 overs; {k_all} of them ({_pct(k_all, n_all)}) then had a late collapse."),
            Statement(kind="observed", text=findings[0].summary, evidence_ids=sup or con[:3]),
            Statement(kind="observed", text=next(e.statement for e in ev.items if e.id == e2), evidence_ids=[e2]),
            Statement(kind="interpretation", text=("A late collapse is strongly associated with losing an on-course chase." if findings[1].verdict == Verdict.SUPPORTED
                                                   else "Late collapses weren't clearly associated with losing on-course chases.")),
            Statement(kind="limitation", text="'On course' is a fixed, stated rule; a different threshold would change which chases count."),
        ]
        return StudyResult(executive=findings[0].summary, findings=findings, evidence=ev.items, synthesis=synthesis, examples=examples,
                           charts={"research_team_rates": chart},
                           limitations=[f"'On course' = after 15 overs, required rate at most {ON_TRACK_MAX_RRR:.0f} with {ON_TRACK_MAX_WICKETS} or fewer wickets down.",
                                        "Late collapse = a Detective collapse (4+ wickets for 25 or fewer runs) starting in the death overs."] + s.notes)


# ---------------------------------------------------------------------------
# Study 5: which players are measurably stronger where a team is weak?
# ---------------------------------------------------------------------------


class WeaknessCandidates:
    key = "weakness_candidates"
    label = "Players for a team's weak phase"

    def hypotheses(self, s: Scope) -> list[Hypothesis]:
        ph = PHASE_LABEL[s.phase].lower()
        return [
            Hypothesis(id="H1", statement=f"{_poss(s.team_label)} {ph} batting was weaker than other teams' ({s.period_label}).", metric=f"{ph} run rate",
                       evidence_required=[f"{ph} run rate per innings vs other teams", f"{ph} wickets per innings"], counter_checks=["no worse than other teams"],
                       tools=["innings_scan", "phase_profiles"]),
            Hypothesis(id="H2", statement=f"Players with a Player DNA similar to {_poss(s.team_label)} main {ph} batters were measurably stronger in the {ph}.",
                       metric=f"{ph} strike rate", evidence_required=["the team's main batters in that phase", "similar-but-stronger players (Phase 16)"],
                       counter_checks=["no similar player is clearly stronger"], tools=["team_phase_batters", "similar_stronger"]),
        ]

    def steps(self, s: Scope) -> list[PlanStep]:
        dates = {"date_from": s.date_from, "date_to": s.date_to}
        return [
            _step("S1", "innings_scan", dates, "every innings (baseline)", ["H1"]),
            _step("S2", "phase_profiles", {"match_ids": {"$match_ids": "S1"}}, f"{PHASE_LABEL[s.phase].lower()} scoring per innings", ["H1"], ["S1"], expensive=True),
            _step("S3", "team_phase_batters", {"team_ids": s.team_ids, "phase": s.phase, **dates}, f"{_poss(s.team_label)} {PHASE_LABEL[s.phase].lower()} batters", ["H2"]),
        ]

    def stopping(self, s):
        return ["At most two of the team's batters are used as reference profiles.", "Stop at the budget."]

    def followup(self, s: Scope, state: ExecutionState) -> list[PlanStep]:
        if "S3" not in state.outputs or any(k.startswith("S4") for k in state.outputs):
            return []
        batters = [r for r in state.outputs["S3"].data if r.balls_faced >= 60][:2]
        s.parameters["reference_batters"] = [(r.player_id, r.display_name, r.balls_faced) for r in batters]
        return [_step(f"S4{chr(97 + i)}", "similar_stronger", {"player_id": r.player_id, "role": "batting", "dimension": f"{s.phase}_strike_rate"},
                      f"similar to {r.display_name} but stronger in the {PHASE_LABEL[s.phase].lower()}", ["H2"], ["S3"]) for i, r in enumerate(batters)]

    def evaluate(self, s: Scope, state: ExecutionState, hyps: list[Hypothesis]) -> StudyResult:
        ev = EvidenceLog()
        H = {h.id: h for h in hyps}
        out = state.outputs
        ph = s.phase
        label = PHASE_LABEL[ph]
        findings, examples, charts = [], [], {}
        filters = {"team": s.team_label, "period": s.period_label, "phase": label}
        if "S1" in out and "S2" in out:
            def vals(rows):
                return [v for r in rows if (p := next((p for p in out["S2"].data.get(r["match_id"], []) if p.innings_number == r["innings_number"]), None))
                        and (v := _rr(p.phases[ph])) is not None]
            mine = [r for r in out["S1"].data if r["batting_team_id"] in s.team_ids]
            others = [r for r in out["S1"].data if r["batting_team_id"] not in s.team_ids]
            mv, ov = vals(mine), vals(others)
            d, p = permutation_mean_diff(mv, ov)
            weaker = d < 0 and p < ALPHA
            e1 = ev.add(hypothesis_id="H1", direction="supports" if weaker else "contradicts",
                        statement=f"{label} run rate: {s.team_label} {_f(_mean(mv))} vs other teams {_f(_mean(ov))} runs per over ({len(mv)} vs {len(ov)} innings).",
                        metric=f"{label} run rate", value=_mean(mv), comparison_label="other teams", comparison_value=_mean(ov), unit="runs per over",
                        sample=len(mv), sample_unit="innings", filters=filters, source_tool="phase_profiles", source_steps=["S1", "S2"], entities=[s.team_label],
                        test=Test(name="permutation test (difference in means)", statistic=round(d, 3), p_value=p))
            def by_phase(rows):
                return {phx: [_rr(p.phases[phx]) for r in rows if (p := next((p for p in out["S2"].data.get(r["match_id"], []) if p.innings_number == r["innings_number"]), None))]
                        for phx in PHASE_LABEL}
            mp, op = by_phase(mine), by_phase(others)
            charts["research_team_phase_rates"] = VisualizationSpec(
                spec_type="research_phase_comparison", title=f"{s.team_label} batting run rate by phase", x_label="Phase", y_label="runs per over",
                series=[DataSeries(kind="bar", name=name, points=[SeriesPoint(x=PHASE_LABEL[phx], y=_mean(d[phx]), label=f"{name} — {PHASE_LABEL[phx]}: {_f(_mean(d[phx]))}")
                                                                   for phx in PHASE_LABEL]) for name, d in ((s.team_label, mp), ("Other teams", op))],
                category_labels=list(PHASE_LABEL.values()),
            )
            findings.append(HypothesisFinding(hypothesis_id="H1", statement=H["H1"].statement, verdict=Verdict.SUPPORTED if weaker else Verdict.NOT_SUPPORTED,
                                              supporting=[e1] if weaker else [], counter=[] if weaker else [e1],
                                              summary=(f"Yes — {d:+.2f} runs per over against other teams ({p_text(p)})." if weaker else
                                                       f"Not by the numbers — difference {d:+.2f} runs per over ({p_text(p)}): the premise of a weakness isn't supported.")))
        else:
            findings.append(_inconclusive(H["H1"], "Phase data unavailable."))
        refs = s.parameters.get("reference_batters", [])
        cand_ids, sup = {}, []
        own = {r.player_id for r in out["S3"].data} if "S3" in out else set()
        for i, (pid, name, balls) in enumerate(refs):
            step = f"S4{chr(97 + i)}"
            if step not in out:
                continue
            search = out[step].data
            for c in search.candidates:
                if c.player_id in own or c.player_id in cand_ids:
                    continue
                cand_ids[c.player_id] = c
                sup.append(ev.add(hypothesis_id="H2", direction="supports",
                                  statement=f"{c.display_name}: similar to {name} (similarity {c.similarity:.2f}); {label.lower()} strike rate {_f(c.value)} vs {_poss(name)} {_f(search.subject_value)}.",
                                  metric=f"{label} strike rate", value=round(c.value, 2), comparison_label=name, comparison_value=round(search.subject_value, 2),
                                  unit="runs per 100 balls", filters=filters, source_tool="similar_stronger", source_steps=[step], entities=[c.display_name, name]))
                examples.append(Example(kind="player", player_id=c.player_id, title=c.display_name, detail=c.explanation))
        none_found = []
        if refs and not sup:
            searched = [f"S4{chr(97 + i)}" for i in range(len(refs)) if f"S4{chr(97 + i)}" in out]
            if searched:
                none_found.append(ev.add(hypothesis_id="H2", direction="contradicts",
                                         statement=f"No qualified player outside the squad was both similar to {', '.join(r[1] for r in refs)} and stronger in the {label.lower()}.",
                                         metric=f"{label} strike rate", filters=filters, source_tool="similar_stronger", source_steps=searched,
                                         entities=[r[1] for r in refs]))
        findings.append(HypothesisFinding(
            hypothesis_id="H2", statement=H["H2"].statement,
            verdict=Verdict.SUPPORTED if sup else (Verdict.NOT_SUPPORTED if none_found else Verdict.INCONCLUSIVE),
            supporting=sup, counter=none_found,
            summary=(f"{len(sup)} player(s) outside the squad have a similar profile with a stronger {label.lower()} record." if sup else
                     "No similar player was clearly stronger." if refs else f"No {s.team_label} batter had 60+ {label.lower()} balls in the period to compare with."),
            limitation="Whether a player would have performed the same way in this team can't be established from the data.",
        ))
        v1 = findings[0].verdict
        executive = (f"{findings[0].summary} " + (f"Candidates with similar profiles and stronger {label.lower()} numbers: "
                                                  + ", ".join(c.display_name for c in list(cand_ids.values())[:5]) + "." if cand_ids else findings[-1].summary))
        synthesis = [Statement(kind="observed", text=e.statement, evidence_ids=[e.id]) for e in ev.items[:5]]
        synthesis.append(Statement(kind="interpretation", text=("These players' measured profiles match what the team lacked in this phase" if cand_ids and v1 == Verdict.SUPPORTED
                                                                else "Treat these as profile matches, not a fix: the weakness itself " + ("is supported." if v1 == Verdict.SUPPORTED else "isn't clearly supported."))))
        synthesis.append(Statement(kind="limitation", text="No data can show a player 'would have solved' a weakness — that is a counterfactual; availability, role and cost aren't in the dataset."))
        return StudyResult(executive=executive.strip(), findings=findings, evidence=ev.items, synthesis=synthesis, examples=examples, charts=charts,
                           limitations=["Counterfactual ('would have solved') claims can't be established from the data.",
                                        "Player availability, auction status and roles aren't in the dataset."] + s.notes)


STUDIES = {cls.key: cls() for cls in (ChaseDiagnosis, RecoveryFrequency, PlayerPhaseChange, LateCollapse, WeaknessCandidates)}
