import { useState } from 'react'
import { ArchetypeBody } from './ArchetypeCard'
import { DashCharts } from './common'
import './dashboard.css'

/** Phase 16 -- every discovered archetype of a role, with what defines it. */
export default function ArchetypeCatalogView({ catalogs, visualizations }) {
  const [role, setRole] = useState(catalogs[0]?.role)
  const catalog = catalogs.find((c) => c.role === role) || catalogs[0]
  if (!catalog) return null
  const noun = catalog.role === 'batting' ? 'batters' : 'bowlers'
  const chosen = catalog.silhouette_by_k[catalog.k]

  return (
    <div className="dash archetype-catalog">
      {catalogs.length > 1 && (
        <div className="dash-tabs" role="tablist" aria-label="Role">
          {catalogs.map((c) => (
            <button key={c.role} role="tab" type="button" aria-selected={c.role === catalog.role} className={`dash-tab ${c.role === catalog.role ? 'active' : ''}`} onClick={() => setRole(c.role)}>
              {c.role === 'batting' ? 'Batting archetypes' : 'Bowling archetypes'}
            </button>
          ))}
        </div>
      )}
      <p className="arch-intro">
        {catalog.archetypes.length} archetypes discovered among {catalog.population_size} qualified {noun}. Names are generated from each group's
        measured centre, not assigned by hand. Mean silhouette {chosen?.toFixed(2)}: real tendencies with overlapping edges, not hard types.
      </p>
      <div className="arch-grid">
        {catalog.archetypes.map((a) => (
          <section className="dash-card arch-card" key={a.id} aria-label={a.name}>
            <div className="arch-head">
              <h4 className="arch-name">{a.name}</h4>
              <span className="arch-fit clear">{a.size} players</span>
            </div>
            <ArchetypeBody archetype={a} />
          </section>
        ))}
      </div>
      <DashCharts visualizations={visualizations} order={[`archetype_factors_${catalog.role}`]} />
      <details className="dash-card career-method">
        <summary>How archetypes are discovered</summary>
        <ul>
          {catalog.method.map((m) => (
            <li key={m}>{m}</li>
          ))}
          <li>
            Silhouette by number of archetypes:{' '}
            {Object.entries(catalog.silhouette_by_k)
              .map(([k, s]) => `${k}: ${s.toFixed(2)}`)
              .join(' · ')}
            .
          </li>
        </ul>
      </details>
    </div>
  )
}
