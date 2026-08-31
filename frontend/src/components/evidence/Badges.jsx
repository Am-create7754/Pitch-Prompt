import './evidence.css'

const STRENGTH_LABEL = { strong: 'Strong evidence', moderate: 'Moderate evidence', limited: 'Limited evidence' }

/** Never a fabricated confidence percentage (CLAUDE.md rules 17/19) -- always one of
 * three qualitative labels, color AND text (never color alone -- accessibility
 * requirement 34). */
export function StrengthBadge({ strength }) {
  return (
    <span className={`badge badge-strength badge-${strength}`}>
      <span className="badge-dot" aria-hidden="true" />
      {STRENGTH_LABEL[strength] || strength}
    </span>
  )
}

export function SampleSizeBadge({ sampleSize }) {
  if (sampleSize === null || sampleSize === undefined) return null
  const small = sampleSize < 20
  return <span className={`badge badge-sample ${small ? 'badge-sample-small' : ''}`}>sample: {sampleSize}</span>
}

export function QualificationBadge({ qualified }) {
  if (qualified === null || qualified === undefined) return null
  return (
    <span className={`badge ${qualified ? 'badge-qualified' : 'badge-unqualified'}`}>
      {qualified ? 'meets qualification' : 'below qualification threshold'}
    </span>
  )
}

export function RouteBadge({ route }) {
  return <span className={`badge badge-route badge-route-${route}`}>{route}</span>
}
