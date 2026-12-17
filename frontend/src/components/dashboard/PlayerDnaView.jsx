import { useState } from 'react'
import PlayerAvatar from '../player/PlayerAvatar'
import { formatStat } from '../../utils/statFormat'
import ArchetypeCard from './ArchetypeCard'
import { DashCharts } from './common'
import { dnaValue, ordinal } from './dnaFormat'
import { EmptyResult, PlayerLine } from './primitives'
import './dashboard.css'

/**
 * Phase 15 -- Player DNA. Every value, percentile, similarity and sentence shown is
 * the backend's (`dna.model.DnaReport` / `DnaComparison`); nothing is computed here.
 * A similarity is never shown without its explanation.
 */

const ROLE_NOUN = { batting: 'batters', bowling: 'bowlers' }
const GROUP_ORDER = ['Scoring', 'Consistency', 'Control', 'Wicket-taking', 'Phase profile', 'Usage']


/** A dimension's position among qualified players: a meter with the median marked. */
function PercentileMeter({ percentile, label }) {
  if (percentile === null || percentile === undefined) return <span className="dna-meter dna-meter-empty" aria-hidden="true" />
  return (
    <span className="dna-meter" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(percentile)} aria-label={`${label}: ${ordinal(percentile)} percentile`}>
      <span className="dna-meter-fill" style={{ width: `${Math.max(2, percentile)}%` }} />
      <span className="dna-meter-median" />
    </span>
  )
}

function DimensionRow({ dim }) {
  return (
    <li className="dna-dim" title={dim.definition}>
      <span className="dna-dim-label">{dim.label}</span>
      <span className="dna-dim-value">
        {dim.value === null ? '—' : dnaValue(dim.value)}
        <small> {dim.unit}</small>
      </span>
      <PercentileMeter percentile={dim.percentile} label={dim.label} />
      <span className="dna-dim-pct">{dim.percentile === null ? (dim.missing_reason ? 'n/a' : '—') : dim.standing}</span>
      {dim.value === null && dim.missing_reason && <span className="dna-dim-missing">Not enough data: {dim.missing_reason}.</span>}
    </li>
  )
}

export function DnaDimensions({ dna }) {
  const groups = GROUP_ORDER.map((g) => ({ g, dims: dna.dimensions.filter((d) => d.group === g) })).filter((x) => x.dims.length)
  return (
    <div className="dna-groups">
      {groups.map(({ g, dims }) => (
        <section className="dash-card dna-group" key={g} aria-label={g}>
          <h4>{g}</h4>
          <ul className="dna-dims">
            {dims.map((d) => (
              <DimensionRow key={d.key} dim={d} />
            ))}
          </ul>
        </section>
      ))}
    </div>
  )
}

/** The explanation that must travel with every similarity. */
export function SimilarityExplanation({ sim, nameA, compact }) {
  return (
    <div className="dna-why">
      <p className="dna-why-text">{sim.explanation}</p>
      {!compact && sim.shared_traits.length > 0 && (
        <>
          <span className="dna-kicker">Why they're similar</span>
          <ul className="dna-contrasts">
            {sim.shared_traits.map((t) => (
              <li key={t.key}>{t.text}</li>
            ))}
          </ul>
        </>
      )}
      {!compact && sim.differences.length > 0 && (
        <>
          <span className="dna-kicker">Where they differ</span>
          <ul className="dna-contrasts">
            {sim.differences.map((t) => (
              <li key={t.key}>{t.text}</li>
            ))}
          </ul>
        </>
      )}
      <p className="dna-footnote">
        Similarity {sim.similarity.toFixed(2)} = cosine of {nameA ? `${nameA}'s and ${sim.display_name}'s` : 'the two'} standardized DNA
        over {sim.shared_dimensions} of {sim.total_dimensions} dimensions (1 = same profile shape, 0 = unrelated, −1 = opposite); typical gap{' '}
        {sim.typical_gap.toFixed(2)} standard deviations per dimension. A style match, not a rating.
      </p>
    </div>
  )
}

