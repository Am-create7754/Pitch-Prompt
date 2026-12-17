import { RouteBadge } from '../evidence/Badges'
import StoryView from './StoryView'
import CareerStoryView from '../dashboard/CareerStoryView'
import PlayerDnaView from '../dashboard/PlayerDnaView'
import DnaCompareView from '../dashboard/DnaCompareView'
import WeaknessView from '../dashboard/WeaknessView'
import StrongerSearchView from '../dashboard/StrongerSearchView'
import ArchetypeCatalogView from '../dashboard/ArchetypeCatalogView'
import ResearchReportView from '../research/ResearchReportView'
import { areaPhrase } from '../dashboard/dnaFormat'
import InvestigationView from './InvestigationView'
import SimpleResultView from './SimpleResultView'
import SearchResultsView from '../search/SearchResultsView'
import { dashboardKind } from './dashboardKind'
import { suggestFollowUps } from './followUps'
import { Clarification, InterpretationNote } from './InterpretationPanel'
import { ChartThemeContext } from '../charts/chartTheme'
import '../dashboard/dashboard.css'
import './structured.css'

/** Prose as a readable card: an AI explanation, or why a question wasn't answered. */
function AnswerText({ text, notice }) {
  if (!text) return null
  return (
    <div className={`answer-text${notice ? ' answer-text-notice' : ''}`} role={notice ? 'status' : undefined}>
      <span className="answer-text-label">{notice ? 'Not answered' : 'Explanation'}</span>
      {text}
    </div>
  )
}

/**
 * The central structured-answer renderer for `/api/ask`: branches on which contract
 * the backend actually returned (investigation / story / search / simple_result) and
 * renders every one of them on the same answer surface -- never a generic
 * "answer: long string" bubble. A deterministic structured result replaces the
 * backend's plain-text rendering of the same rows; AI prose is kept as an
 * explanation card alongside the data.
 */
export default function StructuredAnswer({ response, onAsk, debug }) {
  const followUps = suggestFollowUps(response)
  const hasStructured = Boolean(
    response.research || response.investigation || response.story || response.search || response.dna_report || response.dna_comparison ||
      response.weakness_report || response.stronger_search || response.archetype_catalogs?.length || dashboardKind(response.simple_result)
  )
  const interpretation = response.interpretation
  const clarifying = response.route === 'clarify' && interpretation
  // The clarification panel replaces the plain-text form of the same content.
  const showText = !clarifying && (!hasStructured || response.route === 'ai')
  const showNote = interpretation?.confidence === 'medium' && !clarifying
  const showNeeded = !clarifying && response.route === 'blocked' && (interpretation?.needed || interpretation?.options?.length)

  return (
    <ChartThemeContext.Provider value="dark">
    <div className="structured-answer answer-surface">
      <div className="answer-header">
        <RouteBadge route={response.route} />
        {response.metadata && <span className="answer-timing">{Math.round(response.metadata.duration_ms)}ms</span>}
      </div>

      {showText && <AnswerText text={response.answer} notice={!hasStructured && response.route !== 'ai'} />}
      {clarifying && <Clarification interpretation={interpretation} onAsk={onAsk} />}
      {showNeeded && <Clarification interpretation={interpretation} onAsk={onAsk} />}

      {response.research ? (
        <ResearchReportView report={response.research} visualizations={response.visualizations} onAsk={onAsk} />
      ) : response.weakness_report ? (
        <WeaknessView
          report={response.weakness_report}
          visualizations={response.visualizations}
          onFindStronger={onAsk ? (f) => onAsk(`players similar to ${response.weakness_report.display_name} but stronger in ${areaPhrase(f)}`) : undefined}
        />
      ) : response.stronger_search ? (
        <StrongerSearchView search={response.stronger_search} />
      ) : response.archetype_catalogs?.length ? (
        <ArchetypeCatalogView catalogs={response.archetype_catalogs} visualizations={response.visualizations} />
      ) : response.dna_report ? (
        <PlayerDnaView
          report={response.dna_report}
          visualizations={response.visualizations}
          onCompare={onAsk ? (s, role) => onAsk(`compare ${response.dna_report.display_name} and ${s.display_name} ${role} dna`) : undefined}
        />
      ) : response.dna_comparison ? (
        <DnaCompareView comparison={response.dna_comparison} visualizations={response.visualizations} />
      ) : response.investigation ? (
        <div className="dash">
          <InvestigationView investigation={response.investigation} visualizations={response.visualizations} />
        </div>
      ) : response.story?.story_type === 'player_career' ? (
        <CareerStoryView story={response.story} visualizations={response.visualizations} />
      ) : response.story ? (
        <div className="dash">
          <StoryView story={response.story} visualizations={response.visualizations} />
        </div>
      ) : response.search ? (
        <SearchResultsView response={response.search} />
      ) : (
        response.simple_result && (
          <SimpleResultView
            result={response.simple_result.result}
            context={response.simple_result.context}
            differences={response.simple_result.differences}
            visualizations={response.visualizations}
            onAsk={onAsk}
          />
        )
      )}

      {showNote && <InterpretationNote interpretation={interpretation} onAsk={onAsk} />}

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
    </ChartThemeContext.Provider>
  )
}
