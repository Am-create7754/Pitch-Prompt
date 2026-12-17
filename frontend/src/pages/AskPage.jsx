import { useCallback, useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, ApiClientError } from '../api/client'
import { useSession } from '../context/SessionContext'
import { LoadingState, ErrorState, AiNotConfiguredNotice, AiUnavailableNotice } from '../components/common/States'
import ErrorBoundary from '../components/common/ErrorBoundary'
import StructuredAnswer from '../components/structured/StructuredAnswer'
import { useAsync } from '../utils/useAsync'
import { formatSeason } from '../utils/seasons'
import './ask-page.css'

// Every example must be answerable WITHOUT an AI provider -- a first-screen example
// that silently depends on a paid external service fails for anyone without a key
// (or with an exhausted one). Pinned by tests/golden/test_ask_examples.py.
const EXAMPLE_PROMPTS = [
  'Compare V Kohli and RG Sharma',
  'Why did RCB lose this match in match 1082591?',
  'Who dismissed RG Sharma most?',
  'Who has the best economy in the death overs?',
  "Tell me V Kohli's IPL career story",
  'Find successful 180+ chases',
  'Why did CSK struggle in chases after 2020?',
]

// What each example shows off -- same order as EXAMPLE_PROMPTS (kept a plain list of
// strings: the golden test reads it from this file).
const EXAMPLE_KINDS = [
  ['Compare', 'Two careers side by side'],
  ['Match story', 'Why a match was lost, with evidence'],
  ['Matchups', 'Who got whom out, most often'],
  ['Leaders', 'Qualified leaderboards by phase'],
  ['Career', 'A career told in numbers'],
  ['Detective', 'Search every chase by conditions'],
  ['Research', 'A study with tests and counter-evidence'],
]