function SimilarPlayers({ list, dna, onCompare }) {
  const [open, setOpen] = useState(null)
  if (!list?.length) return null
  return (
    <section className="dna-similar" aria-label="Most similar players">
      <h4 className="dna-section-title">Most similar {ROLE_NOUN[dna.role]}</h4>
      <ol className="dna-similar-list">
        {list.map((s) => (
          <li className="dash-card dna-similar-card" key={s.player_id}>
            <div className="dna-similar-head">
              <PlayerLine playerId={s.player_id} name={s.display_name} size={40} sub={s.shared_traits.map((t) => t.label).join(' · ') || 'Close to average on most dimensions'} />
              <span className="dna-score" aria-label={`Similarity ${s.similarity.toFixed(2)}`}>
                <strong>{s.similarity.toFixed(2)}</strong>
                <small>similarity</small>
              </span>
            </div>
            <SimilarityExplanation sim={s} nameA={dna.display_name} compact={open !== s.player_id} />
            <div className="dna-similar-actions">
              <button type="button" className="btn-secondary" aria-expanded={open === s.player_id} onClick={() => setOpen(open === s.player_id ? null : s.player_id)}>
                {open === s.player_id ? 'Hide evidence' : 'Why similar?'}
              </button>
              {onCompare && (
                <button type="button" className="btn-secondary" onClick={() => onCompare(s, dna.role)}>
                  Compare DNA
                </button>
              )}
            </div>
          </li>
        ))}
      </ol>
    </section>
  )
}

/** One player's DNA (Player page / Ask "players similar to X"). */
export default function PlayerDnaView({ report, visualizations, onCompare }) {
  const roles = Object.keys(report.dna)
  const eligibleRoles = roles.filter((r) => report.dna[r].eligible)
  const initial = (report.primary_role && report.dna[report.primary_role] ? report.primary_role : eligibleRoles[0]) || roles[0]
  const [role, setRole] = useState(initial)
  const dna = report.dna[role]
  const topDims = dna.eligible
    ? [...dna.dimensions].filter((d) => d.z !== null).sort((a, b) => Math.abs(b.z) - Math.abs(a.z)).slice(0, 3)
    : []

  return (
    <div className="dash dna-view">
      <section className="dash-card profile-hero">
        <PlayerAvatar playerId={report.player_id} name={report.display_name} size={104} />
        <div className="profile-hero-body">
          <h3 className="profile-name">{report.display_name}</h3>
          <p className="cmp-role">Player DNA · {role} · IPL</p>
          <div className="profile-status">
            <span className="scope-chip">{formatStat(dna.sample)} {role === 'batting' ? 'balls faced' : 'legal balls bowled'}</span>
            {dna.eligible && <span className="scope-chip">vs {dna.population_size} qualified {ROLE_NOUN[role]}</span>}
          </div>
        </div>
        {topDims.length > 0 && (
          <div className="profile-headline">
            {topDims.map((d) => (
              <div className="headline-badge headline-badge-lg dna-headline" key={d.key} title={`${d.definition} ${ordinal(d.percentile)} percentile.`}>
                <span className="headline-value">{dnaValue(d.value)}</span>
                <span className="headline-label">{d.label}</span>
                <span className="dna-headline-standing">{d.standing}</span>
              </div>
            ))}
          </div>
        )}
      </section>

      {roles.length > 1 && (
        <div className="dash-tabs" role="tablist" aria-label="DNA role">
          {roles.map((r) => (
            <button key={r} role="tab" type="button" aria-selected={r === role} className={`dash-tab ${r === role ? 'active' : ''}`} onClick={() => setRole(r)}>
              {r === 'batting' ? 'Batting DNA' : 'Bowling DNA'}
            </button>
          ))}
        </div>
      )}

      {!dna.eligible ? (
        <EmptyResult>{dna.eligibility_reason} A style profile from a smaller sample would be noise, so none is shown.</EmptyResult>
      ) : (
        <>
          <ArchetypeCard membership={report.archetypes?.[role]} />
          {dna.traits.length > 0 ? (
            <section className="dash-card dna-traits" aria-label="What stands out">
              <h4 className="dna-section-title">What stands out</h4>
              <ul>
                {dna.traits.map((t) => (
                  <li key={t}>{t}</li>
                ))}
              </ul>
            </section>
          ) : (
            <EmptyResult>Close to the qualified {ROLE_NOUN[role]}' average on every dimension — no single trait stands out.</EmptyResult>
          )}
          <DnaDimensions dna={dna} />
          <DashCharts visualizations={visualizations} order={[`dna_${role}`]} />
          <SimilarPlayers list={report.similar?.[role]} dna={dna} onCompare={onCompare} />
        </>
      )}

      {report.method?.length > 0 && (
        <details className="dash-card career-method">
          <summary>How Player DNA is calculated</summary>
          <ul>
            {report.method.map((m) => (
              <li key={m}>{m}</li>
            ))}
          </ul>
        </details>
      )}
    </div>
  )
}
