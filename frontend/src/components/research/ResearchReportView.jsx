import { DashCharts } from '../dashboard/common'
import { EmptyResult, MatchLink, PlayerLine, StatTile, TeamPill } from '../dashboard/primitives'
import '../dashboard/dashboard.css'
import './research.css'
import { VERDICT_LABEL, fmtNum } from './researchFormat'

/**
 * Phase 17 -- the research agent's report, in the order the brief fixes: question,
 * executive finding, plan, findings by hypothesis, supporting metrics,
 * counter-evidence, charts, examples, limitations, synthesis. Every number arrives
 * computed by the backend (`research.studies`); this view only formats it.
 */

const STATUS_LABEL = { complete: 'Complete', partial: 'Partial', needs_input: 'Needs more detail', unsupported: 'Not a research question' }
const STEP_STATUS = { done: 'Done', failed: 'Failed', skipped_budget: 'Skipped (budget)', skipped_dependency: 'Skipped (needs an earlier step)', planned: 'Planned' }
const TOOL_LABEL = {
  innings_scan: 'Innings scan (Universal Search)',
  phase_profiles: 'Phase profiles (Match Intelligence)',
  detective_scan: 'Cricket Detective',
  player_phase_innings: 'Player innings (batting analytics)',
  player_season_trend: 'Season trend (batting analytics)',
  league_phase_rate: 'League baseline (batting analytics)',
  team_phase_batters: 'Team batters (batting analytics)',
  similar_stronger: 'Similar but stronger (Player DNA)',
  match_investigation: 'Match investigation',
}
const KIND_LABEL = { observed: 'Observed', interpretation: 'Interpretation', limitation: 'Limitation' }
const PHASE_LABEL = { powerplay: 'Powerplay', middle: 'Middle overs', death: 'Death overs' }

function fmtP(p) {
  if (p === null || p === undefined) return null
  return p < 0.001 ? '< 0.001' : p.toFixed(3)
}

function fmtMs(ms) {
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms)} ms`
}

function VerdictBadge({ verdict }) {
  return <span className={`badge verdict-badge verdict-${verdict}`}>{VERDICT_LABEL[verdict] || verdict}</span>
}

function EvidenceItem({ e }) {
  const hasNumbers = e.value !== null && e.value !== undefined
  const p = fmtP(e.test?.p_value)
  const adj = fmtP(e.test?.adjusted_p_value)
  return (
    <li className={`research-evidence evidence-${e.direction}`} id={`evidence-${e.id}`}>
      <div className="research-evidence-head">
        <span className="research-evidence-id">{e.id}</span>
        <span className="research-evidence-metric">{e.metric.charAt(0).toUpperCase() + e.metric.slice(1)}</span>
        <span className="research-evidence-hyp">{e.hypothesis_id}</span>
      </div>
      {hasNumbers && (
        <div className="finding-numbers">
          <span>
            <strong>{fmtNum(e.value)}</strong>
            {e.unit && <small> {e.unit}</small>}
          </span>
          {e.comparison_value !== null && e.comparison_value !== undefined && (
            <>
              <span className="finding-vs">vs</span>
              <span>
                <strong>{fmtNum(e.comparison_value)}</strong>
                <small> {e.comparison_label}</small>
              </span>
            </>
          )}
        </div>
      )}
      <p className="finding-evidence">{e.statement}</p>
      <p className="dna-footnote">
        {e.sample !== null && e.sample !== undefined && `Sample: ${fmtNum(e.sample)} ${e.sample_unit || ''} · `}
        {e.test && `${e.test.name}${p ? `, p ${p}` : ''}${adj ? ` (adjusted ${adj})` : ''} · `}
        Source: {TOOL_LABEL[e.source_tool] || e.source_tool}, step{e.source_steps.length > 1 ? 's' : ''} {e.source_steps.join(', ')}
      </p>
      {e.filters && Object.keys(e.filters).length > 0 && (
        <p className="dna-footnote research-filters">
          {Object.entries(e.filters)
            .map(([k, v]) => `${k.charAt(0).toUpperCase()}${k.slice(1).replace(/_/g, ' ')}: ${v}`)
            .join(' · ')}
        </p>
      )}
    </li>
  )
}

function EvidenceRefs({ ids, label }) {
  if (!ids?.length) return null
  return (
    <span className="research-refs">
      {label}:{' '}
      {ids.map((id, i) => (
        <span key={id}>
          {i > 0 && ', '}
          <a href={`#evidence-${id}`}>{id}</a>
        </span>
      ))}
    </span>
  )
}

