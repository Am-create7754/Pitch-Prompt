import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import EntitySearchInput from '../components/common/EntitySearchInput'
import './players-page.css'
import PageHero from '../components/layout/PageHero'

export default function PlayersPage() {
  const [query, setQuery] = useState('')
  const navigate = useNavigate()

  return (
    <div className="container players-page">
      <PageHero eyebrow="Players" title="Player" highlight="Explorer"
        subtitle="Search any player for a career, season and phase breakdown, their Player DNA, strengths and weaknesses." />
      <div className="players-search">
        <EntitySearchInput
          label="Search players"
          value={query}
          onChange={setQuery}
          onSelect={(hit) => navigate(`/players/${hit.id}`)}
          search={(q, signal) => api.searchPlayers(q, signal)}
          placeholder="e.g. Kohli, Bumrah, Dhoni…"
        />
      </div>
    </div>
  )
}
