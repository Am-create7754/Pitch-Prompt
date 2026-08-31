import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import EntitySearchInput from '../components/common/EntitySearchInput'
import './players-page.css'

export default function PlayersPage() {
  const [query, setQuery] = useState('')
  const navigate = useNavigate()

  return (
    <div className="container players-page">
      <h1>Player Explorer</h1>
      <p className="page-subtitle">Search any player in the dataset for a career, season, and phase breakdown.</p>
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
