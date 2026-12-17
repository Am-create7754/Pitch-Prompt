"""Cricket Detective (brief section 11-14) -- named, deterministic match-pattern
detectors built ENTIRELY on Phase 8's already-computed `MatchIntelligence` evidence
(`collapses`, `swings`, `partnerships`, `chase_pressure`, match metadata). No cricket
event detection is reimplemented here (CLAUDE.md rule 14) -- every detector below is a
predicate/scorer over data `match_intelligence.match` already produced and already
tested.

Every threshold lives in ONE place, `PatternThresholds` -- explicit, documented
(docs/ANALYTICS_SPEC.md "Phase 13: Cricket Detective patterns"), validated, and
overridable per query (`CricketQuery.pattern_thresholds`). Nothing is hidden in a
prompt or decided by an AI.

Each `PatternMatch` explains itself: `why_matched` states the rule with the actual
measured numbers, `timeline` gives the score states that prove it (e.g. 120/2 -> 137/6
-> 181/7), and `result` gives the batting side's outcome. `strength` is a documented,
pattern-specific ranking value -- never a "probability" (CLAUDE.md rule 17).

Performance (docs/DECISIONS.md "Phase 13: batched Detective scan"): scans go through
`get_match_facts`, which reconstructs uncached matches with
`build_match_intelligence_batch` (a fixed number of queries per batch), runs ALL
detectors once per match, and caches the small per-match results keyed by the
database file's identity -- the dataset is read-only for a process's lifetime, so a
cached fact can never go stale without the file itself changing.
"""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass, field
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field

from ipl_intelligence.analytics.phases import PHASE_OVER_RANGES
from ipl_intelligence.match_intelligence.models import CollapseCriteria, MatchIntelligence, Partnership
from ipl_intelligence.match_intelligence.swings import SwingCriteria


class PatternType(str, Enum):
    COLLAPSE = "collapse"
    RECOVERY = "recovery"
    COLLAPSE_AND_RECOVERY = "collapse_and_recovery"
    LATE_COLLAPSE = "late_collapse"
    SLOW_START_ACCELERATION = "slow_start_acceleration"
    PARTNERSHIP_RESCUE = "partnership_rescue"
    SUCCESSFUL_COMEBACK = "successful_comeback"
    CHASE_PRESSURE_SPIKE = "chase_pressure_spike"
    CLOSE_FINISH = "close_finish"
    LOW_SCORING_WIN = "low_scoring_win"


_DEATH_START = PHASE_OVER_RANGES["death"][0]
_FULL_INNINGS_BALLS = 120


