import './states.css'

/** This phase's requirement 35: every major feature needs a good loading/error/empty
 * state -- never a raw stack trace, always a recoverable message. */

export function LoadingState({ label = 'Loading…' }) {
  return (
    <div className="state state-loading" role="status" aria-live="polite">
      <span className="spinner" aria-hidden="true" />
      <span>{label}</span>
    </div>
  )
}

const ERROR_COPY = {
  ambiguous: 'That reference is ambiguous.',
  not_found: "That doesn't match anything in the dataset.",
  unsupported: "This isn't something the engine currently computes.",
  validation_error: 'That request was invalid.',
  data_not_ready: 'The dataset is still being prepared on the server.',
  network_error: 'Could not reach the API.',
  internal_error: 'Something went wrong.',
}

export function ErrorState({ error, onRetry, onPickCandidate }) {
  const code = error?.code || 'internal_error'
  const title = ERROR_COPY[code] || ERROR_COPY.internal_error
  return (
    <div className="state state-error" role="alert">
      <p className="state-title">{title}</p>
      {error?.message && <p className="state-detail">{error.message}</p>}
      {code === 'ambiguous' && error.candidates?.length > 0 && (
        <div className="candidate-list">
          {error.candidates.map((c) => (
            <button key={c.id} className="candidate-chip" onClick={() => onPickCandidate?.(c)}>
              {c.display_name}
            </button>
          ))}
        </div>
      )}
      {onRetry && code !== 'ambiguous' && (
        <button className="btn-secondary" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  )
}

export function EmptyState({ label = 'No results.', hint }) {
  return (
    <div className="state state-empty">
      <p className="state-title">{label}</p>
      {hint && <p className="state-detail">{hint}</p>}
    </div>
  )
}

export function AiNotConfiguredNotice() {
  return (
    <div className="state state-notice">
      No AI provider is configured on the server — deterministic questions still work fully; set
      <code> OPENAI_API_KEY</code> to enable AI-assisted answers for open-ended questions.
    </div>
  )
}

export function AiUnavailableNotice({ reason }) {
  return (
    <div className="state state-notice" role="status">
      AI-assisted interpretation is unavailable right now: {reason}. Everything the deterministic engine
      supports — player stats, leaderboards, comparisons, matchups, match investigations and Universal
      Search — still works normally.
    </div>
  )
}
