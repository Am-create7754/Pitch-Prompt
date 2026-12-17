import PlayerAvatar from '../player/PlayerAvatar'
import { StrengthBadge } from '../evidence/Badges'
import { formatDelta, formatStat, statLabel } from '../../utils/statFormat'
import { chronologicalSeasons, formatSeason, formatSeasonList, formatSeasonSpan, useSeasonLabels } from '../../utils/seasons'
import { DashCharts } from './common'
import './dashboard.css'

const KNOWN_METRICS = ['strike_rate', 'economy', 'average', 'runs', 'wickets']
const QUALIFIER_FIELDS = { balls_faced: 'balls faced', legal_balls_bowled: 'balls bowled' }
const CHART_CAPTIONS = {
  season_trend: 'All phases',
  season_trend_powerplay: 'Powerplay',
  season_trend_middle: 'Middle overs',
  season_trend_death: 'Death overs',
}
const CHART_ORDER = ['season_trend', 'season_trend_powerplay', 'season_trend_middle', 'season_trend_death']

/** The metric a peak definition is about ("best qualified season by strike_rate"). */
function metricOf(definition) {
  return KNOWN_METRICS.find((m) => definition?.includes(m)) || null
}

/** "best qualified season by strike_rate" -> "Best qualified season by strike rate". */
function sentenceCase(text) {
  const t = String(text || '').replace(/_/g, ' ')
  return t.charAt(0).toUpperCase() + t.slice(1)
}

/** "balls_faced >= 60" -> "Min. 60 balls faced in that season"; anything else verbatim. */
function qualificationText(rule) {
  const m = /^(\w+)\s*>=\s*(\d+)$/.exec(String(rule || '').trim())
  if (!m) return rule ? String(rule) : null
  return `Min. ${m[2]} ${QUALIFIER_FIELDS[m[1]] || m[1].replace(/_/g, ' ')} in that season`
}

/**
 * Intent A -- a player's career story (`story_type == "player_career"`), built from
 * the story's STRUCTURED evidence (season progression, peak seasons, career trend),
 * never by re-parsing its prose. Every number shown is a value in `story.evidence`.
 */
