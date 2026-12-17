"""Pure `VisualizationSpec` builders -- every function here takes an already-computed
`analytics`/`match_intelligence` result and returns a spec. None of them touch a
database, compute a cricket statistic, or call an AI provider (CLAUDE.md rule 1/14;
this phase's "charts consume already-computed structured evidence" architecture rule).
"""

from __future__ import annotations

from ipl_intelligence.analytics.models import BattingStats, BowlingStats, Matchup
from ipl_intelligence.analytics.phases import PHASE_OVER_RANGES
from ipl_intelligence.match_intelligence.models import MatchIntelligence, OverState, Partnership
from ipl_intelligence.visualization.spec import (
    Annotation,
    DataSeries,
    ReferenceLine,
    SeriesPoint,
    VisualizationSpec,
    unsupported_spec,
)

_PHASE_BOUNDARY_OVERS = sorted({lo for lo, _ in PHASE_OVER_RANGES.values()} | {hi + 1 for _, hi in PHASE_OVER_RANGES.values()})


def _phase_boundary_annotations(max_over: int) -> list[Annotation]:
    return [
        Annotation(x=over, text=f"over {over}", kind="phase_boundary")
        for over in _PHASE_BOUNDARY_OVERS
        if 0 < over <= max_over
    ]


def _innings_label(mi: MatchIntelligence, innings_number: int) -> str:
    summary = next((i for i in mi.innings if i.innings_number == innings_number), None)
    return summary.batting_team if summary else f"Innings {innings_number}"


# ---------------------------------------------------------------------------
# 1. Score progression / worm chart -- the flagship visualization.
# ---------------------------------------------------------------------------


