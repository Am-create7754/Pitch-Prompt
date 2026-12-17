import { useCallback, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, ApiClientError } from '../api/client'
import { AiNotConfiguredNotice, AiUnavailableNotice, ErrorState, LoadingState } from '../components/common/States'
import SearchResultsView from '../components/search/SearchResultsView'
import { useAsync } from '../utils/useAsync'
import '../components/search/search.css'
import './ask-page.css'
import PageHero from '../components/layout/PageHero'

/**
 * Phase 13: Universal Search + Cricket Detective. Every result, count, evidence line
 * and chart comes from `/api/search` / `/api/detective` (the same backend engine
 * `/api/ask` uses) -- this page only collects the question or builds the structured
 * query, and renders what comes back.
 */
export default function SearchPage() {
  const [params, setParams] = useSearchParams()
  const mode = params.get('mode') === 'detective' ? 'detective' : 'search'
  const { data: caps } = useAsync((signal) => api.searchCapabilities(signal), [])
  const { data: meta } = useAsync((signal) => api.meta(signal), [])

  const [question, setQuestion] = useState('')
  const [useAi, setUseAi] = useState(true)
  const [response, setResponse] = useState(null)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const abortRef = useRef(null)

  const run = useCallback(async (call) => {
    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller
    setBusy(true)
    setError(null)
    try {
      setResponse(await call(controller.signal))
    } catch (err) {
      if (err.name === 'AbortError') return
      setError(err instanceof ApiClientError ? err : { code: 'internal_error', message: String(err) })
    } finally {
      setBusy(false)
    }
  }, [])

  const askQuestion = (text) => {
    const q = (text ?? question).trim()
    if (!q) return
    setQuestion(q)
    const endpoint = mode === 'detective' ? api.detective : api.search
    run((signal) => endpoint({ question: q, use_ai: useAi }, signal))
  }
  const runQuery = (query) => run((signal) => (query.pattern ? api.detective : api.search)({ query }, signal))
  const refine = (text) => run((signal) => api.refineSearch({ query: response.query, text }, signal))

  function switchMode(next) {
    setParams(next === 'detective' ? { mode: 'detective' } : {}, { replace: true })
    setResponse(null)
    setError(null)
    setQuestion('')
  }

  const examples = caps?.examples?.[mode] || []

  return (
    <div className="container search-page">
      <PageHero
        eyebrow={mode === 'detective' ? 'Pattern finder' : 'Search'}
        title={mode === 'detective' ? 'Cricket' : 'Universal'}
        highlight={mode === 'detective' ? 'Detective' : 'Search'}
        subtitle={mode === 'detective'
          ? 'Find matches that fit a named, deterministic pattern — every match shows exactly why it qualified.'
          : 'Search every IPL innings, chase, spell and partnership by condition — every result shows the numbers that put it there.'}
      />

      <div className="mode-tabs" role="tablist">
        <button role="tab" aria-selected={mode === 'search'} className={`mode-tab ${mode === 'search' ? 'active' : ''}`} onClick={() => switchMode('search')}>
          Universal Search
        </button>
        <button role="tab" aria-selected={mode === 'detective'} className={`mode-tab ${mode === 'detective' ? 'active' : ''}`} onClick={() => switchMode('detective')}>
          Detective
        </button>
      </div>

      {mode === 'detective' && caps?.patterns && <DetectiveBuilder patterns={caps.patterns} busy={busy} onRun={runQuery} />}

      <form
        className="ask-command search-command"
        onSubmit={(e) => {
          e.preventDefault()
          askQuestion()
        }}
      >
        <svg className="ask-command-icon" viewBox="0 0 24 24" aria-hidden="true">
          <circle cx="11" cy="11" r="7" fill="none" stroke="currentColor" strokeWidth="2" />
          <path d="m20 20-3.5-3.5" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
        </svg>
        <input
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder={mode === 'detective' ? 'e.g. Find chases with a partnership rescue' : 'e.g. Find successful 180+ chases where 3 wickets fell before 50'}
          aria-label={mode === 'detective' ? 'Describe a Detective search' : 'Search IPL data'}
          maxLength={500}
        />
        <button type="submit" className="ask-send" disabled={busy || !question.trim()}>
          <span>Search</span>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h13m-5-6 6 6-6 6" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" /></svg>
        </button>
      </form>

      <div className="ask-controls search-controls">
        <label className="ask-switch">
          <input type="checkbox" checked={useAi} onChange={(e) => setUseAi(e.target.checked)} />
          <span className="ask-switch-track" aria-hidden="true"><span /></span>
          AI-assisted parsing if the phrasing isn't recognized (never computes results)
        </label>
      </div>
      {meta && !meta.ai_configured && useAi && <AiNotConfiguredNotice />}
      {meta?.ai_unavailable_reason && useAi && <AiUnavailableNotice reason={meta.ai_unavailable_reason} />}

      {!response && !busy && examples.length > 0 && (
        <div className="example-prompts">
          <p className="example-prompts-label">Try:</p>
          <div className="example-prompts-list">
            {examples.map((p) => (
              <button key={p} className="example-chip" onClick={() => askQuestion(p)}>
                {p}
              </button>
            ))}
          </div>
        </div>
      )}

      {busy && <LoadingState label="Searching…" />}
      {error && <ErrorState error={error} onRetry={() => askQuestion()} />}
      {response && !error && (
        <SearchResultsView response={response} busy={busy} onRunQuery={runQuery} onRefine={response.query ? refine : undefined} />
      )}
    </div>
  )
}

