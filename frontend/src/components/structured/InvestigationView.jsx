import ChartRenderer from '../charts/ChartRenderer'
import ClaimCard from '../evidence/ClaimCard'
import './structured.css'

/** Renders an `investigation.models.InvestigationResult` (Phase 9). `Finding` uses
 * slightly different field names than Phase 10's `Claim` (`claim` not `statement`,
 * a single `limitations` string not a list) -- adapted here rather than changing
 * either backend contract to match the other. */
export default function InvestigationView({ investigation, visualizations }) {
  const evidenceById = Object.fromEntries((investigation.evidence || []).map((e) => [e.evidence_id, e]))
  // Phase 9 may recommend the same spec_type more than once (e.g. from different
  // findings) -- dedupe here so the chart renders once, not once per recommendation.
  const uniqueRecommendations = Object.values(
    Object.fromEntries((investigation.visualization_recommendations || []).map((rec) => [rec.spec_type, rec]))
  )

  return (
    <div className="investigation-view">
      <div className="investigation-meta">
        <span>{investigation.investigation_type.replace(/_/g, ' ')}</span>
        {investigation.team_focus && <span>· focus: {investigation.team_focus}</span>}
        {investigation.match_id && <span>· match {investigation.match_id}</span>}
      </div>
      <div className="verdict-panel">
        <p className="verdict-text">{investigation.conclusion}</p>
      </div>
      {investigation.findings?.map((f) => (
        <ClaimCard
          key={f.finding_id}
          claim={{
            claim_id: f.finding_id,
            statement: f.claim,
            strength: f.strength,
            evidence_ids: f.evidence_ids,
            counter_evidence_ids: [],
            limitations: f.limitations ? [f.limitations] : [],
          }}
          evidenceById={evidenceById}
        />
      ))}
      {uniqueRecommendations.map(
        (rec) =>
          visualizations?.[rec.spec_type] && (
            <ChartRenderer key={rec.spec_type} spec={visualizations[rec.spec_type]} title={rec.title} />
          )
      )}
      {investigation.limitations?.length > 0 && (
        <div className="methodology-panel">
          <strong>Limitations</strong>
          <ul>
            {investigation.limitations.map((l, i) => (
              <li key={i}>{l}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}
