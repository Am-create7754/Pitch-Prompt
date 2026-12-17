import { dnaValue } from './dnaFormat'
import { EmptyResult, PlayerLine } from './primitives'
import './dashboard.css'

/**
 * Phase 16 cross-feature answer: players similar to X (Phase 15) who are stronger
 * in X's weakest (or a named) area. Every row shows the similarity, both values and
 * the gap -- nothing is scored here.
 */
export default function StrongerSearchView({ search }) {
  const label = search.target_dimension_label
  return (
    <div className="dash stronger-view">
      <section className="dash-card stronger-head" aria-label="Search">
        <span className="dna-kicker">Similar to {search.display_name}, but stronger on</span>
        <h4 className="arch-name">{label || 'the weakest area'}</h4>
        {label && search.subject_value !== null && (
          <p className="stronger-subject">
            {search.display_name}: <strong>{dnaValue(search.subject_value)}</strong>
            {search.target && <span className="stronger-flag"> · a {search.target.strength} weakness</span>}
          </p>
        )}
        {search.note && <p className="stronger-note">{search.note}</p>}
      </section>

      {search.candidates.length > 0 ? (
        <ol className="dna-similar-list" aria-label="Stronger similar players">
          {search.candidates.map((c) => (
            <li className="dash-card dna-similar-card" key={c.player_id}>
              <div className="dna-similar-head">
                <PlayerLine playerId={c.player_id} name={c.display_name} size={40} sub={`${label}: ${dnaValue(c.value)} vs ${dnaValue(search.subject_value)}`} />
                <span className="dna-score" aria-label={`Similarity ${c.similarity.toFixed(2)}`}>
                  <strong>{c.similarity.toFixed(2)}</strong>
                  <small>similarity</small>
                </span>
              </div>
              <p className="dna-why-text">{c.explanation}</p>
            </li>
          ))}
        </ol>
      ) : (
        search.target_dimension_label && <EmptyResult>No player in the {search.pool_size} most similar is clearly stronger on this.</EmptyResult>
      )}
      <p className="dna-footnote">
        Searched the {search.pool_size} most similar {search.role === 'batting' ? 'batters' : 'bowlers'} by Player DNA; “stronger” means at least half a standard deviation better on this dimension.
      </p>
    </div>
  )
}
