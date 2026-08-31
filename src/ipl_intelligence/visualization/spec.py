"""The provider-independent visualization contract. A `VisualizationSpec` describes
WHAT to chart -- series, axes, annotations, evidence metadata -- never HOW to render
it with a specific library. `plotly_renderer.py` is the one renderer implemented in
this phase; a future React frontend renders the exact same JSON-serializable spec with
a JavaScript chart library, not a re-derivation of the analytical contract (this
phase's explicit requirement 13).
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class SeriesPoint(BaseModel):
    """One data point. `x`/`y` are chart-library-neutral (a plain number or string --
    e.g. an over number, or a category label for a bar chart)."""

    x: float | int | str
    y: float | int | str | None = None
    """A string `y` is used for a horizontal bar chart's categorical axis (e.g. a
    leaderboard/partnership row label) -- otherwise numeric."""
    label: str | None = None
    """Optional hover/display label distinct from the raw value (e.g. "V Kohli")."""
    meta: dict = Field(default_factory=dict)
    """Extra evidence for hover text -- e.g. {"batter": "...", "bowler": "...",
    "event": "wicket"} for a score-progression point. Never used to compute anything;
    purely descriptive passthrough of already-known facts."""


class DataSeries(BaseModel):
    kind: str
    """"line" | "bar" | "scatter" | "area" -- chart-type-neutral; the renderer maps
    this to the concrete Plotly trace type."""
    name: str
    points: list[SeriesPoint]
    axis: str = "y"
    """"y" or "y2" -- which axis this series plots against, for a dual-axis chart
    (e.g. run rate on y, wickets on y2). See `builders.py`'s dual-axis charts for why
    incompatible scales are kept on separate axes rather than one misleading one."""
    color: str | None = None
    orientation: str | None = None
    """"h" for a horizontal bar series (leaderboards), otherwise unset (vertical)."""


class ReferenceLine(BaseModel):
    """A single reference value drawn across the chart -- e.g. a chase target line, or
    a qualification threshold."""

    axis: str = "y"
    value: float
    label: str


class Annotation(BaseModel):
    """One highlighted point/region -- a wicket marker, a phase boundary, a detected
    collapse/turning-point highlight. `kind` groups related annotations for styling
    (e.g. all "wicket" annotations render the same way) without hardcoding Plotly
    marker properties into the contract itself."""

    x: float | int | str
    y: float | int | None = None
    x_end: float | int | str | None = None
    """Set for a REGION annotation (e.g. a collapse span) rather than a point."""
    text: str
    kind: str = "note"
    """"wicket" | "phase_boundary" | "collapse" | "turning_point" | "target" | "note\""""


class VisualizationSpec(BaseModel):
    """The complete, renderer-independent description of one chart."""

    spec_type: str
    """"score_progression" | "chase_pressure" | "over_by_over_runs" | "partnerships" |
    "phase_comparison" | "player_comparison" | "matchup" | "leaderboard" |
    "season_trend" | "collapse_highlight" | "unsupported"."""
    title: str
    subtitle: str | None = None
    x_label: str = ""
    y_label: str = ""
    y2_label: str | None = None
    """Set only for a dual-axis chart (see `DataSeries.axis`)."""

    series: list[DataSeries] = Field(default_factory=list)
    reference_lines: list[ReferenceLine] = Field(default_factory=list)
    annotations: list[Annotation] = Field(default_factory=list)
    category_labels: list[str] | None = None
    """For a categorical-x chart (bar/leaderboard) -- the ordered category axis."""

    source: dict = Field(default_factory=dict)
    """Evidence/provenance metadata -- e.g. {"match_id": "...", "sample_size": 69,
    "qualification_met": True} -- so a caller (or a future frontend) can show "based
    on 37 matchup balls" without re-deriving it (this phase's requirement 13)."""
    interaction: dict = Field(default_factory=dict)
    """Optional hover/interaction hints (e.g. {"hover_fields": ["over", "score",
    "batter"]}) -- advisory only, the renderer is free to ignore unrecognized keys."""

    supported: bool = True
    unsupported_reason: str | None = None
    """Set (with `supported=False`) instead of fabricating a chart the dataset can't
    honestly support -- e.g. a wagon wheel, which needs shot-direction coordinates
    Cricsheet does not provide (this phase's permanent, non-negotiable rule; see
    CLAUDE.md and docs/AI_BOUNDARIES.md)."""


def unsupported_spec(spec_type: str, reason: str) -> VisualizationSpec:
    """The one, explicit way to represent "this visualization cannot be honestly
    produced from the current dataset" -- never silently return an empty chart or a
    chart built from invented/estimated dimensions."""
    return VisualizationSpec(spec_type=spec_type, title=spec_type.replace("_", " ").title(), supported=False, unsupported_reason=reason)
