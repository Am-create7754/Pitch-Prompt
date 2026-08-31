import './structured.css'

/** Phase 11 requirement 16: "WHERE A LEADS / WHERE B LEADS" -- built directly from
 * `DimensionResult.leader`, never inferred from prose. A dimension with no clear
 * leader (a tie, or undefined evidence) shows as such, never guessed. */
export default function DimensionLeadershipTable({ dimensions }) {
  const entities = [...new Set(dimensions.flatMap((d) => Object.keys(d.metric_values)))]

  return (
    <div className="leadership-table-wrap scroll-x">
      <table className="leadership-table">
        <thead>
          <tr>
            <th>Dimension</th>
            {entities.map((e) => (
              <th key={e}>{e}</th>
            ))}
            <th>Leader</th>
          </tr>
        </thead>
        <tbody>
          {dimensions.map((d) => (
            <tr key={d.dimension}>
              <td className="dim-name" title={d.definition}>
                {d.dimension.replace(/_/g, ' ')}
              </td>
              {entities.map((e) => (
                <td key={e} className={d.leader === e ? 'leading-value' : ''}>
                  {d.metric_values[e] === null || d.metric_values[e] === undefined ? '—' : Math.round(d.metric_values[e] * 100) / 100}
                </td>
              ))}
              <td>{d.leader ? <span className="leader-chip">{d.leader}</span> : <span className="no-leader-chip">no clear leader</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