export default function AskPage() {
  const { sessionId, setSessionId } = useSession()
  const [question, setQuestion] = useState('')
  const [aiEnabled, setAiEnabled] = useState(true)
  const [debug, setDebug] = useState(false)
  const [history, setHistory] = useState([]) // [{question, response|null, error|null, loading}]
  const abortRef = useRef(null)

  const { data: meta } = useAsync((signal) => api.meta(signal), [])
  const [searchParams, setSearchParams] = useSearchParams()

  const submit = useCallback(
    async (text) => {
      const q = (text ?? question).trim()
      if (!q) return
      setQuestion('')
      const entryIndex = history.length
      setHistory((h) => [...h, { question: q, response: null, error: null, loading: true }])

      abortRef.current?.abort()
      const controller = new AbortController()
      abortRef.current = controller

      try {
        const response = await api.ask({ question: q, session_id: sessionId, ai_enabled: aiEnabled, debug }, controller.signal)
        setSessionId(response.session_id)
        setHistory((h) => h.map((entry, i) => (i === entryIndex ? { ...entry, response, loading: false } : entry)))
      } catch (err) {
        // A newer question superseded this one: drop its entry rather than leave it
        // "Analyzing…" forever.
        if (err.name === 'AbortError') {
          setHistory((h) => h.map((entry, i) => (i === entryIndex ? { ...entry, loading: false, cancelled: true } : entry)))
          return
        }
        setHistory((h) => h.map((entry, i) => (i === entryIndex ? { ...entry, error: err, loading: false } : entry)))
      }
    },
    [question, sessionId, aiEnabled, debug, history.length, setSessionId]
  )

  function handlePickCandidate(candidate) {
    submit(candidate.display_name)
  }

  // Deep-link support: /ask?q=... (e.g. from a Player/Match page's "Ask about
  // this…" shortcut) submits automatically once, then clears the param so a
  // later back/forward navigation doesn't re-submit it.
  // Guarded so React's development double-invoke of effects can't submit it twice.
  const deepLinkHandled = useRef(false)
  useEffect(() => {
    const q = searchParams.get('q')
    if (q && !deepLinkHandled.current) {
      deepLinkHandled.current = true
      setSearchParams({}, { replace: true })
      submit(q)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const started = history.length > 0
  return (
    <div className={`container ask-page ${started ? 'ask-started' : ''}`}>
      {!started && (
        <header className="ask-hero">
          <span className="eyebrow"><span className="ask-live" aria-hidden="true" /> Cricket intelligence</span>
          <h1 className="ask-title">
            Ask the game <span className="ask-title-hl">anything.</span>
          </h1>
          <p className="ask-subtitle">Every number is computed from ball-by-ball data. AI only explains — it never invents a statistic.</p>
        </header>
      )}

      <form
        className="ask-command"
        onSubmit={(e) => {
          e.preventDefault()
          submit()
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
          placeholder="Why did RCB lose match 1082591?  ·  Compare Kohli and Rohit  ·  Best death-over economy"
          aria-label="Ask a question about IPL data"
          maxLength={500}
        />
        <button type="submit" className="ask-send" disabled={!question.trim()} aria-label="Ask">
          <span>Ask</span>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h13m-5-6 6 6-6 6" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" /></svg>
        </button>
      </form>

      <div className="ask-controls">
        <label className="ask-switch">
          <input type="checkbox" checked={aiEnabled} onChange={(e) => setAiEnabled(e.target.checked)} />
          <span className="ask-switch-track" aria-hidden="true"><span /></span>
          AI-assisted (when needed)
        </label>
        <label className="ask-switch">
          <input type="checkbox" checked={debug} onChange={(e) => setDebug(e.target.checked)} />
          <span className="ask-switch-track" aria-hidden="true"><span /></span>
          Debug metadata
        </label>
      </div>

      {meta && !meta.ai_configured && aiEnabled && <AiNotConfiguredNotice />}
      {meta?.ai_unavailable_reason && aiEnabled && <AiUnavailableNotice reason={meta.ai_unavailable_reason} />}

      {!started && (
        <>
          {meta && (
            <dl className="ask-trust" aria-label="What the answers are computed from">
              <div><dt>IPL matches</dt><dd className="num">{meta.match_count.toLocaleString('en-US')}</dd></div>
              <div><dt>Deliveries</dt><dd className="num">{meta.delivery_count.toLocaleString('en-US')}</dd></div>
              <div><dt>Players</dt><dd className="num">{meta.player_count.toLocaleString('en-US')}</dd></div>
              <div><dt>Seasons</dt><dd className="num">{formatSeason(meta.season_min, meta.season_labels)}–{formatSeason(meta.season_max, meta.season_labels)}</dd></div>
            </dl>
          )}
          <section className="example-prompts" aria-label="Try one of these">
            <p className="example-prompts-label">Try one of these</p>
            <div className="example-grid">
              {EXAMPLE_PROMPTS.map((p, i) => (
                <button key={p} type="button" className="example-card reveal" style={{ '--i': i }} onClick={() => submit(p)}>
                  <span className="example-kind">{EXAMPLE_KINDS[i]?.[0]}</span>
                  <span className="example-q">{p}</span>
                  <span className="example-hint">{EXAMPLE_KINDS[i]?.[1]}</span>
                  <svg className="example-arrow" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 17 17 7M9 7h8v8" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" /></svg>
                </button>
              ))}
            </div>
          </section>
        </>
      )}

      <div className="ask-history">
        {[...history].reverse().map((entry, i) => entry.cancelled ? null : (
          <article className="ask-turn" key={history.length - 1 - i}>
            <p className="ask-turn-question"><span className="ask-turn-you">You asked</span>{entry.question}</p>
            {entry.loading && <LoadingState label="Analyzing…" />}
            {entry.error && (
              <ErrorState
                error={entry.error instanceof ApiClientError ? entry.error : { code: 'internal_error', message: String(entry.error) }}
                onRetry={() => submit(entry.question)}
                onPickCandidate={handlePickCandidate}
              />
            )}
            {entry.response && (
              <ErrorBoundary>
                <StructuredAnswer response={entry.response} onAsk={submit} debug={debug} />
              </ErrorBoundary>
            )}
          </article>
        ))}
      </div>
    </div>
  )
}
