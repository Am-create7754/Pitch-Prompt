import PlayerAvatar from '../player/PlayerAvatar'
import { QualificationBadge } from '../evidence/Badges'
import { formatDelta, formatHighScore, formatStat, statLabel, statTypeOf } from '../../utils/statFormat'
import { DashCharts, ScopeChips } from './common'
import './dashboard.css'

const BATTING_ROWS = ['matches', 'innings', 'not_outs', 'runs', 'balls_faced', 'highest_score', 'average', 'strike_rate',
  'fours', 'sixes', 'thirties_plus', 'fifties', 'hundreds', 'dot_ball_percentage']
const BOWLING_ROWS = ['matches', 'innings_bowled', 'overs_display', 'legal_balls', 'wickets', 'runs_conceded', 'economy',
  'average', 'strike_rate', 'best_bowling_figures_display', 'dot_ball_percentage', 'fours_conceded', 'sixes_conceded']

const BATTING_BADGES = ['matches', 'innings', 'runs', 'average']
const BOWLING_BADGES = ['matches', 'innings_bowled', 'wickets', 'economy']

function cell(row, field) {
  return field === 'highest_score' ? formatHighScore(row) : formatStat(row[field], field)
}

function PlayerCard({ row, statType }) {
  const badges = statType === 'bowling' ? BOWLING_BADGES : BATTING_BADGES
  return (
    <article className="dash-card cmp-card" aria-label={row.display_name}>
      <PlayerAvatar playerId={row.player_id} name={row.display_name} size={72} />
      <h3 className="cmp-name">{row.display_name}</h3>
      <p className="cmp-role">{statType === 'bowling' ? 'Bowling record' : 'Batting record'}</p>
      <QualificationBadge qualified={row.meets_qualification} />
      <div className="headline-badges">
        {badges.map((f) => (
          <div className="headline-badge" key={f}>
            <span className="headline-value">{formatStat(row[f], f)}</span>
            <span className="headline-label">{statLabel(f, statType)}</span>
          </div>
        ))}
      </div>
    </article>
  )
}

/** Intent A -- a two-player comparison. Every value (including each Delta, computed
 * server-side as A − B) comes straight from `/api/ask`'s `simple_result`. */
export default function ComparisonView({ rows, differences, context, visualizations }) {
  const statType = statTypeOf(rows[0], context)
  const [a, b] = rows
  const fields = (statType === 'bowling' ? BOWLING_ROWS : BATTING_ROWS).filter((f) => f in a || f in b)

  return (
    <div className="dash comparison-view">
      <ScopeChips context={context} />
      <div className="cmp-header">
        <PlayerCard row={a} statType={statType} />
        <div className="vs-badge" aria-hidden="true">VS</div>
        <PlayerCard row={b} statType={statType} />
      </div>

      <div className="dash-card dash-table-card">
        <table className="dash-table cmp-table">
          <caption className="sr-only">Statistic comparison: {a.display_name} vs {b.display_name}</caption>
          <thead>
            <tr>
              <th scope="col">Statistic</th>
              <th scope="col">{a.display_name}</th>
              <th scope="col">{b.display_name}</th>
              <th scope="col" title={`${a.display_name} minus ${b.display_name}`}>Difference</th>
            </tr>
          </thead>
          <tbody>
            {fields.map((f) => (
              <tr key={f}>
                <th scope="row">{statLabel(f, statType)}</th>
                <td>{cell(a, f)}</td>
                <td>{cell(b, f)}</td>
                <td className="delta">{formatDelta(differences?.[f], f)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="dash-footnote">Difference = {a.display_name} minus {b.display_name}. A plain difference, not a verdict — e.g. a lower economy is better for a bowler.</p>
      </div>

      <DashCharts visualizations={visualizations} />
    </div>
  )
}
