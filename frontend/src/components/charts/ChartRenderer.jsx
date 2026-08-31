import { Suspense, lazy, useEffect, useState } from 'react'
import { specToPlotly } from './specToPlotly'
import './chart-renderer.css'

// Plotly.js is a large dependency (~1.3MB gzipped) -- lazy-loaded so it's only
// fetched once a chart actually needs to render, not in the app's initial bundle
// (Vite's own build warned about this; see docs/DECISIONS.md "Phase 11").
const Plot = lazy(() => import('react-plotly.js'))

function useTheme() {
  const [theme, setTheme] = useState(() =>
    window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
  )
  useEffect(() => {
    const mql = window.matchMedia('(prefers-color-scheme: dark)')
    const handler = (e) => setTheme(e.matches ? 'dark' : 'light')
    mql.addEventListener('change', handler)
    return () => mql.removeEventListener('change', handler)
  }, [])
  return theme
}

/**
 * Renders one backend `VisualizationSpec` via Plotly.js (Phase 11 requirement 25-26:
 * reuse Phase 8 chart data, support hover/zoom/legend-toggle natively). Never
 * recomputes a value -- `spec` is exactly what the API returned.
 *
 * Also renders an accessible plain-text summary alongside the chart (requirement 34:
 * "charts accompanied by textual/metric representation... do not make meaning depend
 * only on color").
 */
export default function ChartRenderer({ spec, title, id, highlightRange }) {
  const theme = useTheme()
  if (!spec) return null

  const plotly = specToPlotly(spec, { theme })
  if (plotly && highlightRange) {
    // Cross-linked evidence highlight (Phase 11 requirement 27): a temporary band
    // over [start, end] on the x-axis, added on top of the spec's own
    // shapes/annotations -- never replaces them, never recalculates chart data.
    plotly.layout = {
      ...plotly.layout,
      shapes: [
        ...(plotly.layout.shapes || []),
        {
          type: 'rect', xref: 'x', x0: highlightRange[0], x1: highlightRange[1], yref: 'paper', y0: 0, y1: 1,
          fillcolor: '#2454ff', opacity: 0.14, line: { width: 1, color: '#2454ff', dash: 'dot' },
        },
      ],
    }
  }
  if (!plotly) {
    return (
      <div className="chart-card chart-unsupported" id={id}>
        <p className="chart-unsupported-text">{spec.unsupported_reason || 'This visualization is not supported for the current data.'}</p>
      </div>
    )
  }

  // A horizontal-bar leaderboard grows one row per entry -- a fixed 360px squashes
  // a top-10+ ranking (caught by visually inspecting a real leaderboard chart).
  const rowCount = Math.max(...(spec.series || []).map((s) => s.points.length), 0)
  const isHorizontalBar = (spec.series || []).some((s) => s.orientation === 'h')
  const height = isHorizontalBar ? Math.max(360, 40 * rowCount + 100) : 360

  return (
    <figure className="chart-card" id={id} aria-label={title || spec.title}>
      <Suspense fallback={<div className="chart-loading-placeholder" style={{ height: `${height}px` }} />}>
        <Plot
          data={plotly.data}
          layout={plotly.layout}
          config={{ displaylogo: false, responsive: true, modeBarButtonsToRemove: ['lasso2d', 'select2d'] }}
          useResizeHandler
          style={{ width: '100%', height: `${height}px` }}
        />
      </Suspense>
      <figcaption className="sr-only">
        {spec.title}
        {spec.subtitle ? ` — ${spec.subtitle}` : ''}. {(spec.series || []).map((s) => `${s.name}: ${s.points.length} points`).join('; ')}
      </figcaption>
    </figure>
  )
}