/** Structured Detective query builder: a pattern, its documented thresholds, and scope
 * filters -- submitted as a `CricketQuery`, validated by the backend like any other. */
function DetectiveBuilder({ patterns, busy, onRun }) {
  const [patternId, setPatternId] = useState(patterns[0]?.pattern)
  const [thresholds, setThresholds] = useState({})
  const [team, setTeam] = useState('')
  const [season, setSeason] = useState('')
  const [innings, setInnings] = useState('')
  const [result, setResult] = useState('')
  const pattern = patterns.find((p) => p.pattern === patternId)

  function submit(e) {
    e.preventDefault()
    const overrides = Object.fromEntries(
      Object.entries(thresholds)
        .filter(([name, v]) => v !== '' && pattern.thresholds.some((t) => t.name === name && Number(v) !== t.default))
        .map(([name, v]) => [name, Number(v)])
    )
    onRun({
      target: 'match',
      pattern: patternId,
      pattern_thresholds: Object.keys(overrides).length ? overrides : null,
      team: team.trim() || null,
      season: season.trim() || null,
      innings: innings ? Number(innings) : null,
      conditions: result ? [{ field: 'result', op: '=', value: result }] : [],
    })
  }

  return (
    <form className="detective-form" onSubmit={submit} aria-label="Detective pattern search">
      <div className="pattern-grid" role="radiogroup" aria-label="Pattern">
        {patterns.map((p) => (
          <button
            type="button"
            key={p.pattern}
            role="radio"
            aria-checked={p.pattern === patternId}
            className={`pattern-card ${p.pattern === patternId ? 'selected' : ''}`}
            onClick={() => {
              setPatternId(p.pattern)
              setThresholds({})
            }}
          >
            <strong>{p.name}</strong>
            <span>{p.description}</span>
          </button>
        ))}
      </div>

      {pattern && (
        <>
          <p className="detective-definition">
            <strong>Rule:</strong> {pattern.definition} <em>Ranked by {pattern.strength}.</em>
          </p>
          <div className="field-row">
            {pattern.thresholds.map((t) => (
              <label key={t.name} title={t.description || ''}>
                {t.name.replace(/_/g, ' ')}
                <input
                  className="threshold-input"
                  type="number"
                  step="any"
                  value={thresholds[t.name] ?? t.default}
                  onChange={(e) => setThresholds((s) => ({ ...s, [t.name]: e.target.value }))}
                />
              </label>
            ))}
          </div>
          <div className="field-row">
            <label>
              Team (optional)
              <input type="text" value={team} maxLength={100} onChange={(e) => setTeam(e.target.value)} placeholder="e.g. RCB" />
            </label>
            <label>
              Season (optional)
              <input type="text" value={season} maxLength={10} onChange={(e) => setSeason(e.target.value)} placeholder="e.g. 2019" />
            </label>
            <label>
              Innings
              <select value={innings} onChange={(e) => setInnings(e.target.value)}>
                <option value="">either</option>
                <option value="1">batting first</option>
                <option value="2">chasing</option>
              </select>
            </label>
            <label>
              That side's result
              <select value={result} onChange={(e) => setResult(e.target.value)}>
                <option value="">any</option>
                <option value="win">won</option>
                <option value="loss">lost</option>
              </select>
            </label>
          </div>
          <div>
            <button type="submit" className="btn-primary" disabled={busy}>
              Investigate
            </button>
          </div>
        </>
      )}
    </form>
  )
}
