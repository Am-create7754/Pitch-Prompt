import { useMemo, useState } from 'react'
import { api, ApiClientError } from '../api/client'
import { LoadingState, ErrorState, EmptyState } from '../components/common/States'
import ErrorBoundary from '../components/common/ErrorBoundary'
import LeaderboardView from '../components/dashboard/LeaderboardView'
import ClaimCard from '../components/evidence/ClaimCard'
import PageHero from '../components/layout/PageHero'
import { useAsync } from '../utils/useAsync'
import { statLabel } from '../utils/statFormat'
import { formatSeason } from '../utils/seasons'
import '../components/dashboard/dashboard.css'
import './leaderboards-page.css'

const BATTING_METRICS = ['runs', 'average', 'strike_rate', 'fours', 'sixes', 'hundreds', 'fifties', 'highest_score']
const BOWLING_METRICS = ['wickets', 'economy', 'average', 'strike_rate']
const PHASES = [['', 'Career'], ['powerplay', 'Powerplay'], ['middle', 'Middle overs'], ['death', 'Death overs']]
const LIMITS = [10, 20, 50]

function Segmented({ label, options, value, onChange }) {
  return (
    <div className="lb-seg" role="group" aria-label={label}>
      {options.map(([v, text]) => (
        <button key={String(v)} type="button" className={value === v ? 'on' : ''} aria-pressed={value === v} onClick={() => onChange(v)}>
          {text}
        </button>
      ))}
    </div>
  )
}

/** Qualified IPL rankings: the controls, the verdict (with its evidence), the podium
 * and the ranked rows -- all from /api/leaderboards (rows computed by the analytics
 * leaderboard functions under the stated qualification). */
export default function LeaderboardsPage() {
  const [role, setRole] = useState('batting')
  const [metric, setMetric] = useState('strike_rate')
  const [phase, setPhase] = useState('')
  const [season, setSeason] = useState('')
  const [limit, setLimit] = useState(10)

  const metrics = role === 'batting' ? BATTING_METRICS : BOWLING_METRICS
  const activeMetric = metrics.includes(metric) ? metric : metrics[0]

  const { data: meta } = useAsync((signal) => api.meta(signal), [])
  const seasons = useMemo(
    () => Object.keys(meta?.season_labels || {}).sort((a, b) => String(formatSeason(b, meta.season_labels)).localeCompare(String(formatSeason(a, meta.season_labels)))),
    [meta]
  )

  const { data, error, loading, retry } = useAsync(
    (signal) => api.leaderboard({ metric: activeMetric, role, phase: phase || undefined, season: season || undefined, limit }, signal),
    [role, activeMetric, phase, season, limit]
  )
  const story = data?.story
  const verdictClaim = story?.claims?.find((c) => c.statement === story.conclusion)
  const evidenceById = Object.fromEntries((story?.evidence || []).map((e) => [e.evidence_id, e]))
  const context = { intent: 'leaderboard', stat_type: data?.stat_type || role, metric: activeMetric, phase: phase || null, season: season || null }

  return (
    <div className="container leaderboards-page">
      <PageHero eyebrow="Rankings" title="The" highlight="Leaderboards"
        subtitle="Qualified rankings — the minimum sample is always shown, never a bare unqualified top-N." />

      <section className="lb-controls" aria-label="Leaderboard filters">
        <div className="lb-row">
          <Segmented label="Role" value={role} onChange={setRole} options={[['batting', 'Batting'], ['bowling', 'Bowling']]} />
          <Segmented label="Phase" value={phase} onChange={setPhase} options={PHASES} />
          <label className="lb-season">
            <span>Season</span>
            <select value={season} onChange={(e) => setSeason(e.target.value)} aria-label="Season">
              <option value="">All seasons</option>
              {seasons.map((s) => <option key={s} value={s}>{formatSeason(s, meta?.season_labels)}</option>)}
            </select>
          </label>
          <Segmented label="Show" value={limit} onChange={setLimit} options={LIMITS.map((n) => [n, `Top ${n}`])} />
        </div>
        <div className="lb-metrics" role="group" aria-label="Metric">
          {metrics.map((m) => (
            <button key={m} type="button" className={`lb-chip ${m === activeMetric ? 'on' : ''}`} aria-pressed={m === activeMetric} onClick={() => setMetric(m)}>
              {statLabel(m, role)}
            </button>
          ))}
        </div>
      </section>

      {loading && <LoadingState label="Building leaderboard…" />}
      {error && <ErrorState error={error instanceof ApiClientError ? error : { code: 'internal_error', message: String(error) }} onRetry={retry} />}
      {!loading && !error && data && data.rows.length === 0 && (
        <EmptyState label={`No player meets the qualification (${data.qualification}) for this metric under these filters — a proven result, not missing data.`} />
      )}
      {data && data.rows.length > 0 && (
        <ErrorBoundary>
          <div className="lb-body" key={`${role}-${activeMetric}-${phase}-${season}-${limit}`}>
            <section className="lb-verdict" aria-label="Verdict">
              <span className="eyebrow">The verdict</span>
              <p className="lb-verdict-text">{story.conclusion}</p>
              {verdictClaim && <ClaimCard claim={verdictClaim} evidenceById={evidenceById} hideStatement />}
            </section>
            <LeaderboardView rows={data.rows} context={context} />
            <p className="lb-foot">
              Qualification: {data.qualification}. Ranked from Cricsheet ball-by-ball data; Super Overs excluded.
            </p>
          </div>
        </ErrorBoundary>
      )}
    </div>
  )
}
