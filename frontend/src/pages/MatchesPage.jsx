import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import EntitySearchInput from '../components/common/EntitySearchInput'
import './players-page.css'

export default function MatchesPage() {
  const [query, setQuery] = useState('')
  const navigate = useNavigate()

  return (
    <div className="container players-page">
      <h1>Match Explorer</h1>
      <p className="page-subtitle">Search by team names, season, or a known match id.</p>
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
