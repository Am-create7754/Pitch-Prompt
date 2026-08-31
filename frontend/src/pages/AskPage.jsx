import { useCallback, useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, ApiClientError } from '../api/client'
import { useSession } from '../context/SessionContext'
import { LoadingState, ErrorState, AiNotConfiguredNotice } from '../components/common/States'
import ErrorBoundary from '../components/common/ErrorBoundary'
import StructuredAnswer from '../components/structured/StructuredAnswer'
import { useAsync } from '../utils/useAsync'
import './ask-page.css'

const EXAMPLE_PROMPTS = [
  'Compare Kohli and Rohit',
  'Why did RCB lose this match in match 1082591?',
  'Who has troubled RG Sharma the most in IPL?',
  'Best qualified death-over bowlers',
  "Show Kohli's career progression",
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
        if (err.name === 'AbortError') return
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
  useEffect(() => {
    const q = searchParams.get('q')
    if (q) {
      setSearchParams({}, { replace: true })
      submit(q)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  return (
    <div className="container ask-page">
      <h1>Ask IPL data anything.</h1>
      <p className="ask-subtitle">Deterministic by default — AI explains, it never invents a number.</p>

      <form
        className="ask-form"
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        <input
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="e.g. Why did RCB lose this match? Compare Kohli and Rohit."
          aria-label="Ask a question about IPL data"
          maxLength={500}
        />
        <button type="submit" className="btn-primary" disabled={!question.trim()}>
          Ask
        </button>
      </form>

      <div className="ask-controls">
        <label className="ask-toggle">
          <input type="checkbox" checked={aiEnabled} onChange={(e) => setAiEnabled(e.target.checked)} />
          AI-assisted (when needed)
        </label>
        <label className="ask-toggle">
          <input type="checkbox" checked={debug} onChange={(e) => setDebug(e.target.checked)} />
          Debug metadata
        </label>
      </div>

      {meta && !meta.ai_configured && aiEnabled && <AiNotConfiguredNotice />}

      {history.length === 0 && (
        <div className="example-prompts">
          <p className="example-prompts-label">Try:</p>
          <div className="example-prompts-list">
            {EXAMPLE_PROMPTS.map((p) => (
              <button key={p} className="example-chip" onClick={() => submit(p)}>
                {p}
              </button>
            ))}
          </div>
        </div>
      )}

      <div className="ask-history">
        {[...history].reverse().map((entry, i) => (
          <div className="ask-turn" key={history.length - 1 - i}>
            <p className="ask-turn-question">{entry.question}</p>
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
          </div>
        ))}
      </div>
    </div>
  )
}
