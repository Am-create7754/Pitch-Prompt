import { useState } from 'react'
import { StrengthBadge, SampleSizeBadge, QualificationBadge } from './Badges'
import './evidence.css'

function EvidenceRow({ evidence }) {
  if (!evidence) return null
  return (
    <div className="evidence-row">
      <span className="evidence-row-label">
        {evidence.evidence_type.replace(/_/g, ' ').toLowerCase()}
        {evidence.significance ? ` — ${evidence.significance}` : ''}
      </span>
      <span className="evidence-row-meta">
        <SampleSizeBadge sampleSize={evidence.sample_size} />
        <QualificationBadge qualified={evidence.qualification_met} />
      </span>
    </div>
  )
}

/**
 * The signature "Why this conclusion?" interaction (Phase 11 requirement 13).
 * Opens to show: supporting evidence (with sample size / qualification), the
 * counter-evidence Phase 10 already preserved (never re-asked of the AI provider --
 * it already exists), and any limitations. Never invents anything the backend
 * `Claim` doesn't already carry.
 */
export default function ClaimCard({ claim, evidenceById, defaultOpen = false, hideStatement = false }) {
  const [open, setOpen] = useState(defaultOpen)
  const evidenceItems = (claim.evidence_ids || []).map((id) => evidenceById[id]).filter(Boolean)
  const counterItems = (claim.counter_evidence_ids || []).map((id) => evidenceById[id]).filter(Boolean)

  return (
    <div className={`claim-card strength-${claim.strength}`}>
      {!hideStatement && <p className="claim-statement">{claim.statement}</p>}
      <div className="claim-badges">
        <StrengthBadge strength={claim.strength} />
      </div>
      <button className="why-toggle" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        <span className="chevron" aria-hidden="true">
          ›
        </span>
        Why this conclusion?
      </button>
      {open && (
        <div className="why-panel">
          {evidenceItems.length > 0 && (
            <>
              <p className="why-section-title">Supporting evidence</p>
              {evidenceItems.map((e) => (
                <EvidenceRow key={e.evidence_id} evidence={e} />
              ))}
            </>
          )}
          {counterItems.length > 0 && (
            <div className="counter-evidence">
              <p className="why-section-title">Counter-evidence</p>
              {counterItems.map((e) => (
                <EvidenceRow key={e.evidence_id} evidence={e} />
              ))}
            </div>
          )}
          {claim.limitations?.length > 0 && (
            <>
              <p className="why-section-title">Limitations</p>
              <ul className="limitations-list">
                {claim.limitations.map((l, i) => (
                  <li key={i}>{l}</li>
                ))}
              </ul>
            </>
          )}
          {evidenceItems.length === 0 && counterItems.length === 0 && !claim.limitations?.length && (
            <p className="why-section-title">No further evidence recorded for this claim.</p>
          )}
        </div>
      )}
    </div>
  )
}
