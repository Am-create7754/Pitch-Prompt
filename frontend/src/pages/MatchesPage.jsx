import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import EntitySearchInput from '../components/common/EntitySearchInput'
import './players-page.css'
import PageHero from '../components/layout/PageHero'

export default function MatchesPage() {
  const [query, setQuery] = useState('')
  const navigate = useNavigate()

  return (
    <div className="container players-page">
      <PageHero eyebrow="IPL matches" title="Match" highlight="Explorer"
        subtitle="Find any IPL match by team, season or match id — scorecard, worm, chase pressure and an evidence-backed investigation." />
      <div className="players-search">
        <EntitySearchInput
          label="Search matches" value={query} onChange={setQuery}
          onSelect={(hit) => navigate(`/matches/${hit.id}`)}
          search={(q, signal) => api.searchMatches(q, signal)}
          placeholder="e.g. Chennai Mumbai 2019, or 1082591"
        />
      </div>
    </div>
  )
}
