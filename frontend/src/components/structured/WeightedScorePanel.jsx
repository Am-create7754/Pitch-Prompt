import './structured.css'

/** Phase 11 requirement 17: "weights must remain visible... never present the
 * weighted result as universal truth." Always shows the actual profile used and
 * the normalization note alongside the scores -- never a bare number. */
export default function WeightedScorePanel({ weightedScore }) {
  const entities = Object.keys(weightedScore.scores)
  return (
    <div className="weighted-score-panel">
      <h3>Result under your selected weighting</h3>
      <p className="weighted-profile-line">
        Profile "{weightedScore.profile.name}": {Object.entries(weightedScore.profile.weights).map(([k, v]) => `${k} ${Math.round(v * 100)}%`).join(', ')}
      </p>
      <div className="weighted-bars">
        {entities.map((e) => (
          <div className="weighted-bar-row" key={e}>
            <span className="weighted-bar-label">{e}</span>
            <div className="weighted-bar-track">
              <div className="weighted-bar-fill" style={{ width: `${Math.round(weightedScore.scores[e] * 100)}%` }} />
            </div>
            <span className="weighted-bar-value">{Math.round(weightedScore.scores[e] * 100)}</span>
          </div>
        ))}
      </div>
      <p className="normalization-note">{weightedScore.normalization_note}</p>
    </div>
  )
}
