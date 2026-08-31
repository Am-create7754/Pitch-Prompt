"""Renders a provider-independent `VisualizationSpec` into a `plotly.graph_objects.
Figure`. This is the ONLY module that imports Plotly -- every other Phase 8 module
stays chart-library-neutral, so a future React frontend (or a different Python
renderer) can consume the same `VisualizationSpec` without touching this file.
"""

from __future__ import annotations

import plotly.graph_objects as go

from ipl_intelligence.visualization.spec import Annotation, DataSeries, VisualizationSpec

_ANNOTATION_COLORS = {
    "wicket": "#c0392b",
    "phase_boundary": "#95a5a6",
    "collapse": "#e67e22",
    "turning_point": "#8e44ad",
    "target": "#27ae60",
    "note": "#34495e",
}


def _trace_for_series(series: DataSeries) -> go.Scatter | go.Bar:
    xs = [p.x for p in series.points]
    ys = [p.y for p in series.points]
    hover = [
        p.label or (f"{p.x}: {p.y}" + (f" — {p.meta}" if p.meta else ""))
        for p in series.points
    ]
    yaxis = "y2" if series.axis == "y2" else "y"

    # `hovertext` (not `text`) so the detail string only appears on hover -- `text`
    # on a Bar/Scatter trace renders as an always-visible label, which clutters a
    # chart with more than a handful of points/bars.
    if series.kind == "bar":
        opacity = 0.35 if yaxis == "y2" else 1.0  # a y2 bar series (e.g. wickets remaining) sits behind y-axis lines
        if series.orientation == "h":
            # A horizontal-bar `DataSeries` already stores its numeric value in `x`
            # and its category label in `y` (see spec.SeriesPoint's docstring) --
            # Plotly's own `orientation="h"` convention is `x`=bar length (numeric),
            # `y`=category, so this maps straight across with NO swap.
            return go.Bar(x=xs, y=ys, orientation="h", name=series.name, hovertext=hover, hoverinfo="text", yaxis=yaxis, opacity=opacity)
        return go.Bar(x=xs, y=ys, name=series.name, hovertext=hover, hoverinfo="text", yaxis=yaxis, opacity=opacity)

    mode = "markers" if series.kind == "scatter" else "lines+markers"
    fill = "tozeroy" if series.kind == "area" else None
    return go.Scatter(x=xs, y=ys, mode=mode, name=series.name, hovertext=hover, hoverinfo="text", yaxis=yaxis, fill=fill)


def _apply_annotation(fig: go.Figure, annotation: Annotation) -> None:
    color = _ANNOTATION_COLORS.get(annotation.kind, _ANNOTATION_COLORS["note"])
    if annotation.x_end is not None:
        fig.add_vrect(x0=annotation.x, x1=annotation.x_end, fillcolor=color, opacity=0.15, line_width=0, annotation_text=annotation.text)
    elif annotation.kind == "phase_boundary":
        fig.add_vline(x=annotation.x, line_dash="dot", line_color=color, opacity=0.4)
    elif annotation.y is not None:
        fig.add_annotation(x=annotation.x, y=annotation.y, text=annotation.text, showarrow=True, arrowcolor=color, font={"color": color, "size": 10})
    else:
        # Rotated, small-font labels -- several of these can land close together on
        # the x-axis (e.g. a collapse overlapping several turning-point candidates),
        # and a vertical label avoids the horizontal text collision a normal
        # top-of-chart label would cause (this phase's "without overcrowding" rule).
        fig.add_vline(
            x=annotation.x, line_dash="dash", line_color=color, annotation_text=annotation.text,
            annotation_font_size=9, annotation_textangle=-90, annotation_position="top",
        )


def render(spec: VisualizationSpec) -> go.Figure:
    """Always returns a valid `Figure` -- an unsupported spec renders as a minimal,
    clearly-labeled placeholder rather than raising, so a caller doesn't need a
    separate error path just to display why nothing could be charted."""
    if not spec.supported:
        fig = go.Figure()
        fig.update_layout(
            title=spec.title,
            annotations=[{"text": spec.unsupported_reason or "Not supported.", "showarrow": False, "font": {"size": 14}}],
        )
        return fig

    fig = go.Figure()
    for series in spec.series:
        fig.add_trace(_trace_for_series(series))

    layout: dict = {"title": spec.title, "xaxis_title": spec.x_label, "yaxis_title": spec.y_label, "hovermode": "closest"}
    if spec.subtitle:
        layout["title"] = {"text": f"{spec.title}<br><sup>{spec.subtitle}</sup>"}
    if any(s.axis == "y2" for s in spec.series):
        layout["yaxis2"] = {"title": spec.y2_label or "", "overlaying": "y", "side": "right"}
    if spec.category_labels is not None:
        is_horizontal = any(s.orientation == "h" for s in spec.series)
        layout["yaxis" if is_horizontal else "xaxis"] = {"categoryorder": "array", "categoryarray": spec.category_labels}
    fig.update_layout(**layout)

    for line in spec.reference_lines:
        if line.axis == "y":
            fig.add_hline(y=line.value, line_dash="dash", line_color="#27ae60", annotation_text=line.label)

    for annotation in spec.annotations:
        _apply_annotation(fig, annotation)

    return fig


def write_html(spec: VisualizationSpec, path) -> None:
    render(spec).write_html(str(path), include_plotlyjs="cdn")


def write_static_image(spec: VisualizationSpec, path) -> bool:
    """Attempts PNG/SVG/PDF export via Kaleido -- returns False (never raises) if the
    optional `viz-static` extra / a local Chrome install isn't available, per this
    phase's explicit "do not let optional static-export dependencies block the
    implementation" rule."""
    try:
        render(spec).write_image(str(path))
        return True
    except Exception:
        return False