function Plan({ plan }) {
  const s = plan.scope
  const chips = []
  if (s.team_label) chips.push(s.team_label)
  if (s.player_label) chips.push(s.player_label)
  if (s.phase) chips.push(PHASE_LABEL[s.phase] || s.phase)
  if (s.period_label) chips.push(s.period_label.charAt(0).toUpperCase() + s.period_label.slice(1))
  if (s.parameters?.wickets) chips.push(`${s.parameters.wickets}+ wickets`)
  if (s.parameters?.split_date) chips.push(`Split at ${s.parameters.split_date.slice(0, 4)}`)
  return (
    <section className="dash-card research-plan" aria-label="Plan">
      <h4 className="dna-section-title">Plan · {plan.study_label}</h4>
      <p className="dna-footnote">
        Planned {plan.planned_by === 'ai' ? 'with AI help (study choice only; every tool and number is deterministic)' : 'deterministically'} · budget{' '}
        {plan.budget.max_tool_calls} tool calls, {plan.budget.max_seconds} s
      </p>
      <div className="scope-chips" aria-label="Scope">
        {chips.map((c) => (
          <span className="scope-chip" key={c}>{c}</span>
        ))}
      </div>
      {s.notes?.map((n) => (
        <p className="research-note" key={n}>{n}</p>
      ))}

      <h5 className="research-subtitle">Hypotheses</h5>
      <ol className="research-hypotheses">
        {plan.hypotheses.map((h) => (
          <li key={h.id}>
            <span className="research-evidence-id">{h.id}</span> {h.statement}
            <span className="research-needs">Needs: {h.evidence_required.join('; ')}</span>
          </li>
        ))}
      </ol>

      <h5 className="research-subtitle">Steps</h5>
      <ol className="research-steps" aria-label="Steps">
        {plan.steps.map((st) => (
          <li key={st.id} className={`research-step step-${st.status}`}>
            <span className="research-evidence-id">{st.id}</span>
            <span className="research-step-body">
              <span className="research-step-tool">{TOOL_LABEL[st.tool] || st.tool}</span>
              <span className="research-step-purpose">
                {st.purpose}
                {st.depends_on.length > 0 && ` · after ${st.depends_on.join(', ')}`}
                {st.output_summary && ` · ${st.output_summary}`}
                {st.error && ` · ${st.error}`}
              </span>
            </span>
            <span className="research-step-status">
              {STEP_STATUS[st.status] || st.status}
              {st.duration_ms !== null && st.duration_ms !== undefined && ` · ${fmtMs(st.duration_ms)}`}
            </span>
          </li>
        ))}
      </ol>
      <details className="research-stopping">
        <summary>Stopping conditions</summary>
        <ul>
          {plan.stopping_conditions.map((c) => (
            <li key={c}>{c}</li>
          ))}
        </ul>
      </details>
    </section>
  )
}

function Example({ ex }) {
  if (ex.kind === 'player') {
    return (
      <li className="dash-card research-example">
        <PlayerLine playerId={ex.player_id} name={ex.title} sub={ex.detail} />
      </li>
    )
  }
  return (
    <li className="dash-card research-example">
      <div className="research-example-head">
        {ex.kind === 'team' ? <TeamPill teamId={ex.team_id} name={ex.title} /> : <strong>{ex.title}</strong>}
        {ex.match_id && <MatchLink matchId={ex.match_id} />}
      </div>
      {ex.detail && <p className="finding-evidence">{ex.detail}</p>}
    </li>
  )
}

function Suggestions({ report, onAsk }) {
  if (!report.suggestions?.length) return null
  return (
    <div className="research-suggestions">
      <span className="research-subtitle">Try</span>
      {report.suggestions.map((s) =>
        onAsk ? (
          <button type="button" className="follow-up-chip" key={s} onClick={() => onAsk(s)}>
            {s}
          </button>
        ) : (
          <span className="follow-up-chip" key={s}>{s}</span>
        )
      )}
    </div>
  )
}

