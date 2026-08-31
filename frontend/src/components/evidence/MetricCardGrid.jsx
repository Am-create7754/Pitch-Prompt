import './evidence.css'

function formatValue(v) {
  if (v === null || v === undefined) return '—'
  if (typeof v === 'number') return Number.isInteger(v) ? v : Math.round(v * 100) / 100
  return v
}

/** Renders `story.models.MetricCard`s as tables, never a mixed-scale bar chart
 * (see docs/DECISIONS.md "Phase 10: core metrics are shown as cards..." -- the same
 * reasoning applies verbatim in the browser). */
export default function MetricCardGrid({ cards }) {
  if (!cards?.length) return null
  return (
    <div className="metric-card-grid">
      {cards.map((card) => {
        const entities = Object.keys(card.entity_values)
        const metrics = entities.length ? Object.keys(card.entity_values[entities[0]]) : []
        return (
          <div className="metric-card" key={card.title}>
            <h4>{card.title}</h4>
            <table>
              <thead>
                <tr>
                  <th></th>
                  {entities.map((e) => (
                    <th key={e}>{e}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {metrics.map((metric) => (
                  <tr key={metric}>
                    <th>{metric}</th>
                    {entities.map((e) => (
                      <td key={e}>{formatValue(card.entity_values[e][metric])}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      })}
    </div>
  )
}
