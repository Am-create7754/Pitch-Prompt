import { dnaValue } from './dnaFormat'
import { PlayerLine } from './primitives'
import './dashboard.css'

/**
 * Phase 16 -- a data-discovered archetype. The name, factor scores, defining
 * features and exemplar players all come from the backend clustering
 * (`dna.archetypes`); nothing is labelled or computed here.
 */

const RANGE = 2 // factor meters span -2..+2 standard deviations

/** A factor score as a bar growing left or right from the qualified average. */
function FactorMeter({ factor }) {
  const clipped = Math.max(-RANGE, Math.min(RANGE, factor.score))
  const width = (Math.abs(clipped) / RANGE) * 50
  const sign = factor.score >= 0 ? '+' : '−'
  return (
    <li className="arch-factor">
      <span className="arch-factor-label">{factor.label}</span>
      <span
        className="arch-meter"
        role="meter"
        aria-valuemin={-RANGE}
        aria-valuemax={RANGE}
        aria-valuenow={Number(factor.score.toFixed(2))}
        aria-label={`${factor.label}: ${sign}${Math.abs(factor.score).toFixed(2)} standard deviations from the qualified average`}
      >
        <span className={`arch-meter-fill ${factor.score >= 0 ? 'pos' : 'neg'}`} style={factor.score >= 0 ? { left: '50%', width: `${width}%` } : { right: '50%', width: `${width}%` }} />
        <span className="arch-meter-zero" />
      </span>
      <span className="arch-factor-value">
        {sign}
        {Math.abs(factor.score).toFixed(2)}
      </span>
    </li>
  )
}

/** The archetype itself: what defines it, in numbers. */
export function ArchetypeBody({ archetype, showExemplars = true }) {
  const noun = archetype.role === 'batting' ? 'batters' : 'bowlers'
  return (
    <>
      <ul className="arch-factors" aria-label="Factor scores">
        {archetype.factors.map((f) => (
          <FactorMeter key={f.key} factor={f} />
        ))}
      </ul>
      {archetype.defining_features.length > 0 && (
        <>
          <span className="dna-kicker">Defining numbers</span>
          <ul className="dna-contrasts">
            {archetype.defining_features.slice(0, 4).map((f) => (
              <li key={f.key}>
                {f.label}: members average {dnaValue(f.members_mean)} {f.unit} vs a qualified {noun}' median of {dnaValue(f.population_median)} ({f.direction} average)
              </li>
            ))}
          </ul>
        </>
      )}
      {showExemplars && archetype.exemplars.length > 0 && (
        <>
          <span className="dna-kicker">Closest to the centre</span>
          <ul className="arch-exemplars">
            {archetype.exemplars.map((e) => (
              <li key={e.player_id}>
                <PlayerLine playerId={e.player_id} name={e.display_name} size={28} />
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  )
}

/** A player's archetype: which one, how clearly, and why. */
export default function ArchetypeCard({ membership }) {
  if (!membership) return null
  const a = membership.archetype
  return (
    <section className="dash-card arch-card" aria-label={`Archetype: ${a.name}`}>
      <div className="arch-head">
        <span className="dna-kicker">Archetype</span>
        <h4 className="arch-name">{a.name}</h4>
        <span className={`arch-fit ${membership.clear ? 'clear' : 'between'}`}>{membership.clear ? 'Clear fit' : `Also close to: ${membership.nearest_other}`}</span>
      </div>
      <p className="arch-fit-text">
        {membership.fit_text} One of {a.size} players in this archetype.
      </p>
      <ArchetypeBody archetype={a} />
    </section>
  )
}
