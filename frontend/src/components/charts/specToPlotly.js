/**
 * Adapts a backend `VisualizationSpec` (see `ipl_intelligence.visualization.spec`)
 * into Plotly.js `data`/`layout` props. This is a faithful port of
 * `visualization/plotly_renderer.py`'s mapping (same annotation colors, same
 * horizontal-bar x/y convention, same y2-axis handling) -- Phase 11 requirement 25:
 * "do NOT rebuild cricket calculations inside React." Nothing here computes a
 * cricket statistic; it only re-expresses already-computed series/annotations in a
 * different chart library's prop shape.
 */

const ANNOTATION_COLORS = {
  wicket: '#c0392b',
  phase_boundary: '#95a5a6',
  collapse: '#e67e22',
  turning_point: '#8e44ad',
  target: '#27ae60',
  note: '#34495e',
}

function traceForSeries(series) {
  const xs = series.points.map((p) => p.x)
  const ys = series.points.map((p) => p.y)
  const hover = series.points.map(
    (p) => p.label || `${p.x}: ${p.y}` + (p.meta && Object.keys(p.meta).length ? ` — ${JSON.stringify(p.meta)}` : '')
  )
  const yaxis = series.axis === 'y2' ? 'y2' : 'y'

  if (series.kind === 'bar') {
    const opacity = yaxis === 'y2' ? 0.35 : 1.0
    if (series.orientation === 'h') {
      return { type: 'bar', x: xs, y: ys, orientation: 'h', name: series.name, hovertext: hover, hoverinfo: 'text', yaxis, opacity }
    }
    return { type: 'bar', x: xs, y: ys, name: series.name, hovertext: hover, hoverinfo: 'text', yaxis, opacity }
  }

  const mode = series.kind === 'scatter' ? 'markers' : 'lines+markers'
  const fill = series.kind === 'area' ? 'tozeroy' : undefined
  return { type: 'scatter', x: xs, y: ys, mode, name: series.name, hovertext: hover, hoverinfo: 'text', yaxis, fill }
}

function shapesAndAnnotationsFor(spec) {
  const shapes = []
  const annotations = []

  for (const line of spec.reference_lines || []) {
    if (line.axis === 'y') {
      shapes.push({ type: 'line', xref: 'paper', x0: 0, x1: 1, yref: 'y', y0: line.value, y1: line.value, line: { dash: 'dash', color: '#27ae60' } })
      annotations.push({ xref: 'paper', x: 1, y: line.value, text: line.label, showarrow: false, xanchor: 'left', font: { size: 10, color: '#27ae60' } })
    }
  }

  for (const a of spec.annotations || []) {
    const color = ANNOTATION_COLORS[a.kind] || ANNOTATION_COLORS.note
    if (a.x_end !== null && a.x_end !== undefined) {
      shapes.push({ type: 'rect', xref: 'x', x0: a.x, x1: a.x_end, yref: 'paper', y0: 0, y1: 1, fillcolor: color, opacity: 0.15, line: { width: 0 } })
      annotations.push({ xref: 'x', x: a.x, yref: 'paper', y: 1, text: a.text, showarrow: false, font: { size: 9, color }, yanchor: 'bottom' })
    } else if (a.kind === 'phase_boundary') {
      shapes.push({ type: 'line', xref: 'x', x0: a.x, x1: a.x, yref: 'paper', y0: 0, y1: 1, line: { dash: 'dot', color, width: 1 }, opacity: 0.4 })
    } else if (a.y !== null && a.y !== undefined) {
      annotations.push({ x: a.x, y: a.y, text: a.text, showarrow: true, arrowcolor: color, font: { color, size: 10 } })
    } else {
      shapes.push({ type: 'line', xref: 'x', x0: a.x, x1: a.x, yref: 'paper', y0: 0, y1: 1, line: { dash: 'dash', color, width: 1 } })
      annotations.push({ x: a.x, yref: 'paper', y: 1, text: a.text, showarrow: false, textangle: -90, font: { size: 9, color }, yanchor: 'bottom' })
    }
  }
  return { shapes, annotations }
}

/** @returns {{data: object[], layout: object} | null} `null` when the spec is
 * explicitly unsupported -- the caller renders `spec.unsupported_reason` as text
 * instead of an empty chart (this phase's requirement 50: never invent a chart the
 * dataset can't honestly support). */
export function specToPlotly(spec, { theme = 'light' } = {}) {
  if (!spec || !spec.supported) return null

  const data = (spec.series || []).map(traceForSeries)
  const { shapes, annotations } = shapesAndAnnotationsFor(spec)

  const fontColor = theme === 'dark' ? '#eef0f3' : '#14161a'
  const gridColor = theme === 'dark' ? '#262b34' : '#e2e4e9'

  const layout = {
    title: spec.subtitle ? { text: `${spec.title}<br><sup>${spec.subtitle}</sup>` } : { text: spec.title },
    // `automargin` expands the axis to fit its tick labels -- without it, a
    // horizontal bar chart's player-name category labels (the y-axis here) get
    // silently truncated by the fixed left margin below (caught by visually
    // inspecting the real leaderboard chart -- see docs/DECISIONS.md "Phase 11").
    xaxis: { title: { text: spec.x_label }, gridcolor: gridColor, zerolinecolor: gridColor, automargin: true },
    yaxis: { title: { text: spec.y_label }, gridcolor: gridColor, zerolinecolor: gridColor, automargin: true },
    hovermode: 'closest',
    paper_bgcolor: 'transparent',
    plot_bgcolor: 'transparent',
    font: { color: fontColor, family: 'Inter, system-ui, sans-serif', size: 12 },
    margin: { t: 48, r: 24, b: 44, l: 56 },
    shapes,
    annotations,
    legend: { orientation: 'h', y: -0.2 },
    autosize: true,
  }
  if (data.some((s) => s.yaxis === 'y2')) {
    layout.yaxis2 = { title: { text: spec.y2_label || '' }, overlaying: 'y', side: 'right', gridcolor: gridColor }
  }
  if (spec.category_labels) {
    const isHorizontal = data.some((s) => s.orientation === 'h')
    const axisKey = isHorizontal ? 'yaxis' : 'xaxis'
    layout[axisKey] = { ...layout[axisKey], categoryorder: 'array', categoryarray: spec.category_labels }
  }

  return { data, layout }
}
