import { useState } from 'react'
import PlayerAvatar from '../player/PlayerAvatar'
import { formatStat, statLabel, statShortLabel, statTypeOf } from '../../utils/statFormat'
import { ScopeChips } from './common'
import './dashboard.css'

const PAGE_SIZE = 10
const EFFICIENCY = { batting: ['strike_rate', 'average'], bowling: ['economy', 'average', 'strike_rate'] }
const DEFAULT_CORE = { batting: 'runs', bowling: 'wickets' }
const DEFAULT_EFFICIENCY = { batting: 'strike_rate', bowling: 'economy' }

/** Which fields fill the "core" and "efficiency" columns: the ranking metric takes
 * whichever column it belongs to, so the column being sorted on is always shown. */
function columnsFor(statType, metric) {
  const isEfficiency = EFFICIENCY[statType].includes(metric)
  return {
    core: metric && !isEfficiency ? metric : DEFAULT_CORE[statType],
    efficiency: metric && isEfficiency ? metric : DEFAULT_EFFICIENCY[statType],
  }
}

/** Full header on wide screens, abbreviation on phones; the full text is always the
 * accessible name and the tooltip. */
function HeaderLabel({ full, short }) {
  return (
    <span title={full}>
      <span className="label-full">{full}</span>
      <span className="label-short" aria-hidden="true">{short}</span>
    </span>
  )
}

const MEDAL = ['gold', 'silver', 'bronze']
const SAMPLE = { batting: ['balls_faced', 'balls faced'], bowling: ['legal_balls', 'balls bowled'] }

/** Intent C -- a ranked list exactly as the backend ordered it (rank = position): the
 * top three on a podium, everyone else as ranked rows whose ranking value carries an
 * inline bar on one shared scale (0 to the largest value shown), so gaps read at a
 * glance. Bars only position values the backend computed. */
export default function LeaderboardView({ rows, context }) {
  const statType = statTypeOf(rows[0], context)
  const metric = context?.metric || null
  const { core, efficiency } = columnsFor(statType, metric)
  const inningsField = statType === 'bowling' ? 'innings_bowled' : 'innings'
  const podium = rows.slice(0, 3)
  const rest = rows.slice(3)
  const [page, setPage] = useState(0)
  const pages = Math.max(1, Math.ceil(rest.length / PAGE_SIZE))
  const visible = rest.slice(page * PAGE_SIZE, page * PAGE_SIZE + PAGE_SIZE)
  const sortedBy = metric ? statLabel(metric, statType) : null
  const hl = (field) => (field === metric ? 'sorted-col' : undefined)
  const cls = (...names) => names.filter(Boolean).join(' ')
  const rankField = metric || core
  const scaleMax = Math.max(...rows.map((r) => Number(r[rankField]) || 0), 1)
  const [sampleField, sampleWords] = SAMPLE[statType] || SAMPLE.batting
  const valueCell = (row, field) => {
    if (field !== rankField) return formatStat(row[field], field)
    const v = Number(row[field]) || 0
    return (
      <span className="rank-value">
        <span className="rank-bar" aria-hidden="true"><i style={{ width: `${Math.max(2, (v / scaleMax) * 100)}%` }} /></span>
        <b>{formatStat(row[field], field)}</b>
      </span>
    )
  }

  return (
    <div className="dash leaderboard-view">
      <div className="leaderboard-head">
        {sortedBy && <span className="sorted-by">Ranked by <strong>{sortedBy}</strong></span>}
        <ScopeChips context={context} />
      </div>

      <ol className="podium" aria-label="Top 3">
        {podium.map((row, i) => (
          <li className={`dash-card podium-card podium-${i + 1} medal-${MEDAL[i]}`} key={row.player_id || i}>
            <span className="podium-numeral" aria-hidden="true">{i + 1}</span>
            <span className="podium-rank">#{i + 1}</span>
            <span className="podium-portrait">
              <PlayerAvatar playerId={row.player_id} name={row.display_name} size={i === 0 ? 108 : 84} />
            </span>
            <span className="podium-name">{row.display_name}</span>
            <span className="podium-metric">{formatStat(row[rankField], rankField)}</span>
            <span className="podium-metric-label">{statLabel(rankField, statType)}</span>
            <span className="podium-sub">
              {formatStat(row.matches, 'matches')} matches · {formatStat(row[sampleField], sampleField)} {sampleWords}
            </span>
            {row.meets_qualification === false && <span className="badge badge-unqualified">below qualification</span>}
          </li>
        ))}
      </ol>

      {rest.length > 0 && (
        <div className="dash-card dash-table-card">
          <table className="dash-table rank-table">
            <caption className="sr-only">Ranks 4 to {rows.length}</caption>
            <thead>
              <tr>
                <th scope="col" className="col-rank"><HeaderLabel full="Rank" short="#" /></th>
                <th scope="col" className="col-player">Player</th>
                <th scope="col" className={cls('col-mi', hl('matches'))}><HeaderLabel full="Matches / Innings" short="M/I" /></th>
                <th scope="col" className={cls('col-num', hl(core))}><HeaderLabel full={statLabel(core, statType)} short={statShortLabel(core)} /></th>
                <th scope="col" className={cls('col-num', hl(efficiency))}><HeaderLabel full={statLabel(efficiency, statType)} short={statShortLabel(efficiency)} /></th>
              </tr>
            </thead>
            <tbody>
              {visible.map((row, i) => {
                const rank = 4 + page * PAGE_SIZE + i
                return (
                  <tr key={row.player_id || rank}>
                    <td className="col-rank">{rank}</td>
                    <td>
                      <span className="player-cell">
                        <PlayerAvatar playerId={row.player_id} name={row.display_name} size={28} />
                        <span className="player-cell-name">{row.display_name}</span>
                      </span>
                    </td>
                    <td className={hl('matches')}>{formatStat(row.matches, 'matches')} / {formatStat(row[inningsField], inningsField)}</td>
                    <td className={hl(core)}>{valueCell(row, core)}</td>
                    <td className={hl(efficiency)}>{valueCell(row, efficiency)}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
          {pages > 1 && (
            <nav className="pager" aria-label="Leaderboard pages">
              <button type="button" className="btn-secondary" disabled={page === 0} onClick={() => setPage((p) => p - 1)}>Previous</button>
              <span>Page {page + 1} of {pages}</span>
              <button type="button" className="btn-secondary" disabled={page >= pages - 1} onClick={() => setPage((p) => p + 1)}>Next</button>
            </nav>
          )}
        </div>
      )}

    </div>
  )
}
