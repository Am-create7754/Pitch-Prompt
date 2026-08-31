import ChartRenderer from '../charts/ChartRenderer'
import './structured.css'

const HIDDEN_KEYS = new Set(['player_id', 'batter_id', 'bowler_id', 'team_id', '_undefined_reason'])

function formatKey(k) {
  return k.replace(/_/g, ' ')
}

function formatValue(v) {
  if (v === null || v === undefined) return '—'
  if (typeof v === 'number') return Number.isInteger(v) ? v : Math.round(v * 100) / 100
  if (Array.isArray(v)) return v.join(', ')
  return String(v)
}

function RowTable({ row }) {
  const entries = Object.entries(row).filter(([k, v]) => !HIDDEN_KEYS.has(k) && !k.endsWith('_reason') && v !== null)
  return (
    <table className="simple-result-table">
      <tbody>
        {entries.map(([k, v]) => (
          <tr key={k}>
            <th>{formatKey(k)}</th>
            <td>{formatValue(v)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

/** Renders a plain Phase 5/6 structured result (a single stat lookup, matchup, or
 * comparison list) -- generic by design, since the shape varies by `QueryIntent`
 * and the backend already validated it; this never invents a field. */
export default function SimpleResultView({ result, visualizations }) {
  if (result === null || result === undefined) return null

  return (
    <div className="simple-result-view">
      {Array.isArray(result) ? (
        <div className="scroll-x">
          {result.length === 0 ? <p>No matching records were found — a proven result, not missing data.</p> : result.map((row, i) => <RowTable key={i} row={row} />)}
        </div>
      ) : (
        <RowTable row={result} />
      )}
      {visualizations &&
        Object.entries(visualizations).map(([ref, spec]) => <ChartRenderer key={ref} spec={spec} title={spec?.title} />)}
    </div>
  )
}
