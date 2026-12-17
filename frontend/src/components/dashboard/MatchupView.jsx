import PlayerAvatar from '../player/PlayerAvatar'
import { formatStat, statLabel } from '../../utils/statFormat'
import { DashCharts, ScopeChips } from './common'
import { EmptyResult, HeadlineBadge, StatTile } from './primitives'
import './dashboard.css'

const HEADLINE = ['runs', 'balls', 'dismissals', 'strike_rate']
const DETAIL = ['matches', 'innings', 'dot_balls', 'dot_ball_percentage', 'fours', 'sixes', 'boundary_runs']

function Side({ playerId, name, role }) {
  return (
    <article className="dash-card cmp-card" aria-label={`${role}: ${name}`}>
      <PlayerAvatar playerId={playerId} name={name} size={72} />
      <h3 className="cmp-name">{name}</h3>
      <p className="cmp-role">{role}</p>
    </article>
  )
}

/** One batter against one bowler (`matchup` intent) -- the head-to-head record
 * exactly as `analytics.matchups` returned it. */
export default function MatchupView({ row, context, visualizations }) {
  const never = row.balls === 0

  return (
    <div className="dash matchup-view">
      <ScopeChips context={context} />
      <div className="cmp-header">
        <Side playerId={row.batter_id} name={row.batter_display_name} role="Batter" />
        <div className="vs-badge" aria-hidden="true">VS</div>
        <Side playerId={row.bowler_id} name={row.bowler_display_name} role="Bowler" />
      </div>

      {never ? (
        <EmptyResult>
          {row.batter_display_name} never faced a ball from {row.bowler_display_name} in the dataset — a proven result, not missing data.
        </EmptyResult>
      ) : (
        <>
          <div className="headline-badges" aria-label="Head-to-head">
            {HEADLINE.map((f) => (
              <HeadlineBadge
                key={f}
                large
                label={statLabel(f)}
                value={formatStat(row[f], f)}
                title={f === 'strike_rate' ? row.strike_rate_undefined_reason || undefined : undefined}
              />
            ))}
          </div>
          <section className="dash-card stat-group" aria-label="Detail">
            <h4>Detail</h4>
            <div className="stat-tiles">
              {DETAIL.filter((f) => f in row).map((f) => (
                <StatTile key={f} label={statLabel(f)} value={formatStat(row[f], f)} />
              ))}
            </div>
          </section>
          <p className="dash-footnote">
            {row.batter_display_name} batting against {row.bowler_display_name}: {formatStat(row.balls, 'balls')} balls across{' '}
            {formatStat(row.innings, 'innings')} innings.
          </p>
        </>
      )}

      <DashCharts visualizations={visualizations} />
    </div>
  )
}
