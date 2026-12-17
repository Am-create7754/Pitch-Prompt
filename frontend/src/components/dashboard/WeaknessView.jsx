import { StrengthBadge } from '../evidence/Badges'
import PlayerAvatar from '../player/PlayerAvatar'
import { formatStat } from '../../utils/statFormat'
import ArchetypeCard from './ArchetypeCard'
import { DashCharts } from './common'
import { dnaValue } from './dnaFormat'
import { EmptyResult } from './primitives'
import './dashboard.css'

/**
 * Phase 16 -- Weakness Hunter. Every finding shows the player's number, the
 * reference, the sample and (for tested findings) the adjusted p-value; the backend
 * only reports findings that clear its evidence thresholds (`dna.weakness`).
 */

const AREA_LABEL = { phase: 'Phase', profile: 'Profile', dismissal: 'Dismissals', matchup: 'Matchup' }

function FindingCard({ finding, onFindStronger }) {
  return (
    <li className={`dash-card finding-card finding-${finding.kind}`}>
      <div className="finding-head">
        <span className="finding-area">{AREA_LABEL[finding.area] || finding.area}</span>
        <h5 className="finding-title">{finding.title}</h5>
        <StrengthBadge strength={finding.strength} />
      </div>
      <div className="finding-numbers">
        <span>
          <strong>{dnaValue(finding.player_value)}</strong>
          <small> {finding.unit}</small>
        </span>
        <span className="finding-vs">vs</span>
        <span>
          <strong>{dnaValue(finding.reference_value)}</strong>
          <small> {finding.reference_label}</small>
        </span>
      </div>
      <p className="finding-evidence">{finding.evidence}</p>
      <p className="dna-footnote">
        Based on {formatStat(finding.sample)} {finding.sample_unit}
        {finding.p_value !== null && finding.p_value !== undefined && ` · adjusted p ${finding.p_value < 0.001 ? '< 0.001' : finding.p_value.toFixed(3)}`}
      </p>
      {onFindStronger && finding.kind === 'weakness' && finding.dimension_key && (
        <button type="button" className="btn-secondary" onClick={() => onFindStronger(finding)}>
          Similar players stronger here
        </button>
      )}
    </li>
  )
}

export default function WeaknessView({ report, visualizations, onFindStronger }) {
  const noun = report.role === 'batting' ? 'batting' : 'bowling'
  return (
    <div className="dash weakness-view">
      <section className="dash-card profile-hero">
        <PlayerAvatar playerId={report.player_id} name={report.display_name} size={88} />
        <div className="profile-hero-body">
          <h3 className="profile-name">{report.display_name}</h3>
          <p className="cmp-role">Strengths and weaknesses · {noun} · IPL</p>
        </div>
      </section>

      {!report.eligible ? (
        <EmptyResult>{report.eligibility_reason} Calling something a weakness from a smaller sample would be noise.</EmptyResult>
      ) : (
        <>
          <ArchetypeCard membership={report.archetype} />

          <section className="finding-section" aria-label="Weaknesses">
            <h4 className="dna-section-title">Weaknesses</h4>
            {report.weaknesses.length > 0 ? (
              <ul className="finding-list">
                {report.weaknesses.map((f) => (
                  <FindingCard key={`${f.area}-${f.title}`} finding={f} onFindStronger={onFindStronger} />
                ))}
              </ul>
            ) : (
              <EmptyResult>No area passed the evidence thresholds for a weakness — checked, not skipped (see below).</EmptyResult>
            )}
          </section>

          {report.strengths.length > 0 && (
            <section className="finding-section" aria-label="Strengths">
              <h4 className="dna-section-title">Strengths</h4>
              <ul className="finding-list">
                {report.strengths.map((f) => (
                  <FindingCard key={`${f.area}-${f.title}`} finding={f} />
                ))}
              </ul>
            </section>
          )}

          <DashCharts visualizations={visualizations} />

          <details className="dash-card career-method" open={report.weaknesses.length === 0}>
            <summary>What was checked, and how</summary>
            <ul>
              {report.checked.map((c) => (
                <li key={c}>Checked {c}.</li>
              ))}
              {report.method.map((m) => (
                <li key={m}>{m}</li>
              ))}
            </ul>
          </details>
        </>
      )}
    </div>
  )
}
