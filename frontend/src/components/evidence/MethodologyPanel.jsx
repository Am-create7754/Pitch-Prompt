import './evidence.css'

/** Phase 11 requirement 53: "the user should be able to understand how a conclusion
 * was produced" -- renders exactly the `methodology`/`limitations` strings the
 * backend already composed, never a re-explanation generated in the browser. */
export default function MethodologyPanel({ methodology, limitations }) {
  if (!methodology?.length && !limitations?.length) return null
  return (
    <div className="methodology-panel">
      {methodology?.length > 0 && (
        <>
          <strong>Methodology</strong>
          <ul>
            {methodology.map((m, i) => (
              <li key={i}>{m}</li>
            ))}
          </ul>
        </>
      )}
      {limitations?.length > 0 && (
        <>
          <strong>Limitations</strong>
          <ul>
            {limitations.map((l, i) => (
              <li key={i}>{l}</li>
            ))}
          </ul>
        </>
      )}
    </div>
  )
}