class PatternThresholds(BaseModel):
    """Every Detective threshold, with its default. Bounds reject nonsense values
    (a caller- or AI-supplied override goes through Pydantic validation, then
    `validator.validate_query`). Over numbers are 0-indexed, like every other over
    number in this project."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    collapse_min_wickets: int = Field(4, ge=2, le=10)
    """COLLAPSE family: at least this many wickets..."""
    collapse_max_runs: int = Field(25, ge=0, le=100)
    """...for at most this many runs (Phase 8's `CollapseCriteria` default)."""
    acceleration_min_run_rate_delta: float = Field(4.0, ge=0.5, le=36.0)
    """RECOVERY / SLOW_START_ACCELERATION: minimum run-rate rise (runs per over)
    between consecutive 3-over windows (Phase 8's `SwingCriteria` default)."""
    slow_start_max_run_rate: float = Field(7.0, ge=0.0, le=36.0)
    """SLOW_START_ACCELERATION: the 'before' window's run rate must be at most this."""
    slow_start_max_start_over: int = Field(5, ge=0, le=19)
    """SLOW_START_ACCELERATION: the slow window must start by this over (default:
    within the powerplay, overs 0-5) -- that is what makes it a slow START."""
    rescue_min_partnership_runs: int = Field(50, ge=1, le=300)
    """PARTNERSHIP_RESCUE: minimum partnership runs."""
    rescue_max_gap_overs: int = Field(1, ge=0, le=5)
    """PARTNERSHIP_RESCUE: the partnership must start within this many overs of the
    collapse's final over."""
    comeback_min_required_rate: float = Field(11.0, ge=0.0, le=36.0)
    """SUCCESSFUL_COMEBACK: the required rate must reach at least this..."""
    comeback_min_rate_rise: float = Field(2.0, ge=0.0, le=36.0)
    """...AND rise at least this much above the chase's starting required rate
    (target / scheduled overs) -- so a big target alone is not a 'comeback'."""
    pressure_spike_min_delta: float = Field(3.0, ge=0.5, le=36.0)
    """CHASE_PRESSURE_SPIKE: minimum required-rate rise between consecutive overs."""
    close_finish_max_runs: int = Field(5, ge=0, le=50)
    """CLOSE_FINISH: won by at most this many runs..."""
    close_finish_max_wickets: int = Field(2, ge=0, le=10)
    """...or by at most this many wickets..."""
    close_finish_max_balls_remaining: int = Field(2, ge=0, le=60)
    """...or with at most this many balls to spare (a tie always qualifies)."""
    low_scoring_max_total: int = Field(140, ge=0, le=300)
    """LOW_SCORING_WIN: the winning side's total is at most this (full-length matches
    only -- see `detect_low_scoring_win`)."""

    def collapse_criteria(self) -> CollapseCriteria:
        return CollapseCriteria(min_wickets=self.collapse_min_wickets, max_runs=self.collapse_max_runs)

    def swing_criteria(self) -> SwingCriteria:
        return SwingCriteria(min_run_rate_delta=self.acceleration_min_run_rate_delta)


DEFAULT_THRESHOLDS = PatternThresholds()


class PatternDefinition(BaseModel):
    pattern: PatternType
    name: str
    description: str
    definition: str
    """The exact, documented, deterministic rule -- shown to a user, never a hidden
    threshold (brief section 12: "do not hide arbitrary thresholds inside prompts")."""
    thresholds: tuple[str, ...]
    """The `PatternThresholds` fields this pattern reads."""
    strength: str
    """What `PatternMatch.strength` measures for this pattern."""
    phrases: tuple[str, ...]


class TimelineStep(BaseModel):
    label: str
    over: int | None = None
    """0-indexed over number, when the step is tied to one."""
    score: str | None = None
    """"runs/wickets", e.g. "137/6"."""
    detail: str | None = None


class PatternMatch(BaseModel):
    pattern: PatternType
    match_id: str
    innings_number: int | None = None
    batting_team: str | None = None
    strength: float
    """Pattern-specific, deterministic -- see `PatternDefinition.strength`. Never
    called a probability (CLAUDE.md rule 17)."""
    interval: tuple[float, float] | None = None
    """(start_over, end_over) the pattern's defining event spans, when applicable --
    the SAME interval evidence and chart highlights use."""
    metrics: dict = Field(default_factory=dict)
    description: str
    why_matched: list[str] = Field(default_factory=list)
    timeline: list[TimelineStep] = Field(default_factory=list)
    result: str | None = None
    """The batting side's outcome: "won" | "lost" | "tied (won super over)" |
    "tied (lost super over)" | "tied" | "no result"."""
    chart: str | None = None
    """Which chart proves this pattern: "score_progression" | "chase_pressure" |
    "partnerships"."""


PATTERN_DEFINITIONS: dict[PatternType, PatternDefinition] = {
    PatternType.COLLAPSE: PatternDefinition(
        pattern=PatternType.COLLAPSE, name="Collapse",
        description="A cluster of quick wickets for few runs.",
        definition="Phase 8 collapse detection: >= collapse_min_wickets (4) wickets for <= collapse_max_runs (25) runs.",
        thresholds=("collapse_min_wickets", "collapse_max_runs"),
        strength="wickets lost / (runs added + 1)",
        phrases=("collapse", "collapses", "collapsed", "batting collapse", "batting collapses"),
    ),
    PatternType.RECOVERY: PatternDefinition(
        pattern=PatternType.RECOVERY, name="Recovery",
        description="A measurable scoring acceleration after a collapse in the same innings.",
        definition="A collapse, AND an acceleration swing (3-over window run rate up by >= acceleration_min_run_rate_delta (4.0)) "
        "whose later window starts after the collapse's final over.",
        thresholds=("collapse_min_wickets", "collapse_max_runs", "acceleration_min_run_rate_delta"),
        strength="run-rate rise of the recovering window (runs per over)",
        phrases=("recovery", "recoveries", "recovered"),
    ),
    PatternType.COLLAPSE_AND_RECOVERY: PatternDefinition(
        pattern=PatternType.COLLAPSE_AND_RECOVERY, name="Collapse and Recovery",
        description="A collapse followed by a measurable recovery in the same innings.",
        definition="A collapse (>= collapse_min_wickets (4) wickets for <= collapse_max_runs (25) runs), then -- later in the same innings -- "
        "an acceleration swing (3-over window run rate up by >= acceleration_min_run_rate_delta (4.0)) whose later window starts after the "
        "collapse's final over. Same matches as RECOVERY, ranked by runs added after the collapse.",
        thresholds=("collapse_min_wickets", "collapse_max_runs", "acceleration_min_run_rate_delta"),
        strength="runs added after the collapse ended",
        phrases=(
            "collapsed but recovered", "collapsed and recovered", "collapsed then recovered", "collapse and recovery",
            "collapse then recovery", "collapse followed by a recovery", "collapse followed by recovery",
        ),
    ),
    PatternType.LATE_COLLAPSE: PatternDefinition(
        pattern=PatternType.LATE_COLLAPSE, name="Late Collapse",
        description="A collapse that began in the death overs.",
        definition=f"A COLLAPSE whose first wicket fell in over >= {_DEATH_START} (the death phase, overs {_DEATH_START}-19).",
        thresholds=("collapse_min_wickets", "collapse_max_runs"),
        strength="wickets lost / (runs added + 1)",
        phrases=("late collapse", "late collapses", "collapsed at the death", "collapsed late", "death over collapse", "death-over collapse"),
    ),
    PatternType.SLOW_START_ACCELERATION: PatternDefinition(
        pattern=PatternType.SLOW_START_ACCELERATION, name="Slow Start, Acceleration",
        description="A team innings that started slowly and then measurably accelerated.",
        definition="An acceleration swing (run rate up by >= acceleration_min_run_rate_delta (4.0) between consecutive 3-over windows) "
        "whose slow window starts by over slow_start_max_start_over (5) with run rate <= slow_start_max_run_rate (7.0). "
        "Team-innings scoped -- for ONE batter's innings, use a strike_rate checkpoint search instead.",
        thresholds=("acceleration_min_run_rate_delta", "slow_start_max_run_rate", "slow_start_max_start_over"),
        strength="run-rate rise (runs per over)",
        phrases=("slow start", "slow starts", "started slowly", "started slow", "started slowly then exploded", "slow start then acceleration"),
    ),
    PatternType.PARTNERSHIP_RESCUE: PatternDefinition(
        pattern=PatternType.PARTNERSHIP_RESCUE, name="Partnership Rescue",
        description="A substantial partnership starting straight after a collapse.",
        definition="A partnership of >= rescue_min_partnership_runs (50) that starts at or after the collapse's last wicket and "
        "within rescue_max_gap_overs (1) over of it.",
        thresholds=("collapse_min_wickets", "collapse_max_runs", "rescue_min_partnership_runs", "rescue_max_gap_overs"),
        strength="partnership runs / rescue_min_partnership_runs",
        phrases=("partnership rescue", "partnership rescues", "rescued by a partnership", "rescue partnership", "rescue partnerships", "rescue stand"),
    ),
    PatternType.SUCCESSFUL_COMEBACK: PatternDefinition(
        pattern=PatternType.SUCCESSFUL_COMEBACK, name="Successful Comeback Chase",
        description="A chase won after the required rate climbed well above where it started.",
        definition="The chasing side won, the required rate reached >= comeback_min_required_rate (11.0), and that peak is "
        ">= comeback_min_rate_rise (2.0) above the starting required rate (target / scheduled overs).",
        thresholds=("comeback_min_required_rate", "comeback_min_rate_rise"),
        strength="peak required run rate",
        phrases=("comeback chase", "comeback chases", "successful comeback", "comeback win", "comeback wins", "comeback victories", "came back to win"),
    ),
    PatternType.CHASE_PRESSURE_SPIKE: PatternDefinition(
        pattern=PatternType.CHASE_PRESSURE_SPIKE, name="Chase Pressure Spike",
        description="The required run rate rose sharply from one over to the next during a chase, whatever the result.",
        definition="Two consecutive over-end chase points where the required rate rises by >= pressure_spike_min_delta (3.0), "
        "both at or below 36 (the most scorable in one over).",
        thresholds=("pressure_spike_min_delta",),
        strength="largest one-over required-rate rise",
        phrases=("pressure spike", "pressure spikes", "chase pressure spike", "required rate spike", "required rate spiked", "required rate jumped"),
    ),
    PatternType.CLOSE_FINISH: PatternDefinition(
        pattern=PatternType.CLOSE_FINISH, name="Close Finish",
        description="A match decided by a small margin.",
        definition="A tie, OR won by <= close_finish_max_runs (5) runs, OR won by <= close_finish_max_wickets (2) wickets, "
        "OR won with <= close_finish_max_balls_remaining (2) balls to spare.",
        thresholds=("close_finish_max_runs", "close_finish_max_wickets", "close_finish_max_balls_remaining"),
        strength="1.0 for a tie; 1 - runs/10 for a runs win; 1 - min(wickets/3, balls to spare/6) for a wickets win",
        phrases=("close finish", "close finishes", "close match", "close matches", "close game", "close games", "tight finish",
                 "tight finishes", "nail-biter", "nail-biters", "nail biter", "nail biters", "thriller", "thrillers"),
    ),
    PatternType.LOW_SCORING_WIN: PatternDefinition(
        pattern=PatternType.LOW_SCORING_WIN, name="Low-Scoring Win",
        description="A full-length match won with a low total.",
        definition="The winning side's total is <= low_scoring_max_total (140), in a completed, non-DLS, full 20-over match "
        "(rain-reduced matches are excluded -- a low total there is not comparable).",
        thresholds=("low_scoring_max_total",),
        strength="(low_scoring_max_total - winning total) / low_scoring_max_total",
        phrases=("low scoring win", "low-scoring win", "low scoring wins", "low-scoring wins", "unusual low-scoring win", "defended a low total", "defended low totals"),
    ),
}


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _innings(mi: MatchIntelligence, innings_number: int):
    return next((i for i in mi.innings if i.innings_number == innings_number), None)


def innings_result(mi: MatchIntelligence, innings_number: int) -> str | None:
    """The batting side of `innings_number`'s match outcome, from match metadata
    only (`winner`, `result_special`, `eliminator_winner` for a super-over tie)."""
    inn = _innings(mi, innings_number)
    if inn is None:
        return None
    if mi.result_special == "no result":
        return "no result"
    if mi.result_special == "tie":
        if mi.eliminator_winner is None:
            return "tied"
        return "tied (won super over)" if mi.eliminator_winner == inn.batting_team else "tied (lost super over)"
    if mi.winner is None:
        return "no result"
    return "won" if mi.winner == inn.batting_team else "lost"


def _score(runs: int, wickets: int | None) -> str:
    return f"{runs}/{wickets}" if wickets is not None else str(runs)


def _innings_end_step(mi: MatchIntelligence, innings_number: int) -> TimelineStep | None:
    inn = _innings(mi, innings_number)
    if inn is None:
        return None
    return TimelineStep(label="Innings end", score=_score(inn.runs, inn.wickets), detail=f"{inn.overs_display} overs")


def _collapse_steps(c) -> list[TimelineStep]:
    return [
        TimelineStep(label="Collapse began", over=c.start_over, score=_score(c.start_score, c.start_wickets)),
        TimelineStep(
            label="Collapse ended", over=c.end_over, score=_score(c.end_score, c.end_wickets),
            detail=f"{c.wickets_lost} wickets for {c.runs_added} runs",
        ),
    ]


def _regular_innings(mi: MatchIntelligence):
    return [i for i in mi.innings if not i.is_super_over]


# ---------------------------------------------------------------------------
# Detectors -- one per PatternType, each (mi, thresholds) -> list[PatternMatch].
# `mi` must have been built with `thresholds.collapse_criteria()`/`swing_criteria()`
# (`get_match_facts` guarantees this).
# ---------------------------------------------------------------------------


def detect_collapse(mi: MatchIntelligence, t: PatternThresholds = DEFAULT_THRESHOLDS) -> list[PatternMatch]:
    matches = []
    for c in mi.collapses:
        inn = _innings(mi, c.innings_number)
        if inn is None or inn.is_super_over:
            continue
        steps = _collapse_steps(c)
        end = _innings_end_step(mi, c.innings_number)
        matches.append(PatternMatch(
            pattern=PatternType.COLLAPSE, match_id=mi.match_id, innings_number=c.innings_number, batting_team=inn.batting_team,
            strength=round(c.wickets_lost / (c.runs_added + 1), 3), interval=(float(c.start_over), float(c.end_over)),
            metrics={
                "wickets_lost": c.wickets_lost, "runs_added": c.runs_added, "legal_balls": c.legal_balls,
                "start_score": c.start_score, "start_wickets": c.start_wickets, "end_score": c.end_score, "end_wickets": c.end_wickets,
            },
            description=f"{inn.batting_team}: {_score(c.start_score, c.start_wickets)} → {_score(c.end_score, c.end_wickets)} "
            f"({c.wickets_lost} wickets for {c.runs_added} runs, overs {c.start_over}-{c.end_over}).",
            why_matched=[
                f"{c.wickets_lost} wickets fell for {c.runs_added} runs between overs {c.start_over} and {c.end_over} "
                f"(rule: >= {t.collapse_min_wickets} wickets for <= {t.collapse_max_runs} runs).",
                f"Dismissed: {', '.join(c.players_dismissed)}." if c.players_dismissed else "",
            ],
            timeline=[*steps, *([end] if end else [])],
            result=innings_result(mi, c.innings_number), chart="score_progression",
        ))
    for m in matches:
        m.why_matched = [w for w in m.why_matched if w]
    return matches


def _recoveries(mi: MatchIntelligence, t: PatternThresholds):
    """Pairs each collapse with the FIRST acceleration swing whose later window starts
    after the collapse's final over -- shared by RECOVERY and COLLAPSE_AND_RECOVERY."""
    pairs = []
    for c in mi.collapses:
        inn = _innings(mi, c.innings_number)
        if inn is None or inn.is_super_over:
            continue
        accel = next(
            (s for s in mi.swings if s.innings_number == c.innings_number and s.kind == "acceleration" and s.after.start_over > c.end_over),
            None,
        )
        if accel is not None:
            pairs.append((c, accel, inn))
    return pairs


def _recovery_match(pattern: PatternType, mi: MatchIntelligence, t: PatternThresholds, c, s, inn) -> PatternMatch:
    recovery_runs = inn.runs - c.end_score
    strength = recovery_runs if pattern == PatternType.COLLAPSE_AND_RECOVERY else (s.run_rate_delta or 0.0)
    return PatternMatch(
        pattern=pattern, match_id=mi.match_id, innings_number=c.innings_number, batting_team=inn.batting_team,
        strength=round(float(strength), 3), interval=(float(c.start_over), float(s.after.end_over)),
        metrics={
            "collapse_wickets": c.wickets_lost, "collapse_runs": c.runs_added,
            "collapse_start_score": c.start_score, "collapse_start_wickets": c.start_wickets,
            "collapse_end_score": c.end_score, "collapse_end_wickets": c.end_wickets,
            "run_rate_before": round(s.before.run_rate, 2) if s.before.run_rate is not None else None,
            "run_rate_after": round(s.after.run_rate, 2) if s.after.run_rate is not None else None,
            "run_rate_delta": round(s.run_rate_delta, 2) if s.run_rate_delta is not None else None,
            "runs_after_collapse": recovery_runs, "final_score": inn.runs, "final_wickets": inn.wickets,
        },
        description=f"{inn.batting_team}: collapsed {_score(c.start_score, c.start_wickets)} → {_score(c.end_score, c.end_wickets)}, "
        f"recovered to {_score(inn.runs, inn.wickets)}.",
        why_matched=[
            f"Collapse: {c.wickets_lost} wickets for {c.runs_added} runs, overs {c.start_over}-{c.end_over} "
            f"(rule: >= {t.collapse_min_wickets} wickets for <= {t.collapse_max_runs} runs).",
            f"Recovery: run rate rose from {s.before.run_rate:.1f} (overs {s.before.start_over}-{s.before.end_over}) to "
            f"{s.after.run_rate:.1f} (overs {s.after.start_over}-{s.after.end_over}), +{s.run_rate_delta:.1f} "
            f"(rule: >= {t.acceleration_min_run_rate_delta}).",
            f"{recovery_runs} runs were added after the collapse.",
        ],
        timeline=[
            *_collapse_steps(c),
            TimelineStep(label="Acceleration", over=s.after.start_over, detail=f"{s.after.run_rate:.1f} runs/over in overs {s.after.start_over}-{s.after.end_over}"),
            *([e] if (e := _innings_end_step(mi, c.innings_number)) else []),
        ],
        result=innings_result(mi, c.innings_number), chart="score_progression",
    )


def detect_recovery(mi: MatchIntelligence, t: PatternThresholds = DEFAULT_THRESHOLDS) -> list[PatternMatch]:
    return [_recovery_match(PatternType.RECOVERY, mi, t, c, s, inn) for c, s, inn in _recoveries(mi, t)]


def detect_collapse_and_recovery(mi: MatchIntelligence, t: PatternThresholds = DEFAULT_THRESHOLDS) -> list[PatternMatch]:
    return [_recovery_match(PatternType.COLLAPSE_AND_RECOVERY, mi, t, c, s, inn) for c, s, inn in _recoveries(mi, t)]


def detect_late_collapse(mi: MatchIntelligence, t: PatternThresholds = DEFAULT_THRESHOLDS) -> list[PatternMatch]:
    out = []
    for m in detect_collapse(mi, t):
        if m.interval is not None and m.interval[0] >= _DEATH_START:
            out.append(m.model_copy(update={
                "pattern": PatternType.LATE_COLLAPSE,
                "why_matched": [*m.why_matched, f"It began in over {int(m.interval[0])}, inside the death overs ({_DEATH_START}-19)."],
            }))
    return out


def detect_slow_start_acceleration(mi: MatchIntelligence, t: PatternThresholds = DEFAULT_THRESHOLDS) -> list[PatternMatch]:
    matches = []
    for s in mi.swings:
        if s.kind != "acceleration" or s.before.run_rate is None or s.after.run_rate is None:
            continue
        if s.before.start_over > t.slow_start_max_start_over or s.before.run_rate > t.slow_start_max_run_rate:
            continue
        inn = _innings(mi, s.innings_number)
        if inn is None or inn.is_super_over:
            continue
        overs = {o.over_number: o for o in mi.over_states if o.innings_number == s.innings_number}
        before_end, after_end = overs.get(s.before.end_over), overs.get(s.after.end_over)
        matches.append(PatternMatch(
            pattern=PatternType.SLOW_START_ACCELERATION, match_id=mi.match_id, innings_number=s.innings_number, batting_team=inn.batting_team,
            strength=round(s.run_rate_delta or 0.0, 3), interval=(float(s.before.start_over), float(s.after.end_over)),
            metrics={
                "before_run_rate": round(s.before.run_rate, 2), "after_run_rate": round(s.after.run_rate, 2),
                "run_rate_delta": round(s.run_rate_delta, 2), "before_runs": s.before.runs, "after_runs": s.after.runs,
            },
            description=f"{inn.batting_team}: {s.before.run_rate:.1f} runs/over in overs {s.before.start_over}-{s.before.end_over}, "
            f"then {s.after.run_rate:.1f} in overs {s.after.start_over}-{s.after.end_over}.",
            why_matched=[
                f"Slow start: {s.before.runs} runs in overs {s.before.start_over}-{s.before.end_over} ({s.before.run_rate:.1f}/over; "
                f"rule: <= {t.slow_start_max_run_rate}/over, starting by over {t.slow_start_max_start_over}).",
                f"Acceleration: {s.after.runs} runs in overs {s.after.start_over}-{s.after.end_over} ({s.after.run_rate:.1f}/over), "
                f"+{s.run_rate_delta:.1f} (rule: >= {t.acceleration_min_run_rate_delta}).",
            ],
            timeline=[
                *([TimelineStep(label="End of slow window", over=s.before.end_over, score=_score(before_end.cumulative_runs, before_end.cumulative_wickets))] if before_end else []),
                *([TimelineStep(label="End of acceleration", over=s.after.end_over, score=_score(after_end.cumulative_runs, after_end.cumulative_wickets))] if after_end else []),
                *([e] if (e := _innings_end_step(mi, s.innings_number)) else []),
            ],
            result=innings_result(mi, s.innings_number), chart="score_progression",
        ))
    return matches


def detect_partnership_rescue(mi: MatchIntelligence, t: PatternThresholds = DEFAULT_THRESHOLDS) -> list[PatternMatch]:
    matches = []
    for p in mi.partnerships:
        if p.runs < t.rescue_min_partnership_runs:
            continue
        collapse = next(
            (
                c for c in mi.collapses
                if c.innings_number == p.innings_number and p.start_score >= c.end_score
                and c.end_over <= p.start_over <= c.end_over + t.rescue_max_gap_overs
            ),
            None,
        )
        inn = _innings(mi, p.innings_number)
        if collapse is None or inn is None or inn.is_super_over:
            continue
        end_wkts = collapse.end_wickets
        matches.append(PatternMatch(
            pattern=PatternType.PARTNERSHIP_RESCUE, match_id=mi.match_id, innings_number=p.innings_number, batting_team=inn.batting_team,
            strength=round(p.runs / t.rescue_min_partnership_runs, 3), interval=(float(p.start_over), float(p.end_over)),
            metrics={
                "partnership_runs": p.runs, "partnership_balls": p.legal_balls, "batter_a": p.batter_a_display_name,
                "batter_a_runs": p.batter_a_runs, "batter_b": p.batter_b_display_name, "batter_b_runs": p.batter_b_runs,
                "partnership_start_score": p.start_score, "partnership_end_score": p.end_score,
                "collapse_wickets": collapse.wickets_lost, "collapse_runs": collapse.runs_added,
            },
            description=f"{inn.batting_team}: after collapsing to {_score(collapse.end_score, end_wkts)}, "
            f"{p.batter_a_display_name} & {p.batter_b_display_name} added {p.runs} ({p.legal_balls} balls).",
            why_matched=[
                f"Collapse: {collapse.wickets_lost} wickets for {collapse.runs_added} runs, overs {collapse.start_over}-{collapse.end_over}.",
                f"{p.batter_a_display_name} ({p.batter_a_runs}) & {p.batter_b_display_name} ({p.batter_b_runs}) added {p.runs} runs "
                f"from over {p.start_over} to {p.end_over} (rule: >= {t.rescue_min_partnership_runs} runs, starting within "
                f"{t.rescue_max_gap_overs} over of the collapse's end).",
            ],
            timeline=[
                *_collapse_steps(collapse),
                TimelineStep(
                    label="Partnership ended" if p.ended_by_dismissal else "Partnership unbeaten", over=p.end_over,
                    score=str(p.end_score), detail=f"{p.runs} runs",
                ),
                *([e] if (e := _innings_end_step(mi, p.innings_number)) else []),
            ],
            result=innings_result(mi, p.innings_number), chart="partnerships",
        ))
    return matches


def _chase_innings(mi: MatchIntelligence):
    return next((i for i in mi.innings if i.is_chase and not i.is_super_over), None)


def detect_successful_comeback(mi: MatchIntelligence, t: PatternThresholds = DEFAULT_THRESHOLDS) -> list[PatternMatch]:
    chase = _chase_innings(mi)
    if chase is None or not chase.chase_successful or not chase.target_legal_balls:
        return []
    points = [p for p in mi.chase_pressure if p.innings_number == chase.innings_number and p.required_run_rate is not None and p.required_run_rate <= _MAX_MEANINGFUL_RRR]
    if not points:
        return []
    start_rrr = chase.target_runs / (chase.target_legal_balls / 6)
    peak = max(points, key=lambda p: p.required_run_rate)
    rise = peak.required_run_rate - start_rrr
    if peak.required_run_rate < t.comeback_min_required_rate or rise < t.comeback_min_rate_rise:
        return []
    return [PatternMatch(
        pattern=PatternType.SUCCESSFUL_COMEBACK, match_id=mi.match_id, innings_number=chase.innings_number, batting_team=chase.batting_team,
        strength=round(peak.required_run_rate, 3), interval=(float(peak.over_number), float(points[-1].over_number)),
        metrics={
            "target": chase.target_runs, "starting_required_rate": round(start_rrr, 2), "peak_required_rate": round(peak.required_run_rate, 2),
            "peak_over": peak.over_number, "score_at_peak": peak.score, "wickets_remaining_at_peak": peak.wickets_remaining,
            "runs_required_at_peak": peak.runs_required, "balls_remaining_at_peak": peak.legal_balls_remaining,
        },
        description=f"{chase.batting_team} needed {peak.runs_required} off {peak.legal_balls_remaining} balls after over {peak.over_number} "
        f"(required {peak.required_run_rate:.1f}/over) and still reached {chase.target_runs}.",
        why_matched=[
            f"Starting required rate: {start_rrr:.2f}/over (target {chase.target_runs}).",
            f"Peak required rate: {peak.required_run_rate:.2f}/over after over {peak.over_number} "
            f"(rule: >= {t.comeback_min_required_rate} and >= {t.comeback_min_rate_rise} above the start).",
            f"{chase.batting_team} won the chase.",
        ],
        timeline=[
            TimelineStep(label="Chase began", over=None, score="0/0", detail=f"target {chase.target_runs}"),
            TimelineStep(label="Peak pressure", over=peak.over_number, score=_score(peak.score, 10 - peak.wickets_remaining),
                         detail=f"needed {peak.runs_required} off {peak.legal_balls_remaining} balls"),
            TimelineStep(label="Target reached", score=_score(chase.runs, chase.wickets), detail=f"{chase.overs_display} overs"),
        ],
        result=innings_result(mi, chase.innings_number), chart="chase_pressure",
    )]


_MAX_MEANINGFUL_RRR = 36.0
"""The ceiling of a cricket-meaningful required run rate -- 36 is the maximum
theoretically scorable in one 6-ball over (six sixes). Beyond this, `required_run_rate`
is still a correctly-computed number (CLAUDE.md rule 17 -- nothing here is
fabricated), but it's a mathematical artifact of a chase that's already effectively
over (e.g. requiring 714 runs/over with 1 ball left), not a new "pressure" signal --
excluded so it isn't mistaken for one."""


def detect_chase_pressure_spike(mi: MatchIntelligence, t: PatternThresholds = DEFAULT_THRESHOLDS) -> list[PatternMatch]:
    chase = _chase_innings(mi)
    if chase is None:
        return []
    points = sorted((p for p in mi.chase_pressure if p.innings_number == chase.innings_number), key=lambda p: p.over_number)
    best_delta, best_pair = 0.0, None
    for a, b in zip(points, points[1:]):
        if a.required_run_rate is None or b.required_run_rate is None:
            continue
        if a.required_run_rate > _MAX_MEANINGFUL_RRR or b.required_run_rate > _MAX_MEANINGFUL_RRR:
            continue
        delta = b.required_run_rate - a.required_run_rate
        if delta > best_delta:
            best_delta, best_pair = delta, (a, b)
    if best_pair is None or best_delta < t.pressure_spike_min_delta:
        return []
    a, b = best_pair
    return [PatternMatch(
        pattern=PatternType.CHASE_PRESSURE_SPIKE, match_id=mi.match_id, innings_number=chase.innings_number, batting_team=chase.batting_team,
        strength=round(best_delta, 3), interval=(float(a.over_number), float(b.over_number)),
        metrics={
            "rrr_before": round(a.required_run_rate, 2), "rrr_after": round(b.required_run_rate, 2), "rrr_rise": round(best_delta, 2),
            "runs_in_over": b.score - a.score, "wickets_in_over": a.wickets_remaining - b.wickets_remaining,
        },
        description=f"{chase.batting_team}: required rate jumped {a.required_run_rate:.1f} → {b.required_run_rate:.1f} in over {b.over_number}.",
        why_matched=[
            f"After over {a.over_number}: needed {a.runs_required} off {a.legal_balls_remaining} ({a.required_run_rate:.2f}/over).",
            f"After over {b.over_number}: needed {b.runs_required} off {b.legal_balls_remaining} ({b.required_run_rate:.2f}/over) -- "
            f"a rise of {best_delta:.2f} (rule: >= {t.pressure_spike_min_delta}).",
        ],
        timeline=[
            TimelineStep(label="Before the spike", over=a.over_number, score=_score(a.score, 10 - a.wickets_remaining), detail=f"RRR {a.required_run_rate:.2f}"),
            TimelineStep(label="After the spike", over=b.over_number, score=_score(b.score, 10 - b.wickets_remaining), detail=f"RRR {b.required_run_rate:.2f}"),
            TimelineStep(label="Innings end", score=_score(chase.runs, chase.wickets), detail=f"target {chase.target_runs}"),
        ],
        result=innings_result(mi, chase.innings_number), chart="chase_pressure",
    )]


def detect_close_finish(mi: MatchIntelligence, t: PatternThresholds = DEFAULT_THRESHOLDS) -> list[PatternMatch]:
    chase = _chase_innings(mi)
    regular = _regular_innings(mi)
    if chase is None or len(regular) < 2:
        return []
    why: list[str] = []
    if mi.result_special == "tie":
        strength, margin = 1.0, "tie"
        why.append("Scores were level (a tie)" + (f"; {mi.eliminator_winner} won the super over." if mi.eliminator_winner else "."))
    elif mi.win_by_runs is not None and mi.win_by_runs <= t.close_finish_max_runs:
        strength, margin = 1.0 - mi.win_by_runs / 10.0, f"{int(mi.win_by_runs)} runs"
        why.append(f"{mi.winner} won by {int(mi.win_by_runs)} runs (rule: <= {t.close_finish_max_runs}).")
    elif mi.win_by_wickets is not None and chase.target_legal_balls is not None:
        balls_left = max(chase.target_legal_balls - chase.legal_balls_bowled, 0)
        if mi.win_by_wickets > t.close_finish_max_wickets and balls_left > t.close_finish_max_balls_remaining:
            return []
        strength = 1.0 - min(mi.win_by_wickets / 3.0, balls_left / 6.0)
        margin = f"{int(mi.win_by_wickets)} wickets, {balls_left} balls to spare"
        why.append(
            f"{mi.winner} won by {int(mi.win_by_wickets)} wicket(s) with {balls_left} ball(s) to spare "
            f"(rule: <= {t.close_finish_max_wickets} wickets or <= {t.close_finish_max_balls_remaining} balls)."
        )
    else:
        return []
    first = regular[0]
    return [PatternMatch(
        pattern=PatternType.CLOSE_FINISH, match_id=mi.match_id, innings_number=chase.innings_number, batting_team=chase.batting_team,
        strength=round(max(strength, 0.0), 3), interval=None,
        metrics={"margin": margin, "first_innings": _score(first.runs, first.wickets), "chase": _score(chase.runs, chase.wickets), "target": chase.target_runs},
        description=f"{first.batting_team} {_score(first.runs, first.wickets)} vs {chase.batting_team} {_score(chase.runs, chase.wickets)} -- decided by {margin}.",
        why_matched=why,
        timeline=[
            TimelineStep(label=f"{first.batting_team} innings", score=_score(first.runs, first.wickets), detail=f"{first.overs_display} overs"),
            TimelineStep(label=f"{chase.batting_team} chase", score=_score(chase.runs, chase.wickets), detail=f"{chase.overs_display} overs, target {chase.target_runs}"),
        ],
        result=innings_result(mi, chase.innings_number), chart="chase_pressure",
    )]


def detect_low_scoring_win(mi: MatchIntelligence, t: PatternThresholds = DEFAULT_THRESHOLDS) -> list[PatternMatch]:
    if mi.winner is None or mi.dls_applied or mi.result_special is not None:
        return []
    regular = _regular_innings(mi)
    if len(regular) < 2 or any(i.target_legal_balls is not None and i.target_legal_balls < _FULL_INNINGS_BALLS for i in regular):
        return []
    winning = next((i for i in regular if i.batting_team == mi.winner), None)
    losing = next((i for i in regular if i.batting_team != mi.winner), None)
    if winning is None or losing is None or winning.runs > t.low_scoring_max_total:
        return []
    return [PatternMatch(
        pattern=PatternType.LOW_SCORING_WIN, match_id=mi.match_id, innings_number=winning.innings_number, batting_team=winning.batting_team,
        strength=round((t.low_scoring_max_total - winning.runs) / t.low_scoring_max_total, 3) if t.low_scoring_max_total else 0.0,
        metrics={"winning_total": winning.runs, "winning_wickets": winning.wickets, "losing_total": losing.runs, "losing_wickets": losing.wickets},
        description=f"{winning.batting_team} won with {_score(winning.runs, winning.wickets)}; {losing.batting_team} made {_score(losing.runs, losing.wickets)}.",
        why_matched=[
            f"Winning total {winning.runs} (rule: <= {t.low_scoring_max_total}) in a full 20-over, non-DLS match.",
            f"{losing.batting_team} were held to {_score(losing.runs, losing.wickets)}.",
        ],
        timeline=[
            TimelineStep(label=f"{regular[0].batting_team} innings", score=_score(regular[0].runs, regular[0].wickets), detail=f"{regular[0].overs_display} overs"),
            TimelineStep(label=f"{regular[1].batting_team} innings", score=_score(regular[1].runs, regular[1].wickets), detail=f"{regular[1].overs_display} overs"),
        ],
        result="won", chart="score_progression",
    )]


PATTERN_DETECTORS = {
    PatternType.COLLAPSE: detect_collapse,
    PatternType.RECOVERY: detect_recovery,
    PatternType.COLLAPSE_AND_RECOVERY: detect_collapse_and_recovery,
    PatternType.LATE_COLLAPSE: detect_late_collapse,
    PatternType.SLOW_START_ACCELERATION: detect_slow_start_acceleration,
    PatternType.PARTNERSHIP_RESCUE: detect_partnership_rescue,
    PatternType.SUCCESSFUL_COMEBACK: detect_successful_comeback,
    PatternType.CHASE_PRESSURE_SPIKE: detect_chase_pressure_spike,
    PatternType.CLOSE_FINISH: detect_close_finish,
    PatternType.LOW_SCORING_WIN: detect_low_scoring_win,
}

PATTERN_PHRASE_MAP: dict[str, PatternType] = {
    phrase: pt for pt, d in PATTERN_DEFINITIONS.items() for phrase in d.phrases
}


# ---------------------------------------------------------------------------
# Cached per-match facts + scan
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PhaseLine:
    runs: int
    wickets: int
    legal_balls: int


@dataclass(frozen=True)
class InningsProfile:
    """Phase 17: one regular innings' phase-by-phase shape, summed from the
    `MatchIntelligence.over_states` the match build already produced (no delivery
    re-aggregation). Team runs include extras, wickets are team wickets -- the same
    over-state figures every score-progression chart uses."""

    innings_number: int
    batting_team_id: str | None
    bowling_team_id: str | None
    is_chase: bool
    chase_successful: bool | None
    target: int | None
    runs: int
    wickets: int
    legal_balls: int
    phases: dict[str, PhaseLine]
    required_rate_after_powerplay: float | None
    """Chase innings only: required run rate at the end of over 6 (None if the chase
    was already over)."""
    required_rate_after_middle: float | None
    """Chase innings only: required run rate at the end of over 15."""
    batter_runs: tuple[tuple[str, str, int], ...] = ()
    """(player_id, display_name, runs) per batter, summed from this innings'
    partnerships (each partnership records each batter's runs on strike) -- the
    batch match build leaves `InningsSummary.top_scorer` unset, so this is the
    per-player contribution source."""


@dataclass
class MatchFacts:
    """Everything a Detective or partnership search needs from one match, computed
    ONCE: every pattern's matches (for one `PatternThresholds`), the match's
    regular-innings partnerships and (Phase 17) each regular innings' phase profile."""

    patterns: dict[PatternType, list[PatternMatch]] = field(default_factory=dict)
    partnerships: list[Partnership] = field(default_factory=list)
    innings: list[InningsProfile] = field(default_factory=list)


SCAN_BATCH_SIZE = 250
"""Matches reconstructed per batched query -- bounds peak memory (each batch holds
~250 matches' `DeliveryState` rows) while keeping the query count fixed per batch."""

_FACT_CACHE: dict[tuple, dict[str, MatchFacts]] = {}
_FACT_CACHE_LOCK = threading.Lock()


def _database_identity(connection) -> tuple | None:
    """(absolute path, mtime, size) of the connection's database FILE, or `None` for
    an in-memory database (never cached -- test fixtures build a fresh one each
    time). Rebuilding the dataset changes mtime/size, so the cache can't go stale."""
    try:
        row = connection.execute("SELECT path FROM duckdb_databases() WHERE database_name = current_database()").fetchone()
    except Exception:
        return None
    path = row[0] if row else None
    if not path or not os.path.exists(path):
        return None
    st = os.stat(path)
    return (os.path.normcase(os.path.abspath(path)), st.st_mtime_ns, st.st_size)


def innings_profiles(mi: MatchIntelligence) -> list[InningsProfile]:
    out = []
    for inn in _regular_innings(mi):
        overs = [o for o in mi.over_states if o.innings_number == inn.innings_number]
        phases = {}
        for phase in PHASE_OVER_RANGES:
            sel = [o for o in overs if o.phase == phase]
            phases[phase] = PhaseLine(sum(o.runs for o in sel), sum(o.wickets for o in sel), sum(o.legal_balls for o in sel))

        def rrr_after(over_number: int) -> float | None:
            state = next((o for o in overs if o.over_number == over_number), None)
            return state.required_run_rate if state is not None else None

        runs_by: dict[str, list] = {}
        for p in mi.partnerships:
            if p.innings_number != inn.innings_number:
                continue
            for pid, name, r in ((p.batter_a_id, p.batter_a_display_name, p.batter_a_runs), (p.batter_b_id, p.batter_b_display_name, p.batter_b_runs)):
                entry = runs_by.setdefault(pid, [name, 0])
                entry[1] += r
        out.append(InningsProfile(
            innings_number=inn.innings_number, batting_team_id=inn.batting_team_id, bowling_team_id=inn.bowling_team_id,
            is_chase=inn.is_chase, chase_successful=inn.chase_successful, target=inn.target_runs, runs=inn.runs, wickets=inn.wickets,
            legal_balls=inn.legal_balls_bowled, phases=phases,
            required_rate_after_powerplay=rrr_after(PHASE_OVER_RANGES["powerplay"][1]) if inn.is_chase else None,
            required_rate_after_middle=rrr_after(PHASE_OVER_RANGES["middle"][1]) if inn.is_chase else None,
            batter_runs=tuple(sorted(((pid, n, r) for pid, (n, r) in runs_by.items()), key=lambda t: -t[2])),
        ))
    return out


def compute_match_facts(mi: MatchIntelligence, t: PatternThresholds) -> MatchFacts:
    regular = {i.innings_number for i in _regular_innings(mi)}
    return MatchFacts(
        patterns={pt: detector(mi, t) for pt, detector in PATTERN_DETECTORS.items()},
        partnerships=[p for p in mi.partnerships if p.innings_number in regular],
        innings=innings_profiles(mi),
    )


def get_match_facts(match_ids: list[str], connection, thresholds: PatternThresholds = DEFAULT_THRESHOLDS) -> dict[str, MatchFacts]:
    """`match_id -> MatchFacts` for `match_ids`, reconstructing only matches not
    already cached for this database file + thresholds."""
    from ipl_intelligence.match_intelligence.match import build_match_intelligence_batch

    identity = _database_identity(connection)
    key = (identity, thresholds.model_dump_json()) if identity is not None else None
    cache = _FACT_CACHE.setdefault(key, {}) if key is not None else {}
    missing = [m for m in match_ids if m not in cache]
    for start in range(0, len(missing), SCAN_BATCH_SIZE):
        batch = build_match_intelligence_batch(
            missing[start : start + SCAN_BATCH_SIZE], connection,
            collapse_criteria=thresholds.collapse_criteria(), swing_criteria=thresholds.swing_criteria(),
        )
        computed = {mid: compute_match_facts(mi, thresholds) for mid, mi in batch.items()}
        with _FACT_CACHE_LOCK:
            cache.update(computed)
    return {m: cache[m] for m in match_ids if m in cache}


def uncached_match_count(match_ids: list[str], connection, thresholds: PatternThresholds = DEFAULT_THRESHOLDS) -> int:
    """How many of `match_ids` `get_match_facts` would have to rebuild (Phase 17's
    research budget counts these as the expensive operation)."""
    identity = _database_identity(connection)
    if identity is None:
        return len(match_ids)
    cache = _FACT_CACHE.get((identity, thresholds.model_dump_json()), {})
    return sum(1 for m in match_ids if m not in cache)


def warm_fact_cache(connection) -> int:
    """Precomputes default-threshold facts for every match -- called once in a
    background thread at API startup (`api.app.lifespan`) so the first interactive
    Detective search doesn't pay the whole-dataset reconstruction. Returns the
    number of matches cached."""
    ids = [r[0] for r in connection.execute("SELECT match_id FROM matches ORDER BY start_date, match_id").fetchall()]
    return len(get_match_facts(ids, connection))


def clear_fact_cache() -> None:
    with _FACT_CACHE_LOCK:
        _FACT_CACHE.clear()


def scan_patterns(
    pattern: PatternType, match_ids: list[str], connection, *,
    thresholds: PatternThresholds = DEFAULT_THRESHOLDS, min_strength: float | None = None,
) -> list[PatternMatch]:
    """Every `pattern` match across `match_ids` (already narrowed by the caller's
    team/season/venue/date filters), sorted by strength descending; ties keep the
    caller's match order (date order from `executor._candidate_match_ids_only`)."""
    facts = get_match_facts(match_ids, connection, thresholds)
    results = [
        m for mid in match_ids if mid in facts for m in facts[mid].patterns[pattern]
        if min_strength is None or m.strength >= min_strength
    ]
    results.sort(key=lambda m: m.strength, reverse=True)
    return results


def search_patterns(
    pattern: PatternType, match_ids: list[str], connection, *, min_strength: float | None = None, limit: int = 20,
    thresholds: PatternThresholds = DEFAULT_THRESHOLDS,
) -> list[PatternMatch]:
    """Composable Detective search (brief section 15) -- `scan_patterns`, capped."""
    return scan_patterns(pattern, match_ids, connection, thresholds=thresholds, min_strength=min_strength)[:limit]
