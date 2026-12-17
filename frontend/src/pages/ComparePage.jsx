import { useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, ApiClientError } from '../api/client'
import EntitySearchInput from '../components/common/EntitySearchInput'
import { LoadingState, ErrorState, EmptyState } from '../components/common/States'
import ErrorBoundary from '../components/common/ErrorBoundary'
import StoryView from '../components/structured/StoryView'
import './compare-page.css'
import PageHero from '../components/layout/PageHero'
import './ask-page.css'

const WEIGHT_DIMENSIONS_BATTING = ['runs', 'average', 'strike_rate', 'boundary_percentage', 'dot_ball_percentage']
const WEIGHT_DIMENSIONS_BOWLING = ['wickets', 'economy', 'average', 'dot_ball_percentage']
const DEFAULT_WEIGHTS = {}

export default function ComparePage() {
  const [searchParams] = useSearchParams()
  const [playerA, setPlayerA] = useState(searchParams.get('a') || '')
  const [playerB, setPlayerB] = useState('')
  const [role, setRole] = useState('batting')
  const [phase, setPhase] = useState('')
  const [season, setSeason] = useState('')
  const [depth, setDepth] = useState('analysis')
  const [weightsEnabled, setWeightsEnabled] = useState(false)
  const [weights, setWeights] = useState(DEFAULT_WEIGHTS)
  const [result, setResult] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(false)

  const weightDimensions = role === 'batting' ? WEIGHT_DIMENSIONS_BATTING : WEIGHT_DIMENSIONS_BOWLING
  const weightTotal = useMemo(() => Object.values(weights).reduce((sum, v) => sum + (v || 0), 0), [weights])
  const weightsValid = Math.abs(weightTotal - 100) < 2

  async function runCompare() {
    if (!playerA.trim() || !playerB.trim()) return
    setLoading(true)
    setError(null)
    setResult(null)
    try {
      const body = {
        players: [playerA, playerB], role, depth,
        phase: phase || null, season: season || null,
      }
      if (weightsEnabled && weightsValid) {
        body.weights = Object.fromEntries(Object.entries(weights).filter(([, v]) => v > 0).map(([k, v]) => [k, v / 100]))
      }
      const response = await api.compare(body)
      setResult(response)
    } catch (err) {
      setError(err)
    } finally {
      setLoading(false)
    }
  }

  function resetWeights() {
    setWeights({})
    setWeightsEnabled(false)
  }

  return (
    <div className="container compare-page">
      <PageHero eyebrow="Head to head" title="Comparison" highlight="Lab"
        subtitle={'Evidence-backed, multi-dimensional player comparison — never a single forced "better" verdict.'} />

      <div className="compare-form">
        <EntitySearchInput
          label="Player A" value={playerA} onChange={setPlayerA}
          onSelect={(hit) => setPlayerA(hit.display_name)} search={(q, signal) => api.searchPlayers(q, signal)}
          placeholder="e.g. Virat Kohli"
        />
        <EntitySearchInput
          label="Player B" value={playerB} onChange={setPlayerB}
          onSelect={(hit) => setPlayerB(hit.display_name)} search={(q, signal) => api.searchPlayers(q, signal)}
          placeholder="e.g. RG Sharma"
        />

        <div className="compare-filters">
          <label>
            Role
            <select value={role} onChange={(e) => setRole(e.target.value)}>
              <option value="batting">Batting</option>
              <option value="bowling">Bowling</option>
            </select>
          </label>
          <label>
            Phase
            <select value={phase} onChange={(e) => setPhase(e.target.value)}>
              <option value="">Career (all phases)</option>
              <option value="powerplay">Powerplay</option>
              <option value="middle">Middle overs</option>
              <option value="death">Death overs</option>
            </select>
          </label>
          <label>
            Season
            <input type="text" value={season} onChange={(e) => setSeason(e.target.value)} placeholder="e.g. 2016" />
          </label>
          <label>
            Depth
            <select value={depth} onChange={(e) => setDepth(e.target.value)}>
              <option value="quick">Quick</option>
              <option value="analysis">Analysis</option>
              <option value="deep_dive">Deep dive</option>
            </select>
          </label>
        </div>

        <div className="active-context-chips">
          <span className="context-chip">{role}</span>
          <span className="context-chip">{phase ? phase : 'full career'}</span>
          {season && <span className="context-chip">season {season}</span>}
        </div>

        <div className="weights-panel">
          <label className="ask-switch">
            <input type="checkbox" checked={weightsEnabled} onChange={(e) => setWeightsEnabled(e.target.checked)} />
            <span className="ask-switch-track" aria-hidden="true"><span /></span>
            Use a custom weighting for an overall verdict
          </label>
          {weightsEnabled && (
            <div className="weights-editor">
              {weightDimensions.map((dim) => (
                <div className="weight-row" key={dim}>
                  <span className="weight-label">{dim.replace(/_/g, ' ')}</span>
                  <input
                    type="range" min={0} max={100} value={weights[dim] || 0}
                    onChange={(e) => setWeights((w) => ({ ...w, [dim]: Number(e.target.value) }))}
                  />
                  <span className="weight-value">{weights[dim] || 0}%</span>
                </div>
              ))}
              <div className="weights-total-row">
                <span className={weightsValid ? 'weights-total-ok' : 'weights-total-bad'}>Total: {weightTotal}% {weightsValid ? '' : '(must be ~100%)'}</span>
                <button type="button" className="btn-secondary" onClick={resetWeights}>
                  Reset to default
                </button>
              </div>
            </div>
          )}
        </div>

        <button className="btn-primary" onClick={runCompare} disabled={!playerA.trim() || !playerB.trim() || loading}>
          Compare
        </button>
      </div>

      {loading && <LoadingState label="Building comparison…" />}
      {error && <ErrorState error={error instanceof ApiClientError ? error : { code: 'internal_error', message: String(error) }} onRetry={runCompare} />}
      {result && (
        <ErrorBoundary>
          <div className="compare-result">
            <StoryView story={result.story} visualizations={result.visualizations} />
          </div>
        </ErrorBoundary>
      )}
      {!loading && !error && !result && <EmptyState label="Select two players to compare." hint="Search by name — autocomplete uses the real player registry." />}
    </div>
  )
}