export default function ResearchReportView({ report, visualizations, onAsk }) {
  const m = report.metrics
  const evidence = report.evidence || []
  const supporting = evidence.filter((e) => e.direction !== 'contradicts')
  const counter = evidence.filter((e) => e.direction === 'contradicts')

  return (
    <div className="dash research-report">
      <section className="dash-card research-hero" aria-label="Research question">
        <span className="finding-area">Research report</span>
        <h3 className="research-question">{report.question}</h3>
        <div className="research-badges">
          <span className={`badge research-status status-${report.status}`}>{STATUS_LABEL[report.status] || report.status}</span>
          {m && m.tool_calls > 0 && <span className="badge">{m.tool_calls} tool calls</span>}
          {m && m.tool_calls_failed > 0 && <span className="badge research-warn">{m.tool_calls_failed} failed</span>}
          {m && <span className="badge">{fmtMs(m.total_ms)}</span>}
          {m && (
            <span className="badge">
              {m.llm_calls === 0 ? 'No AI used' : report.ai_summary ? 'AI summary added' : `AI called ${m.llm_calls}× · not used`}
            </span>
          )}
          {m?.budget_exhausted && <span className="badge research-warn">Budget reached</span>}
        </div>
        <p className="research-executive">{report.executive_finding}</p>
        {report.ai_summary && (
          <p className="research-ai-summary">
            <span className="answer-text-label">AI summary · every number checked against the evidence</span>
            {report.ai_summary}
          </p>
        )}
      </section>

      {!report.plan ? (
        <Suggestions report={report} onAsk={onAsk} />
      ) : (
        <>
          <Plan plan={report.plan} />

          <section className="research-section" aria-label="Findings">
            <h4 className="dna-section-title">Findings by hypothesis</h4>
            <ul className="finding-list">
              {report.findings.map((f) => (
                <li key={f.hypothesis_id} className={`dash-card finding-card research-finding finding-${f.verdict}`}>
                  <div className="finding-head">
                    <span className="finding-area">{f.hypothesis_id}</span>
                    <h5 className="finding-title">{f.statement}</h5>
                    <VerdictBadge verdict={f.verdict} />
                  </div>
                  <p className="research-finding-summary">{f.summary}</p>
                  {f.interpretation && <p className="finding-evidence">{f.interpretation}</p>}
                  {f.limitation && <p className="dna-footnote">{f.limitation}</p>}
                  <p className="dna-footnote">
                    <EvidenceRefs ids={f.supporting} label="Supporting" />
                    {f.supporting.length > 0 && f.counter.length > 0 && ' · '}
                    <EvidenceRefs ids={f.counter} label="Counter" />
                  </p>
                </li>
              ))}
            </ul>
          </section>

          <section className="research-section" aria-label="Supporting metrics">
            <h4 className="dna-section-title">Supporting metrics</h4>
            {supporting.length ? (
              <ul className="research-evidence-list">
                {supporting.map((e) => (
                  <EvidenceItem key={e.id} e={e} />
                ))}
              </ul>
            ) : (
              <EmptyResult>No evidence supported the hypotheses — checked, not skipped.</EmptyResult>
            )}
          </section>

          <section className="research-section" aria-label="Counter-evidence">
            <h4 className="dna-section-title">Counter-evidence</h4>
            {counter.length ? (
              <ul className="research-evidence-list">
                {counter.map((e) => (
                  <EvidenceItem key={e.id} e={e} />
                ))}
              </ul>
            ) : (
              <EmptyResult>Every check pointed the same way — no counter-evidence was found.</EmptyResult>
            )}
          </section>

          {report.chart_refs?.length > 0 && (
            <section className="research-section" aria-label="Charts">
              <h4 className="dna-section-title">Charts</h4>
              <DashCharts visualizations={visualizations} order={report.chart_refs} />
            </section>
          )}

          {report.examples?.length > 0 && (
            <section className="research-section" aria-label="Examples">
              <h4 className="dna-section-title">Examples</h4>
              <ul className="research-examples">
                {report.examples.map((ex, i) => (
                  <Example key={`${ex.kind}-${ex.match_id || ex.player_id || ex.team_id || i}`} ex={ex} />
                ))}
              </ul>
            </section>
          )}

          {report.limitations?.length > 0 && (
            <section className="dash-card research-section" aria-label="Limitations">
              <h4 className="dna-section-title">Limitations</h4>
              <ul className="research-limitations">
                {report.limitations.map((l) => (
                  <li key={l}>{l}</li>
                ))}
              </ul>
            </section>
          )}

          {report.synthesis?.length > 0 && (
            <section className="dash-card research-section" aria-label="Synthesis">
              <h4 className="dna-section-title">Synthesis</h4>
              <ul className="research-synthesis">
                {report.synthesis.map((s, i) => (
                  <li key={i} className={`synthesis-${s.kind}`}>
                    <span className={`synthesis-tag tag-${s.kind}`}>{KIND_LABEL[s.kind] || s.kind}</span>
                    <span>
                      {s.text} <EvidenceRefs ids={s.evidence_ids} label="Evidence" />
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {m && (
            <details className="dash-card career-method">
              <summary>Run details</summary>
              <div className="research-metrics">
                <StatTile label="Tool calls" value={m.tool_calls} />
                <StatTile label="Expensive operations" value={m.expensive_operations} />
                <StatTile label="Matches analysed fresh" value={fmtNum(m.matches_rebuilt)} title="Match analyses built in this run (the rest came from the cache)" />
                <StatTile label="AI calls" value={m.llm_calls} />
                <StatTile label="Deterministic time" value={fmtMs(m.deterministic_ms)} />
                <StatTile label="AI time" value={fmtMs(m.llm_ms)} />
              </div>
            </details>
          )}
        </>
      )}
    </div>
  )
}
