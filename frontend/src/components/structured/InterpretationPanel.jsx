import { useState } from 'react'

/**
 * How a loosely-worded question was understood (`response.interpretation`, from the
 * backend's `understanding` layer). Every option is a canonical question the backend
 * already verified it understands with high confidence -- choosing one simply asks
 * it, so it goes back through the normal deterministic pipeline. Nothing here
 * interprets or computes anything itself.
 */

function OptionList({ options, onAsk, label }) {
  if (!options?.length) return null
  return (
    <ul className="interp-options" aria-label={label}>
      {options.map((o) => (
        <li key={o.question}>
          <button type="button" className="interp-option" onClick={() => onAsk?.(o.question)} disabled={!onAsk}>
            <span className="interp-option-label">{o.label}</span>
            <span className="interp-option-question">“{o.question}”</span>
          </button>
        </li>
      ))}
    </ul>
  )
}

function Unavailable({ reasons }) {
  if (!reasons?.length) return null
  return (
    <div className="interp-unavailable" role="note">
      <span className="interp-kicker">Not in the data</span>
      <ul>
        {reasons.map((r) => (
          <li key={r}>{r}</li>
        ))}
      </ul>
    </div>
  )
}

/** MEDIUM: shown under the answer -- the reading that was executed, every assumption
 * made, and a Yes / Not quite check. "Not quite" offers the other grounded readings. */
export function InterpretationNote({ interpretation, onAsk }) {
  const [state, setState] = useState('asking') // asking | confirmed | revising
  const reading = interpretation.interpreted_as || interpretation.canonical_question
  return (
    <section className="interp-note" aria-label="How your question was interpreted">
      <p className="interp-reading">
        <span className="interp-kicker">I interpreted your question as</span>{' '}
        <span className="interp-reading-text">{reading}</span>
      </p>
      {interpretation.assumptions?.length > 0 && (
        <ul className="interp-assumptions">
          {interpretation.assumptions.map((a) => (
            <li key={a}>{a}</li>
          ))}
        </ul>
      )}
      {state === 'asking' && (
        <div className="interp-actions" role="group" aria-label="Is this what you meant?">
          <span>Is that right?</span>
          <button type="button" className="interp-btn" onClick={() => setState('confirmed')}>Yes</button>
          <button type="button" className="interp-btn interp-btn-secondary" onClick={() => setState('revising')}>Not quite</button>
        </div>
      )}
      {state === 'confirmed' && <p className="interp-thanks" role="status">Thanks — glad that's what you meant.</p>}
      {state === 'revising' && (
        <div className="interp-revise">
          {interpretation.options?.length > 0 ? (
            <>
              <span className="interp-kicker">Did you mean</span>
              <OptionList options={interpretation.options} onAsk={onAsk} label="Other readings" />
            </>
          ) : null}
          <p className="interp-hint">Or rephrase the question — naming the player, statistic, phase or season you mean helps most.</p>
        </div>
      )}
    </section>
  )
}

/** LOW / UNCLEAR (route `clarify`, or an unanswered question): nothing was executed.
 * States what isn't in the data, what's needed, and the grounded readings to pick. */
export function Clarification({ interpretation, onAsk }) {
  const heading = interpretation.options?.length
    ? (interpretation.unavailable?.length ? 'The closest questions I can answer' : 'Did you mean')
    : null
  return (
    <section className="interp-clarify" aria-label="Clarification">
      <Unavailable reasons={interpretation.unavailable} />
      {interpretation.needed && <p className="interp-needed">{interpretation.needed}</p>}
      {heading && <span className="interp-kicker">{heading}</span>}
      <OptionList options={interpretation.options} onAsk={onAsk} label={heading || 'Options'} />
      {interpretation.assumptions?.length > 0 && (
        <ul className="interp-assumptions">
          {interpretation.assumptions.map((a) => (
            <li key={a}>{a}</li>
          ))}
        </ul>
      )}
    </section>
  )
}
