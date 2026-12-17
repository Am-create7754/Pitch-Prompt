import { formatStat, statLabel } from '../../utils/statFormat'
import { formatDate, labelFor, useMetaLabels } from '../../utils/metaLabels'
import { formatSeason } from '../../utils/seasons'
import { DashCharts, ScopeChips } from './common'
import { EmptyResult, MatchLink, PlayerLine, StatTile, TeamPill } from './primitives'
import './dashboard.css'

/** Fields that are plumbing, not facts for a reader. */
function hidden(key) {
  return key.endsWith('_reason') || key.endsWith('_note') || (key.endsWith('_id') && !/team_id$|venue_id$|match_id$/.test(key)) || key === 'sample_size'
}

/** One value, presented by what its field IS: a team id as a team pill, a venue id by
 * its name, a season by its IPL year, a date readably -- everything else via
 * `formatStat`. */
function Value({ field, value, labels }) {
  if (/team_id$/.test(field)) return <TeamPill teamId={value} labels={labels.teams} />
  if (field === 'venue_id') return labelFor(value, labels.venues)
  if (field === 'match_id') return <MatchLink matchId={value} />
  if (field === 'season_raw') return formatSeason(value, labels.seasons)
  if (field === 'start_date') return formatDate(value)
  if (Array.isArray(value)) return value.length ? value.map((v) => formatStat(v)).join(', ') : '—'
  if (value && typeof value === 'object') return '—'
  return formatStat(value, field)
}

function nameOf(row) {
  return row.display_name || row.batter_display_name || row.bowler_display_name || null
}

/**
 * The fallback for any structured result without a dedicated view: an object becomes
 * a card of labelled stat tiles, a list becomes a labelled table. Never a raw
 * key=value dump -- every field gets a human label and a typed presentation.
 */
export default function DataView({ result, context, visualizations }) {
  const labels = useMetaLabels()
  const rows = Array.isArray(result) ? result.filter((r) => r && typeof r === 'object') : null

  if (rows && rows.length === 0) {
    return <div className="dash"><EmptyResult /></div>
  }

  if (!rows) {
    const keys = Object.keys(result).filter((k) => !hidden(k) && k !== 'display_name' && result[k] !== null)
    return (
      <div className="dash data-view">
        <ScopeChips context={context} />
        {nameOf(result) && (
          <section className="dash-card">
            <PlayerLine playerId={result.player_id} name={nameOf(result)} size={48} />
          </section>
        )}
        <section className="dash-card">
          <div className="stat-tiles">
            {keys.map((k) => (
              <StatTile key={k} label={statLabel(k)} value={<Value field={k} value={result[k]} labels={labels} />} />
            ))}
          </div>
        </section>
        <DashCharts visualizations={visualizations} />
      </div>
    )
  }

  const keys = [...new Set(rows.flatMap((r) => Object.keys(r)))].filter((k) => !hidden(k) && k !== 'display_name')
  const hasName = rows.some(nameOf)
  return (
    <div className="dash data-view">
      <ScopeChips context={context} />
      <div className="dash-card dash-table-card scroll-x">
        <table className="dash-table data-table">
          <thead>
            <tr>
              <th scope="col" className="col-rank">#</th>
              {hasName && <th scope="col">Player</th>}
              {keys.map((k) => (
                <th scope="col" key={k}>{statLabel(k)}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i}>
                <td className="col-rank">{i + 1}</td>
                {hasName && <td><PlayerLine playerId={r.player_id} name={nameOf(r)} /></td>}
                {keys.map((k) => (
                  <td key={k}><Value field={k} value={r[k]} labels={labels} /></td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <DashCharts visualizations={visualizations} />
    </div>
  )
}
