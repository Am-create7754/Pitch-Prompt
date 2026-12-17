import PlayerAvatar from '../player/PlayerAvatar'
import { QualificationBadge } from '../evidence/Badges'
import { formatHighScore, formatStat, statLabel, statTypeOf } from '../../utils/statFormat'
import { DashCharts, ScopeChips } from './common'
import './dashboard.css'

/** Stat grids, grouped. Only fields the backend row actually has are shown -- the
 * dataset has no fielding statistics and no 4-/5-wicket haul counts, so neither is
 * displayed rather than invented. */
const BATTING_GROUPS = [
  { title: 'Appearances', fields: ['matches', 'innings', 'not_outs'] },
  { title: 'Scoring', fields: ['runs', 'average', 'strike_rate', 'highest_score', 'balls_faced'] },
  { title: 'Milestones', fields: ['fifties', 'hundreds', 'thirties_plus'] },
  { title: 'Boundaries & dots', fields: ['fours', 'sixes', 'dot_ball_percentage'] },
]
const BOWLING_GROUPS = [
  { title: 'Appearances', fields: ['matches', 'innings_bowled', 'overs_display', 'legal_balls'] },
  { title: 'Wickets', fields: ['wickets', 'average', 'strike_rate', 'best_bowling_figures_display'] },
  { title: 'Economy', fields: ['economy', 'runs_conceded', 'dot_ball_percentage'] },
  { title: 'Boundaries conceded', fields: ['fours_conceded', 'sixes_conceded'] },
]

/** Intent B -- one player's stat line, exactly as `/api/ask` returned it. The other
 * discipline's tab asks the backend for it (a real query), never a placeholder. */
export default function PlayerProfileView({ row, context, visualizations, onAsk }) {
  const statType = statTypeOf(row, context)
  const groups = (statType === 'bowling' ? BOWLING_GROUPS : BATTING_GROUPS)
    .map((g) => ({ ...g, fields: g.fields.filter((f) => f in row) }))
    .filter((g) => g.fields.length)
  const other = statType === 'bowling' ? 'batting' : 'bowling'
  const headline = statType === 'bowling' ? ['wickets', 'economy', 'matches'] : ['runs', 'average', 'strike_rate']

  return (
    <div className="dash profile-view">
      <section className="dash-card profile-hero">
        <PlayerAvatar playerId={row.player_id} name={row.display_name} size={104} />
        <div className="profile-hero-body">
          <h3 className="profile-name">{row.display_name}</h3>
          <p className="cmp-role">{statType === 'bowling' ? 'Bowling record' : 'Batting record'} · IPL</p>
          <div className="profile-status">
            <QualificationBadge qualified={row.meets_qualification} />
            <ScopeChips context={context} />
          </div>
        </div>
        <div className="profile-headline">
          {headline.filter((f) => f in row).map((f) => (
            <div className="headline-badge headline-badge-lg" key={f}>
              <span className="headline-value">{f === 'highest_score' ? formatHighScore(row) : formatStat(row[f], f)}</span>
              <span className="headline-label">{statLabel(f, statType)}</span>
            </div>
          ))}
        </div>
      </section>

      <div className="dash-tabs" role="tablist" aria-label="Discipline">
        <button role="tab" aria-selected="true" className="dash-tab active" type="button">
          {statType === 'bowling' ? 'Bowling' : 'Batting'}
        </button>
        {onAsk && (
          <button role="tab" aria-selected="false" className="dash-tab" type="button" onClick={() => onAsk(`${row.display_name} ${other} stats`)}>
            {other === 'bowling' ? 'Bowling' : 'Batting'}
          </button>
        )}
      </div>

      <div className="stat-groups">
        {groups.map((g) => (
          <section className="dash-card stat-group" key={g.title} aria-label={g.title}>
            <h4>{g.title}</h4>
            <div className="stat-tiles">
              {g.fields.map((f) => (
                <div className="stat-tile" key={f}>
                  <span className="stat-tile-value">{f === 'highest_score' ? formatHighScore(row) : formatStat(row[f], f)}</span>
                  <span className="stat-tile-label">{statLabel(f, statType)}</span>
                </div>
              ))}
            </div>
          </section>
        ))}
      </div>

      <DashCharts visualizations={visualizations} />
    </div>
  )
}
