import PlayerAvatar from '../player/PlayerAvatar'
import { formatStat, statLabel, statShortLabel } from '../../utils/statFormat'
import { ScopeChips } from './common'
import { PlayerLine } from './primitives'
import './dashboard.css'

const COLUMNS = ['dismissals', 'runs', 'balls', 'strike_rate']

/** Which side is fixed: a discovery ranks every opponent against ONE player, so the
 * id that is the same on every row is that player (backend field, not a guess). */
function fixedSide(rows) {
  const sameBatter = rows.every((r) => r.batter_id === rows[0].batter_id)
  return sameBatter
    ? { id: rows[0].batter_id, name: rows[0].batter_display_name, opponentKey: 'bowler', opponents: 'bowlers' }
    : { id: rows[0].bowler_id, name: rows[0].bowler_display_name, opponentKey: 'batter', opponents: 'batters' }
}

/** `matchup_discovery` -- one player's opponents, ranked exactly as the backend ordered
 * them (rank = position), in the leaderboard layout: top 3, then the rest. */
export default function MatchupListView({ rows, context }) {
  if (!rows.length) return null
  const fixed = fixedSide(rows)
  const metric = context?.metric || null
  const shown = metric && !COLUMNS.includes(metric) ? [metric, ...COLUMNS] : COLUMNS
  const hl = (f) => (f === metric ? 'sorted-col' : undefined)
  const opponent = (r) => ({ id: r[`${fixed.opponentKey}_id`], name: r[`${fixed.opponentKey}_display_name`] })

  return (
    <div className="dash leaderboard-view matchup-list-view">
      <section className="dash-card matchup-list-head">
        <PlayerAvatar playerId={fixed.id} name={fixed.name} size={56} />
        <div>
          <h3 className="cmp-name">{fixed.name}</h3>
          <p className="cmp-role">
            Against {fixed.opponents}
            {metric ? <> · ranked by <strong>{statLabel(metric)}</strong></> : null}
          </p>
        </div>
        <ScopeChips context={context} />
      </section>

      <ol className="podium" aria-label="Top 3">
        {rows.slice(0, 3).map((r, i) => {
          const o = opponent(r)
          return (
            <li className={`dash-card podium-card podium-${i + 1}`} key={o.id || i}>
              <span className="podium-rank">#{i + 1}</span>
              <PlayerAvatar playerId={o.id} name={o.name} size={i === 0 ? 72 : 56} />
              <span className="podium-name">{o.name}</span>
              <span className="podium-metric">{formatStat(r[metric || 'dismissals'], metric || 'dismissals')}</span>
              <span className="podium-metric-label">{statLabel(metric || 'dismissals')}</span>
            </li>
          )
        })}
      </ol>

      {rows.length > 3 && (
        <div className="dash-card dash-table-card">
          <table className="dash-table rank-table">
            <caption className="sr-only">Ranks 4 to {rows.length}</caption>
            <thead>
              <tr>
                <th scope="col" className="col-rank">#</th>
                <th scope="col" className="col-player">{fixed.opponentKey === 'bowler' ? 'Bowler' : 'Batter'}</th>
                {shown.map((f) => (
                  <th scope="col" key={f} className={['col-num', hl(f)].filter(Boolean).join(' ')} title={statLabel(f)}>
                    <span className="label-full">{statLabel(f)}</span>
                    <span className="label-short" aria-hidden="true">{statShortLabel(f)}</span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.slice(3).map((r, i) => {
                const o = opponent(r)
                return (
                  <tr key={o.id || i}>
                    <td className="col-rank">{i + 4}</td>
                    <td><PlayerLine playerId={o.id} name={o.name} /></td>
                    {shown.map((f) => (
                      <td key={f} className={hl(f)}>{formatStat(r[f], f)}</td>
                    ))}
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
      <p className="dash-footnote">Each row is {fixed.name}&apos;s head-to-head record against that player; balls = sample size.</p>
    </div>
  )
}
