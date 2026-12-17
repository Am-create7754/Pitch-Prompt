import { useState } from 'react'
import { Link } from 'react-router-dom'
import ChartRenderer from '../charts/ChartRenderer'
import { EmptyState } from '../common/States'
import { queryChips } from './queryChips'
import { ChartThemeContext } from '../charts/chartTheme'
import { formatStat, statLabel } from '../../utils/statFormat'
import '../dashboard/dashboard.css'
import './search.css'

const RESULT_CLASS = { won: 'win', win: 'win', lost: 'loss', loss: 'loss' }

/**
 * Renders one Phase 13 `SearchResponse` exactly as the backend returned it: the
 * interpretation, active conditions (removable when `onRunQuery` is given), result
 * count, and per-result evidence -- why it matched, the score timeline, the result,
 * and the chart that proves it (with the evidence interval highlighted). Nothing
 * here computes or re-derives a statistic.
 */
export default function SearchResultsView({ response, onRunQuery, onRefine, busy }) {
  const [selected, setSelected] = useState(0)
  const [refineText, setRefineText] = useState('')
  if (!response) return null

  const { interpretation, items = [], evidence = {}, visualizations = {}, warnings = [], errors = [], query } = response
  const chips = onRunQuery ? queryChips(query) : []
  const active = items[Math.min(selected, Math.max(items.length - 1, 0))]
  const activeEvidence = active ? evidence[active.evidence_ids?.[0]] : null
  const chartKey = activeEvidence?.visualization_ref
  const chart = chartKey ? visualizations[chartKey] : null
  const firstChartKey = Object.keys(visualizations)[0]
  const fallbackChart = !chart && firstChartKey && !firstChartKey.includes(':') ? visualizations[firstChartKey] : null

  return (
    <ChartThemeContext.Provider value="dark">
    <div className="dash search-results" aria-busy={busy ? 'true' : 'false'}>
      <section className="interpretation-panel" aria-label="Interpreted query">
        <div className="interpretation-head">
          <strong>Interpreted as</strong>
          <span className="badge badge-route">{interpretation?.target?.replace('_', ' ')}</span>
          <span className={`badge badge-source badge-source-${interpretation?.source}`}>
            {interpretation?.source === 'ai_assisted' ? 'AI-assisted parse' : 'deterministic parse'}
          </span>
        </div>
        {interpretation?.conditions_described?.length > 0 && (
          <ul className="interpretation-lines">
            {interpretation.conditions_described.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        )}
        {chips.length > 0 && (
          <div className="condition-chips" aria-label="Active conditions">
            {chips.map((chip) => (
              <button
                key={chip.key}
                type="button"
                className="condition-chip"
                disabled={busy}
                onClick={() => onRunQuery(chip.remove(query))}
                title="Remove this condition and search again"
              >
                {chip.label} <span aria-hidden="true">×</span>
                <span className="sr-only">remove</span>
              </button>
            ))}
          </div>
        )}
      </section>

      {errors.length > 0 && (
        <div className="state state-error" role="alert">
          {errors.map((e, i) => (
            <p key={i} className="state-detail">
              <strong>{e.code.replace(/_/g, ' ')}:</strong> {e.message}
            </p>
          ))}
        </div>
      )}

      {errors.length === 0 && (
        <p className="result-count">
          {response.total_count === response.result_count
            ? `${response.result_count} result${response.result_count === 1 ? '' : 's'}`
            : `Showing ${response.result_count} of ${response.total_count} results`}
          {interpretation?.sort_described && <span className="result-sort"> · sorted by {interpretation.sort_described}</span>}
        </p>
      )}

      {warnings.filter((w) => w.code !== 'no_results' && w.code !== 'truncated').map((w, i) => (
        <p key={i} className="search-warning">{w.message}</p>
      ))}

      {errors.length === 0 && items.length === 0 && (
        <EmptyState label="No results matched this search in the dataset." hint="That's a real, verified empty answer — try loosening a condition." />
      )}

      {items.length > 0 && (
        <div className="search-layout">
          <ol className="result-list">
            {items.map((item, i) => {
              const ev = evidence[item.evidence_ids?.[0]]
              return (
                <li key={item.entity_id + i}>
                  <button
                    type="button"
                    className={`result-card ${i === selected ? 'selected' : ''}`}
                    onClick={() => setSelected(i)}
                    aria-pressed={i === selected}
                  >
                    <span className="result-rank">{i + 1}</span>
                    <span className="result-body">
                      <span className="result-label">{item.display_label}</span>
                      {item.summary && <span className="result-summary">{item.summary}</span>}
                      {item.metrics?.length > 0 && (
                        <span className="result-metrics">
                          {item.metrics.map((m) => (
                            <span className="result-metric" key={m.field}>
                              <strong>{formatStat(m.value, m.field)}</strong> {statLabel(m.field).toLowerCase()}
                            </span>
                          ))}
                        </span>
                      )}
                      <span className="result-meta">
                        {item.result && <span className={`badge badge-result ${RESULT_CLASS[item.result] || ''}`}>{item.result}</span>}
                        {item.pattern_strength != null && <span className="badge">strength {item.pattern_strength}</span>}
                        {ev?.visualization_ref && <span className="badge badge-chart">chart</span>}
                      </span>
                    </span>
                  </button>
                </li>
              )
            })}
          </ol>

          {active && (
            <article className="result-detail" aria-label="Why this matched">
              <h3>{active.display_label}</h3>
              {active.summary && <p className="result-detail-summary">{active.summary}</p>}

              <h4>Why this matched</h4>
              <ul className="why-list">
                {active.why_matched.map((w, i) => (
                  <li key={i}>{w}</li>
                ))}
              </ul>

              {active.timeline?.length > 0 && (
                <>
                  <h4>Timeline</h4>
                  <ol className="timeline">
                    {active.timeline.map((step, i) => (
                      <li key={i}>
                        <span className="timeline-label">{step.label}</span>
                        {step.over != null && <span className="timeline-over">over {step.over}</span>}
                        {step.score && <span className="timeline-score">{step.score}</span>}
                        {step.detail && <span className="timeline-detail">{step.detail}</span>}
                      </li>
                    ))}
                  </ol>
                </>
              )}

              {active.result && (
                <p className="result-line">
                  Result: <span className={`badge badge-result ${RESULT_CLASS[active.result] || ''}`}>{active.result}</span>
                </p>
              )}

              {(chart || fallbackChart) && (
                <>
                  {activeEvidence?.highlight_range && (
                    <p className="highlight-caption">
                      Highlighted: {activeEvidence.over_range ? `overs ${activeEvidence.over_range[0]}–${activeEvidence.over_range[1]}` : 'evidence interval'}
                    </p>
                  )}
                  <ChartRenderer spec={chart || fallbackChart} />
                </>
              )}
              {!chart && !fallbackChart && Object.keys(visualizations).length > 0 && (
                <p className="chart-hint">Charts are attached to the top results — select one of those to see its proof chart.</p>
              )}

              {active.navigation_target && (
                <Link className="btn-secondary result-open" to={active.navigation_target}>
                  Open {active.navigation_target.startsWith('/players') ? 'player' : 'match'} →
                </Link>
              )}
            </article>
          )}
        </div>
      )}

      {onRefine && errors.every((e) => e.code !== 'unsupported_condition') && (
        <form
          className="refine-form"
          onSubmit={(e) => {
            e.preventDefault()
            const text = refineText.trim()
            if (!text) return
            setRefineText('')
            setSelected(0)
            onRefine(text)
          }}
        >
          <label htmlFor="refine-input" className="refine-label">Refine</label>
          <input
            id="refine-input"
            type="text"
            value={refineText}
            maxLength={200}
            onChange={(e) => setRefineText(e.target.value)}
            placeholder='e.g. "Only after 2020", "Only RCB", "Where 3 wickets fell before 50"'
          />
          <button type="submit" className="btn-secondary" disabled={busy || !refineText.trim()}>
            Apply
          </button>
        </form>
      )}
    </div>
    </ChartThemeContext.Provider>
  )
}
