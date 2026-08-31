import { RouteBadge } from '../evidence/Badges'
import StoryView from './StoryView'
import InvestigationView from './InvestigationView'
import SimpleResultView from './SimpleResultView'
import { suggestFollowUps } from './followUps'
import './structured.css'

/**
 * The central structured-answer renderer for `/api/ask` (Phase 11 requirement 11-12):
 * branches on which contract the backend actually returned (investigation / story /
 * simple_result) -- never a single generic "answer: long string" bubble.
 */
export default function StructuredAnswer({ response, onAsk, debug }) {
  const followUps = suggestFollowUps(response)

  return (
    <div className="structured-answer">
      <div className="answer-header">
        <RouteBadge route={response.route} />
        {response.metadata && <span className="answer-timing">{Math.round(response.metadata.duration_ms)}ms</span>}
      </div>

      {response.investigation ? (
        <InvestigationView investigation={response.investigation} visualizations={response.visualizations} />
      ) : response.story ? (
        <StoryView story={response.story} visualizations={response.visualizations} />
      ) : (
        <>
          <div className="answer-block">{response.answer}</div>
          {response.simple_result && <SimpleResultView result={response.simple_result.result} visualizations={response.visualizations} />}
        </>
      )}

      {response.warnings?.length > 0 && (
        <div className="methodology-panel">
          <strong>Notes</strong>
          <ul>
            {response.warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </div>
      )}

      {followUps.length > 0 && onAsk && (
        <div className="follow-up-suggestions">
          {followUps.map((q) => (
            <button key={q} className="follow-up-chip" onClick={() => onAsk(q)}>
              {q}
            </button>
          ))}
        </div>
      )}

      {debug && (
        <details className="debug-panel">
          <summary>Debug metadata</summary>
          <pre>{JSON.stringify(response.metadata, null, 2)}</pre>
        </details>
      )}
    </div>
  )
}
