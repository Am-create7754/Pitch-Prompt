import PlayerAvatar from '../player/PlayerAvatar'
import { formatStat } from '../../utils/statFormat'
import { DashCharts } from './common'
import { SimilarityExplanation } from './PlayerDnaView'
import { dnaValue } from './dnaFormat'
import { EmptyResult } from './primitives'
import './dashboard.css'

const ROLE_NOUN = { batting: 'batters', bowling: 'bowlers' }

function Side({ dna }) {
  return (
    <article className="dash-card cmp-card" aria-label={dna.display_name}>
      <PlayerAvatar playerId={dna.player_id} name={dna.display_name} size={72} />
      <h3 className="cmp-name">{dna.display_name}</h3>
      <p className="cmp-role">
        {dna.role === 'batting' ? 'Batting' : 'Bowling'} DNA · {formatStat(dna.sample)} {dna.role === 'batting' ? 'balls faced' : 'legal balls'}
      </p>
    </article>
  )
}

function cell(dim) {
  if (!dim || dim.value === null) return '—'
  return (
    <>
      {dnaValue(dim.value)}
      {dim.standing && <small className="dna-cell-standing">{dim.standing}</small>}
    </>
  )
}

/** Phase 15: two players' DNA of the same role, with the explained similarity. */
export default function DnaCompareView({ comparison, visualizations }) {
  const { a, b, similarity: sim, role } = comparison
  const byKey = (dna) => Object.fromEntries(dna.dimensions.map((d) => [d.key, d]))
  const da = byKey(a)
  const db = byKey(b)

  return (
    <div className="dash dna-view dna-compare">
      <div className="cmp-header">
        <Side dna={a} />
        <div className="vs-badge" aria-hidden="true">VS</div>
        <Side dna={b} />
      </div>

      {sim ? (
        <section className="dash-card dna-sim-panel" aria-label="Similarity">
          <div className="dna-sim-score">
            <strong>{sim.similarity.toFixed(2)}</strong>
            <span>style similarity</span>
          </div>
          <SimilarityExplanation sim={sim} nameA={a.display_name} />
        </section>
      ) : (
        <EmptyResult>{comparison.note || 'These two players can’t be compared on this DNA.'}</EmptyResult>
      )}

      <div className="dash-card dash-table-card">
        <table className="dash-table dna-table">
          <caption className="sr-only">
            {role} DNA: {a.display_name} vs {b.display_name}
          </caption>
          <thead>
            <tr>
              <th scope="col">Dimension</th>
              <th scope="col">{a.display_name}</th>
              <th scope="col">{b.display_name}</th>
              <th scope="col">Qualified median</th>
            </tr>
          </thead>
          <tbody>
            {a.dimensions.map((d) => (
              <tr key={d.key} title={d.definition}>
                <th scope="row">
                  {d.label}
                  <small className="dna-unit"> {d.unit}</small>
                </th>
                <td>{cell(da[d.key])}</td>
                <td>{cell(db[d.key])}</td>
                <td>{d.population_median === null ? '—' : dnaValue(d.population_median)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="dash-footnote">
          Percentiles are among {a.population_size} qualified {ROLE_NOUN[role]}: a position in the distribution, not a rating (a low economy percentile is economical).
        </p>
      </div>

      <DashCharts visualizations={visualizations} />
    </div>
  )
}