export default function CareerStoryView({ story, visualizations }) {
  const seasonLabels = useSeasonLabels()
  const evidence = story.evidence || []
  const progression = evidence.find((e) => e.evidence_type === 'SEASON_PROGRESSION')
  const peaks = evidence.filter((e) => e.evidence_type === 'PEAK_SEASON')
  const trend = evidence.find((e) => e.evidence_type === 'CAREER_TREND')
  const strengthFor = (evidenceId) => story.claims?.find((c) => c.evidence_ids?.includes(evidenceId))?.strength

  const volumeMetric = progression?.values?.metric
  const role = volumeMetric === 'wickets' ? 'bowling' : 'batting'
  const name = progression?.entities?.[0] || peaks[0]?.entities?.[0] || story.headline?.split(' — ')[0] || 'Player'
  const bySeason = progression?.values?.by_season || {}
  const seasons = chronologicalSeasons(bySeason, seasonLabels)
  const seasonCount = progression?.sample_size ?? seasons.length
  const peakSeasonsDiffer = peaks.length > 1 && new Set(peaks.map((p) => p.values?.season)).size > 1

  if (!progression && !peaks.length && !trend) {
    // No season data at all (the backend says so in its conclusion) -- nothing to chart.
    return (
      <div className="dash career-view">
        <section className="dash-card"><p className="career-empty">{story.conclusion}</p></section>
      </div>
    )
  }

  return (
    <div className="dash career-view">
      <section className="dash-card profile-hero">
        <PlayerAvatar playerId={story.subject_player_ids?.[0]} name={name} size={104} />
        <div className="profile-hero-body">
          <h3 className="profile-name">{name}</h3>
          <p className="cmp-role">{role === 'bowling' ? 'Bowling' : 'Batting'} career story · IPL</p>
          <div className="profile-status">
            <span className="scope-chip">{formatSeasonSpan(seasons, seasonLabels)}</span>
            <span className="scope-chip">{formatStat(seasonCount)} seasons with data</span>
          </div>
        </div>
      </section>

      {peaks.length > 0 && (
        <section className="career-block" aria-label="Peak seasons">
          <div className="career-block-head">
            <h4>Peak context</h4>
            {strengthFor(peaks[0].evidence_id) && <StrengthBadge strength={strengthFor(peaks[0].evidence_id)} />}
          </div>
          <div className="peak-grid">
            {peaks.map((p) => {
              const metric = metricOf(p.values?.definition)
              return (
                <article className="dash-card peak-card" key={p.evidence_id} aria-label={sentenceCase(p.values?.definition)}>
                  <span className="peak-definition">{sentenceCase(p.values?.definition)}</span>
                  <span className="peak-season">{formatSeason(p.values?.season, seasonLabels)}</span>
                  <span className="peak-value">
                    {formatStat(p.values?.value, metric)} <small>{metric ? statLabel(metric, role).toLowerCase() : ''}</small>
                  </span>
                  {qualificationText(p.values?.qualification) && <span className="peak-note">{qualificationText(p.values.qualification)}</span>}
                </article>
              )
            })}
          </div>
          {peakSeasonsDiffer && <p className="dash-footnote">Different seasons top each measure, so "peak" depends on which definition you use.</p>}
        </section>
      )}

      {trend && (
        <section className="career-block" aria-label="Career trajectory">
          <div className="career-block-head">
            <h4>Career trajectory · {statLabel(trend.values?.metric, role)}</h4>
            {strengthFor(trend.evidence_id) && <StrengthBadge strength={strengthFor(trend.evidence_id)} />}
          </div>
          <div className="era-grid">
            <article className="dash-card era-card" aria-label="Early career">
              <span className="era-title">Early career</span>
              <span className="era-value">{formatStat(trend.values?.early_mean, trend.values?.metric)}</span>
              <span className="era-label">mean season {statLabel(trend.values?.metric, role).toLowerCase()}</span>
              <span className="era-seasons">{formatSeasonList(trend.values?.early_seasons, seasonLabels)}</span>
            </article>
            <div className="era-delta" aria-label="Change">
              <span className="era-delta-value">{formatDelta(trend.values?.delta, trend.values?.metric)}</span>
              <span className="era-label">change</span>
            </div>
            <article className="dash-card era-card" aria-label="Recent seasons">
              <span className="era-title">Recent seasons</span>
              <span className="era-value">{formatStat(trend.values?.late_mean, trend.values?.metric)}</span>
              <span className="era-label">mean season {statLabel(trend.values?.metric, role).toLowerCase()}</span>
              <span className="era-seasons">{formatSeasonList(trend.values?.late_seasons, seasonLabels)}</span>
            </article>
          </div>
          <p className="dash-footnote">
            Mean of each season&apos;s figure across the first third and last third of {formatStat(trend.values?.n_seasons)} seasons with data. A change,
            not a verdict{role === 'bowling' ? ' — for a bowler, a lower economy is better' : ''}.
          </p>
        </section>
      )}

      {seasons.length > 0 && (
        <section className="career-block" aria-label="Season progression">
          <div className="career-block-head">
            <h4>Season progression · {statLabel(volumeMetric, role)}</h4>
          </div>
          <ol className="season-timeline">
            {seasons.map((s) => (
              <li key={s}>
                <span className="season-year">{formatSeason(s, seasonLabels)}</span>
                <span className="season-value">{formatStat(bySeason[s], volumeMetric)}</span>
              </li>
            ))}
          </ol>
          <DashCharts visualizations={visualizations} order={CHART_ORDER} captions={CHART_CAPTIONS} />
        </section>
      )}

      {(story.methodology?.length > 0 || story.limitations?.length > 0) && (
        <details className="dash-card career-method">
          <summary>How this was calculated</summary>
          <ul>
            {[...(story.methodology || []), ...(story.limitations || [])].map((m, i) => (
              <li key={i}>{m}</li>
            ))}
          </ul>
        </details>
      )}
    </div>
  )
}