def build_score_progression_spec(
    mi: MatchIntelligence, *, highlight_collapses: bool = False, highlight_turning_points: bool = True
) -> VisualizationSpec:
    """Cumulative runs vs. legal-delivery progression, one series per innings, with
    wicket markers, phase boundaries, and (for a chase) a target reference line.
    `highlight_collapses=True` annotates detected collapse regions directly on this
    chart rather than building a separate one (this phase's stated preference)."""
    if not mi.over_states:
        return unsupported_spec("score_progression", "No delivery data reconstructed for this match.")

    by_innings: dict[int, list[OverState]] = {}
    for over in mi.over_states:
        by_innings.setdefault(over.innings_number, []).append(over)

    series: list[DataSeries] = []
    annotations: list[Annotation] = []
    max_ball = 0
    for innings_number in sorted(by_innings):
        overs = sorted(by_innings[innings_number], key=lambda o: o.over_number)
        points = [SeriesPoint(x=0, y=0, meta={"over": 0})]
        for over in overs:
            points.append(
                SeriesPoint(
                    x=over.cumulative_legal_balls, y=over.cumulative_runs,
                    meta={"over": over.over_number, "wickets": over.cumulative_wickets, "runs_this_over": over.runs},
                )
            )
            max_ball = max(max_ball, over.cumulative_legal_balls)
        series.append(DataSeries(kind="line", name=_innings_label(mi, innings_number), points=points))

    target = next((i.target_runs for i in mi.innings if i.is_chase and i.target_runs is not None), None)
    reference_lines = [ReferenceLine(axis="y", value=target, label=f"Target {target}")] if target is not None else []

    annotations.extend(_phase_boundary_annotations(max_ball // 6 + 1))

    annotations.extend(_wicket_annotations(mi))

    if highlight_collapses:
        for collapse in mi.collapses:
            over = next((o for o in mi.over_states if o.innings_number == collapse.innings_number and o.over_number == collapse.start_over), None)
            annotations.append(
                Annotation(
                    x=over.cumulative_legal_balls - over.legal_balls if over else collapse.start_over * 6,
                    x_end=None, text=f"Collapse: {collapse.wickets_lost} wkts for {collapse.runs_added}", kind="collapse",
                )
            )

    if highlight_turning_points:
        for tp in mi.turning_points[:4]:  # cap to avoid overcrowding the chart
            annotations.append(Annotation(x=tp.start_over * 6, text=tp.kind.replace("_", " "), kind="turning_point"))

    return VisualizationSpec(
        spec_type="score_progression", title=f"{' vs '.join(mi.teams)} — Score Progression",
        subtitle=f"{mi.venue_display_name or mi.venue_id}, {mi.start_date}",
        x_label="Legal deliveries bowled", y_label="Cumulative runs",
        series=series, reference_lines=reference_lines, annotations=annotations,
        source={"match_id": mi.match_id},
    )


def _wicket_annotations(mi: MatchIntelligence) -> list[Annotation]:
    return [
        Annotation(
            x=over.cumulative_legal_balls, y=over.cumulative_runs,
            text=f"{over.wickets} wkt(s) — over {over.over_number}", kind="wicket",
        )
        for over in mi.over_states
        if over.wickets > 0
    ]


def build_collapse_highlight_spec(mi: MatchIntelligence) -> VisualizationSpec:
    """The score-progression chart with detected collapses highlighted -- a standalone
    entry point for callers that specifically asked "show the collapse," per this
    phase's suggestion to prefer highlighting on the existing worm chart over a
    separate graphic."""
    if not mi.collapses:
        return unsupported_spec("collapse_highlight", "No collapse detected under the default criteria for this match.")
    return build_score_progression_spec(mi, highlight_collapses=True, highlight_turning_points=False)


# ---------------------------------------------------------------------------
# 2. Chase pressure chart.
# ---------------------------------------------------------------------------


def build_chase_pressure_spec(mi: MatchIntelligence) -> VisualizationSpec:
    """Current vs. required run rate (primary axis) with wickets remaining (secondary
    axis) -- two genuinely different scales kept on separate axes rather than forced
    onto one misleading one."""
    if not mi.chase_pressure:
        return unsupported_spec("chase_pressure", "This match had no run chase (no second-innings target).")

    crr_points, rrr_points, wkts_points, runs_req_points = [], [], [], []
    for p in mi.chase_pressure:
        meta = {"score": p.score, "runs_required": p.runs_required, "wickets_remaining": p.wickets_remaining}
        crr_points.append(SeriesPoint(x=p.over_number, y=p.current_run_rate, meta=meta))
        rrr_points.append(SeriesPoint(x=p.over_number, y=p.required_run_rate, meta=meta))
        wkts_points.append(SeriesPoint(x=p.over_number, y=p.wickets_remaining, meta=meta))
        runs_req_points.append(SeriesPoint(x=p.over_number, y=p.runs_required, meta=meta))

    return VisualizationSpec(
        spec_type="chase_pressure", title=f"Chase Pressure — {mi.chase_pressure[0].target} to win",
        subtitle=f"{mi.venue_display_name or mi.venue_id}, {mi.start_date}",
        x_label="Over", y_label="Run rate", y2_label="Wickets remaining",
        series=[
            DataSeries(kind="line", name="Current run rate", points=crr_points, axis="y"),
            DataSeries(kind="line", name="Required run rate", points=rrr_points, axis="y"),
            DataSeries(kind="bar", name="Wickets remaining", points=wkts_points, axis="y2"),
        ],
        annotations=_phase_boundary_annotations(mi.chase_pressure[-1].over_number + 1),
        source={"match_id": mi.match_id, "innings_number": mi.chase_pressure[0].innings_number},
    )


# ---------------------------------------------------------------------------
# 3. Over-by-over runs chart.
# ---------------------------------------------------------------------------


def build_over_by_over_runs_spec(mi: MatchIntelligence, innings_number: int | None = None) -> VisualizationSpec:
    overs = [o for o in mi.over_states if innings_number is None or o.innings_number == innings_number]
    if not overs:
        return unsupported_spec("over_by_over_runs", "No over data reconstructed for this match/innings.")
    overs.sort(key=lambda o: (o.innings_number, o.over_number))

    series = []
    for inn in sorted({o.innings_number for o in overs}):
        rows = [o for o in overs if o.innings_number == inn]
        points = [
            SeriesPoint(x=o.over_number, y=o.runs, meta={"wickets": o.wickets, "boundaries": o.boundaries, "dot_balls": o.dot_balls})
            for o in rows
        ]
        series.append(DataSeries(kind="bar", name=_innings_label(mi, inn), points=points))

    annotations = [
        Annotation(x=o.over_number, y=o.runs, text=f"{o.wickets} wkt(s)", kind="wicket")
        for o in overs if o.wickets > 0
    ]
    annotations.extend(_phase_boundary_annotations(max(o.over_number for o in overs) + 1))

    return VisualizationSpec(
        spec_type="over_by_over_runs", title="Over-by-over Runs", x_label="Over", y_label="Runs",
        series=series, annotations=annotations, source={"match_id": mi.match_id},
    )


# ---------------------------------------------------------------------------
# 4. Partnership chart.
# ---------------------------------------------------------------------------


def build_partnerships_spec(mi: MatchIntelligence, innings_number: int | None = None) -> VisualizationSpec:
    partnerships: list[Partnership] = [
        p for p in mi.partnerships if innings_number is None or p.innings_number == innings_number
    ]
    if not partnerships:
        return unsupported_spec("partnerships", "No partnerships reconstructed for this match/innings.")

    points = [
        SeriesPoint(
            x=p.runs, y=f"{p.batter_a_display_name} & {p.batter_b_display_name} (inn {p.innings_number})",
            label=f"{p.runs} runs ({p.legal_balls} balls)",
            meta={
                "start_over": p.start_over, "end_over": p.end_over, "start_score": p.start_score, "end_score": p.end_score,
                "ended_by": p.dismissed_player_display_name, "dismissal_kind": p.dismissal_kind,
                "unbeaten": not p.ended_by_dismissal,
            },
        )
        for p in sorted(partnerships, key=lambda p: -p.runs)
    ]
    return VisualizationSpec(
        spec_type="partnerships", title="Partnerships", x_label="Runs", y_label="Pair",
        series=[DataSeries(kind="bar", name="Partnership runs", points=points, orientation="h")],
        category_labels=[str(pt.y) for pt in points],
        source={"match_id": mi.match_id},
    )


# ---------------------------------------------------------------------------
# 5. Phase comparison chart.
# ---------------------------------------------------------------------------


def build_phase_comparison_spec(
    title: str, phase_runs: dict[str, int], phase_run_rate: dict[str, float | None] | None = None
) -> VisualizationSpec:
    """Generic phase (powerplay/middle/death) comparison -- runs on the primary axis,
    run rate on a secondary axis when given (kept separate: runs and run-rate are not
    the same scale)."""
    phases = ["powerplay", "middle", "death"]
    series = [
        DataSeries(
            kind="bar", name="Runs", axis="y",
            points=[SeriesPoint(x=p, y=phase_runs.get(p, 0)) for p in phases],
        )
    ]
    if phase_run_rate:
        series.append(
            DataSeries(
                kind="line", name="Run rate", axis="y2",
                points=[SeriesPoint(x=p, y=phase_run_rate.get(p)) for p in phases],
            )
        )
    return VisualizationSpec(
        spec_type="phase_comparison", title=title, x_label="Phase", y_label="Runs",
        y2_label="Run rate" if phase_run_rate else None, series=series, category_labels=phases,
    )


# ---------------------------------------------------------------------------
# 6. Player comparison chart (Phase 4 comparisons).
# ---------------------------------------------------------------------------


def build_player_comparison_spec(stats: list[BattingStats] | list[BowlingStats]) -> VisualizationSpec:
    if not stats:
        return unsupported_spec("player_comparison", "No players to compare.")
    is_batting = isinstance(stats[0], BattingStats)
    metrics = ["runs", "average", "strike_rate"] if is_batting else ["wickets", "economy", "average"]

    series = []
    for metric in metrics:
        points = [
            SeriesPoint(x=s.display_name, y=getattr(s, metric), meta={"meets_qualification": s.meets_qualification})
            for s in stats
        ]
        series.append(DataSeries(kind="bar", name=metric.replace("_", " "), points=points))

    return VisualizationSpec(
        spec_type="player_comparison", title="Player Comparison", x_label="Player", y_label="Value",
        series=series, category_labels=[s.display_name for s in stats],
        source={"sample_sizes": {s.display_name: (s.balls_faced if is_batting else s.legal_balls) for s in stats}},
    )


# ---------------------------------------------------------------------------
# 7. Matchup chart.
# ---------------------------------------------------------------------------

_MATCHUP_MIN_SAMPLE_BALLS = 12
"""Below this many balls, the matchup chart is still produced but flagged
`supported=False` is NOT used (a small sample is still real evidence) -- instead the
sample size is surfaced prominently in `source`/`subtitle` per this phase's explicit
"do not create a chart for tiny samples without clearly showing sample size" rule."""


def build_matchup_spec(matchup: Matchup) -> VisualizationSpec:
    if matchup.balls == 0:
        return unsupported_spec("matchup", f"{matchup.batter_display_name} and {matchup.bowler_display_name} have never faced each other under these filters.")

    metrics = {
        "runs": matchup.runs, "balls": matchup.balls, "dismissals": matchup.dismissals,
        "dot_balls": matchup.dot_balls, "fours": matchup.fours, "sixes": matchup.sixes,
    }
    points = [SeriesPoint(x=name, y=value) for name, value in metrics.items()]
    small_sample = matchup.balls < _MATCHUP_MIN_SAMPLE_BALLS
    return VisualizationSpec(
        spec_type="matchup", title=f"{matchup.batter_display_name} vs {matchup.bowler_display_name}",
        subtitle=f"Sample size: {matchup.balls} balls" + (" (small sample)" if small_sample else ""),
        x_label="Metric", y_label="Value",
        series=[DataSeries(kind="bar", name="Matchup", points=points)],
        source={"sample_size": matchup.balls, "small_sample": small_sample, "strike_rate": matchup.strike_rate},
    )


# ---------------------------------------------------------------------------
# 8. Leaderboard chart.
# ---------------------------------------------------------------------------


def build_leaderboard_spec(metric: str, rows: list[BattingStats] | list[BowlingStats]) -> VisualizationSpec:
    if not rows:
        return unsupported_spec("leaderboard", "No qualifying players for this leaderboard.")
    points = [
        SeriesPoint(
            x=getattr(r, metric), y=r.display_name, label=f"{getattr(r, metric)}",
            meta={"rank": i + 1, "meets_qualification": r.meets_qualification},
        )
        for i, r in enumerate(rows)
    ]
    return VisualizationSpec(
        spec_type="leaderboard", title=f"Leaderboard — {metric.replace('_', ' ').title()}",
        x_label=metric.replace("_", " ").title(), y_label="Player",
        series=[DataSeries(kind="bar", name=metric, points=points, orientation="h")],
        category_labels=[r.display_name for r in rows],
        source={"qualification_met": {r.display_name: r.meets_qualification for r in rows}},
    )


def build_dna_profile_spec(dnas: list) -> VisualizationSpec:
    """Phase 15: one or two players' DNA as PERCENTILES (0-100) on every dimension --
    a single common scale, so dimensions with different units (strike rate, % of
    balls, runs per over) can share one chart honestly. Only dimensions with a
    percentile for every player shown are plotted; the actual value is in the hover
    label. `dnas` are `dna.model.PlayerDNA` of the SAME role."""
    dnas = [d for d in dnas if d.eligible]
    if not dnas:
        return unsupported_spec("dna_profile", "No player here has enough balls for a DNA profile.")
    keys = [d.key for d in dnas[0].dimensions if all(_dim(x, d.key) is not None and _dim(x, d.key).percentile is not None for x in dnas)]
    labels = {d.key: d.label for d in dnas[0].dimensions}
    series = []
    for dna in dnas:
        points = []
        for key in keys:
            dim = _dim(dna, key)
            points.append(SeriesPoint(
                x=round(dim.percentile, 1), y=labels[key],
                label=f"{dna.display_name} — {dim.label}: {dim.value:.2f} {dim.unit} ({dim.percentile:.0f}th percentile)",
            ))
        series.append(DataSeries(kind="bar", name=dna.display_name, points=points, orientation="h"))
    noun = "batters" if dnas[0].role == "batting" else "bowlers"
    return VisualizationSpec(
        spec_type="dna_profile",
        title=f"{dnas[0].role.title()} DNA" + (f" — {dnas[0].display_name} vs {dnas[1].display_name}" if len(dnas) > 1 else f" — {dnas[0].display_name}"),
        subtitle=f"Percentile among {dnas[0].population_size} qualified {noun} (50 = median; a position, not a rating)",
        x_label="Percentile", y_label="",
        series=series, category_labels=[labels[k] for k in reversed(keys)],
        source={"role": dnas[0].role, "population_size": dnas[0].population_size, "samples": {d.display_name: d.sample for d in dnas}},
    )


def _dim(dna, key: str):
    return next((d for d in dna.dimensions if d.key == key), None)


def build_archetype_factor_spec(catalog) -> VisualizationSpec:
    """Phase 16: every archetype's factor scores (standard deviations from the
    qualified average -- one common scale), grouped by factor. `catalog` is a
    `dna.model.ArchetypeCatalog`."""
    if not catalog.archetypes:
        return unsupported_spec("archetype_factors", "No archetypes were discovered.")
    labels = [f.label for f in catalog.archetypes[0].factors]
    series = [
        DataSeries(kind="bar", name=a.name, points=[
            SeriesPoint(x=f.label, y=round(f.score, 2), label=f"{a.name} — {f.label}: {f.score:+.2f} sd ({a.size} players)")
            for f in a.factors
        ])
        for a in catalog.archetypes
    ]
    noun = "batters" if catalog.role == "batting" else "bowlers"
    return VisualizationSpec(
        spec_type="archetype_factors", title=f"{catalog.role.title()} archetypes — what defines each",
        subtitle=f"Factor score of each archetype's centre, in standard deviations from the average of {catalog.population_size} qualified {noun}",
        x_label="", y_label="Standard deviations from average", series=series, category_labels=labels,
        source={"role": catalog.role, "k": catalog.k, "silhouette_by_k": catalog.silhouette_by_k},
    )


def build_phase_profile_spec(dna) -> VisualizationSpec:
    """Phase 16: a player's phase strike rate (batting) or economy (bowling) beside
    the qualified median for that phase -- the same unit throughout. `dna` is a
    `dna.model.PlayerDNA`; a phase with too few balls is left out, never estimated."""
    metric = "strike_rate" if dna.role == "batting" else "economy"
    unit = "Strike rate (runs per 100 balls)" if dna.role == "batting" else "Economy (runs per over)"
    phases = [("powerplay", "Powerplay"), ("middle", "Middle overs"), ("death", "Death overs")]
    dims = [(label, _dim(dna, f"{p}_{metric}")) for p, label in phases]
    dims = [(label, d) for label, d in dims if d is not None and d.value is not None and d.population_median is not None]
    if not dna.eligible or not dims:
        return unsupported_spec("phase_profile", "Not enough balls in any phase to chart.")
    noun = "batters" if dna.role == "batting" else "bowlers"
    return VisualizationSpec(
        spec_type="phase_profile", title=f"{dna.display_name} by phase", x_label="Phase", y_label=unit,
        subtitle=f"Against the median of {dna.population_size} qualified {noun}",
        series=[
            DataSeries(kind="bar", name=dna.display_name, points=[
                SeriesPoint(x=label, y=round(d.value, 2), label=f"{dna.display_name} — {label}: {d.value:.2f} ({d.sample} balls)") for label, d in dims]),
            DataSeries(kind="bar", name=f"Qualified {noun}' median", points=[
                SeriesPoint(x=label, y=round(d.population_median, 2), label=f"Median — {label}: {d.population_median:.2f}") for label, d in dims]),
        ],
        category_labels=[label for label, _ in dims],
        source={"role": dna.role, "samples": {label: d.sample for label, d in dims}},
    )


# ---------------------------------------------------------------------------
# 9. Season trend chart.
# ---------------------------------------------------------------------------


def build_season_trend_spec(
    display_name: str, metric: str, by_season: dict[str, BattingStats] | dict[str, BowlingStats]
) -> VisualizationSpec:
    """Line chart of `metric` by season. Only seasons the player actually has data for
    are plotted -- a missing season is simply absent from the x-axis, never
    interpolated as a fake zero/estimated value (this phase's explicit rule)."""
    if not by_season:
        return unsupported_spec("season_trend", f"No season-by-season data available for {display_name}.")
    points = [
        SeriesPoint(x=season, y=getattr(stats, metric))
        for season, stats in by_season.items()
        if getattr(stats, metric) is not None
    ]
    return VisualizationSpec(
        spec_type="season_trend", title=f"{display_name} — {metric.replace('_', ' ').title()} by Season",
        x_label="Season", y_label=metric.replace("_", " ").title(),
        series=[DataSeries(kind="line", name=metric, points=points)],
        category_labels=list(by_season.keys()),
    )


# ---------------------------------------------------------------------------
# Phase 13: Universal Search proof charts.
# ---------------------------------------------------------------------------


def build_batter_progression_spec(
    title: str, series: list[tuple[int, int, float | None]], *, checkpoint_balls: int | None = None, subtitle: str | None = None,
) -> VisualizationSpec:
    """One batter's innings: cumulative runs (primary axis) and running strike rate
    (secondary axis) against balls faced -- `series` is exactly
    `search.temporal.batter_progression`'s output, nothing recomputed. A
    `checkpoint_balls` marker shows where a checkpoint condition was measured."""
    if not series:
        return unsupported_spec("batter_progression", "No deliveries faced by this batter in this innings.")
    by_ball: dict[int, tuple[int, float | None]] = {}
    for balls, runs, sr in series:
        if balls > 0:
            by_ball[balls] = (runs, sr)
    runs_points = [SeriesPoint(x=0, y=0)] + [SeriesPoint(x=b, y=r, meta={"strike_rate": round(sr, 1) if sr is not None else None}) for b, (r, sr) in sorted(by_ball.items())]
    sr_points = [SeriesPoint(x=b, y=round(sr, 1)) for b, (_r, sr) in sorted(by_ball.items()) if sr is not None]
    annotations = []
    if checkpoint_balls is not None:
        annotations.append(Annotation(x=checkpoint_balls, text=f"checkpoint: {checkpoint_balls} balls", kind="turning_point"))
    return VisualizationSpec(
        spec_type="batter_progression", title=title, subtitle=subtitle, x_label="Balls faced", y_label="Runs", y2_label="Strike rate",
        series=[
            DataSeries(kind="line", name="Runs", points=runs_points, axis="y"),
            DataSeries(kind="line", name="Strike rate", points=sr_points, axis="y2"),
        ],
        annotations=annotations,
    )


def build_threshold_bar_spec(
    title: str, metric_label: str, rows: list[tuple[str, float]], *, threshold: float | None = None, threshold_label: str | None = None,
) -> VisualizationSpec:
    """Horizontal bars of each matched item's measured value for the search's first
    condition, with the condition's threshold marked -- every bar is visibly on the
    right side of the line, which is what the search claims."""
    if not rows:
        return unsupported_spec("search_threshold", "No results to chart.")
    points = [SeriesPoint(x=value, y=label, label=f"{label}: {value}") for label, value in rows]
    annotations = [Annotation(x=threshold, text=threshold_label or f"threshold {threshold}", kind="target")] if threshold is not None else []
    return VisualizationSpec(
        spec_type="search_threshold", title=title, x_label=metric_label, y_label="",
        series=[DataSeries(kind="bar", name=metric_label, points=points, orientation="h")],
        category_labels=[label for label, _ in rows], annotations=annotations,
    )
