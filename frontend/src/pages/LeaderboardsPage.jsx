import { useState } from 'react'
import { api, ApiClientError } from '../api/client'
import { LoadingState, ErrorState, EmptyState } from '../components/common/States'
import ErrorBoundary from '../components/common/ErrorBoundary'
import StoryView from '../components/structured/StoryView'
import { useAsync } from '../utils/useAsync'
import './leaderboards-page.css'

const BATTING_METRICS = ['runs', 'average', 'strike_rate', 'fours', 'sixes', 'hundreds', 'fifties', 'highest_score']
const BOWLING_METRICS = ['wickets', 'economy', 'average', 'strike_rate']

export default function LeaderboardsPage() {
  const [role, setRole] = useState('batting')
  const [metric, setMetric] = useState('strike_rate')
  const [phase, setPhase] = useState('')
  const [season, setSeason] = useState('')
  const [limit, setLimit] = useState(10)

  const metrics = role === 'batting' ? BATTING_METRICS : BOWLING_METRICS
  const activeMetric = metrics.includes(metric) ? metric : metrics[0]

  const { data, error, loading, retry } = useAsync(
    (signal) => api.leaderboard({ metric: activeMetric, role, phase: phase || undefined, season: season || undefined, limit }, signal),
    [role, activeMetric, phase, season, limit]
  )

  return (
    <div className="container leaderboards-page">
      <h1>Leaderboards</h1>
      <p className="page-subtitle">Qualified rankings — sample size and qualification are always shown, never a bare unqualified top-N.</p>

      <div className="leaderboard-controls">
        <label>
          Role
          <select value={role} onChange={(e) => setRole(e.target.value)}>
            <option value="batting">Batting</option>
            <option value="bowling">Bowling</option>
          </select>
        </label>
        <label>
          Metric
          <select value={activeMetric} onChange={(e) => setMetric(e.target.value)}>
            {metrics.map((m) => (
              <option key={m} value={m}>
                {m.replace(/_/g, ' ')}
              </option>
            ))}
          </select>
        </label>
        <label>
          Phase
          <select value={phase} onChange={(e) => setPhase(e.target.value)}>
            <option value="">Career</option>
            <option value="powerplay">Powerplay</option>
            <option value="middle">Middle</option>
            <option value="death">Death</option>
          </select>
        </label>
        <label>
          Season
          <input type="text" value={season} onChange={(e) => setSeason(e.target.value)} placeholder="e.g. 2023" />
        </label>
        <label>
          Top N
          <input type="number" min={1} max={50} value={limit} onChange={(e) => setLimit(Number(e.target.value) || 10)} />
        </label>
      </div>

      {loading && <LoadingState label="Building leaderboard…" />}
      {error && <ErrorState error={error instanceof ApiClientError ? error : { code: 'internal_error', message: String(error) }} onRetry={retry} />}
      {!loading && !error && data?.story?.evidence?.length === 0 && <EmptyState label="No player meets the qualification for this metric under these filters." />}
      {data && data.story.evidence.length > 0 && (
        <ErrorBoundary>
          <StoryView story={data.story} visualizations={data.visualizations} />
        </ErrorBoundary>
      )}
    </div>
  )
}
