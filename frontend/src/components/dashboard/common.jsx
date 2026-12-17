/** Small components shared by the dashboard views. */
import ChartRenderer from '../charts/ChartRenderer'
import { formatSeason, relabelSeasonAxis, useSeasonLabels } from '../../utils/seasons'

const PHASE_LABEL = { powerplay: 'Powerplay', middle: 'Middle overs', death: 'Death overs' }

/** The scope the backend actually applied (season / phase) -- shown so a number is
 * never read as career-wide when it isn't. Renders nothing for an unscoped result. */
export function ScopeChips({ context }) {
  const seasonLabels = useSeasonLabels()
  const chips = []
  if (context?.season) chips.push(`Season ${formatSeason(context.season, seasonLabels)}`)
  if (context?.phase) chips.push(PHASE_LABEL[context.phase] || context.phase)
  if (!chips.length) return null
  return (
    <div className="scope-chips" aria-label="Scope">
      {chips.map((c) => (
        <span className="scope-chip" key={c}>{c}</span>
      ))}
    </div>
  )
}

/** The charts the backend already built for this answer -- nothing is plotted that
 * the API didn't send. Season keys on an x-axis are shown by their IPL year. */
export function DashCharts({ visualizations, order, captions }) {
  const seasonLabels = useSeasonLabels()
  const keys = order ? order.filter((k) => visualizations?.[k]) : Object.keys(visualizations || {})
  if (!keys.length) return null
  return (
    <div className="dash-charts">
      {keys.map((key) => {
        const spec = relabelSeasonAxis(visualizations[key], seasonLabels)
        return (
          <div className="dash-card dash-chart" key={key}>
            {captions?.[key] && <p className="chart-caption">{captions[key]}</p>}
            <ChartRenderer spec={spec} title={captions?.[key] ? `${spec?.title} (${captions[key]})` : spec?.title} theme="dark" />
          </div>
        )
      })}
    </div>
  )
}
