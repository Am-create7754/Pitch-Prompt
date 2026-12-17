import { useMemo, useState } from 'react'
import PageHero from '../components/layout/PageHero'
import { useAllMedia } from '../assets/media'
import './credits-page.css'

/** Attribution for everything PitchPrompt shows that it didn't compute itself:
 * the ball-by-ball data, the map tiles, and every Commons photo with its author and
 * licence (the licences require it). */
export default function CreditsPage() {
  const { players, venues } = useAllMedia()
  const [filter, setFilter] = useState('')
  const rows = useMemo(() => {
    const out = []
    for (const [id, m] of Object.entries(players || {})) out.push({ id, kind: 'Player', ...m, name: m.file })
    for (const [id, v] of Object.entries(venues || {})) if (v.photo) out.push({ id, kind: 'Ground', ...v.photo, name: v.label || id })
    const q = filter.trim().toLowerCase()
    return q ? out.filter((r) => `${r.name} ${r.author} ${r.license}`.toLowerCase().includes(q)) : out
  }, [players, venues, filter])
  const loading = players === null || venues === null

  return (
    <div className="container credits-page">
      <PageHero eyebrow="Attribution" title="Photo &" highlight="data credits"
        subtitle="Every statistic is computed from Cricsheet's ball-by-ball data. Photos are freely licensed from Wikimedia Commons; maps are © OpenStreetMap contributors." />
      <section className="credits-sources" aria-label="Sources">
        <div><strong>Ball-by-ball data</strong><span>Cricsheet — <a href="https://cricsheet.org" target="_blank" rel="noreferrer">cricsheet.org</a> (ODC-BY)</span></div>
        <div><strong>Photos</strong><span>Wikimedia Commons, matched through Wikidata (players by ESPNcricinfo id)</span></div>
        <div><strong>Maps</strong><span>© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a> contributors</span></div>
      </section>
      <div className="credits-bar">
        <input type="search" placeholder="Filter by name, author or licence" value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Filter credits" />
        <span>{loading ? 'Loading…' : `${rows.length.toLocaleString('en-US')} photos`}</span>
      </div>
      <ul className="credits-list">
        {rows.slice(0, 400).map((r) => (
          <li key={`${r.kind}-${r.id}`}>
            <img src={r.url} alt="" loading="lazy" referrerPolicy="no-referrer" />
            <div>
              <span className="credits-kind">{r.kind}</span>
              <a href={r.page} target="_blank" rel="noreferrer">{r.name}</a>
              <small>{r.author} · {r.license_url ? <a href={r.license_url} target="_blank" rel="noreferrer">{r.license}</a> : r.license}</small>
            </div>
          </li>
        ))}
      </ul>
      {rows.length > 400 && <p className="credits-more">First 400 shown — filter to find a specific photo.</p>}
    </div>
  )
}
