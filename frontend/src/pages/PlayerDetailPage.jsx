import { useState } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import { useAsync } from '../utils/useAsync'
import { LoadingState, ErrorState } from '../components/common/States'
import ErrorBoundary from '../components/common/ErrorBoundary'
import ChartRenderer from '../components/charts/ChartRenderer'
import StoryView from '../components/structured/StoryView'
import './players-page.css'

const STAT_LABELS_BATTING = ['matches', 'innings', 'runs', 'average', 'strike_rate', 'highest_score', 'fours', 'sixes', 'hundreds', 'fifties']
const STAT_LABELS_BOWLING = ['matches', 'innings_bowled', 'overs_display', 'wickets', 'economy', 'average', 'strike_rate', 'best_bowling_figures_display']

function StatGrid({ stats, labels }) {
  return (
    <div className="stat-grid">
      {labels
        .filter((k) => stats[k] !== null && stats[k] !== undefined)
        .map((k) => (
          <div className="stat-tile" key={k}>
            <span className="stat-tile-label">{k.replace(/_/g, ' ')}</span>
            <span className="stat-tile-value">{typeof stats[k] === 'number' ? Math.round(stats[k] * 100) / 100 : stats[k]}</span>
          </div>
        ))}
    </div>
  )
}

const PHASES = ['powerplay', 'middle', 'death']

export default function PlayerDetailPage() {
  const { playerId } = useParams()
  const navigate = useNavigate()
  const [showCareerStory, setShowCareerStory] = useState(false)
  const { data: profile, error, loading, retry } = useAsync((signal) => api.playerProfile(playerId, signal), [playerId])
  const storyRole = profile?.career_batting ? 'batting' : 'bowling'
  const { data: careerStory, loading: storyLoading } = useAsync(
    (signal) => api.playerStory(playerId, { role: storyRole, depth: 'deep_dive' }, signal),
    [playerId, storyRole],
    { skip: !showCareerStory }
  )

  if (loading) return <div className="container"><LoadingState label="Loading player…" /></div>
  if (error) return <div className="container"><ErrorState error={error} onRetry={retry} /></div>
  if (!profile) return null

  return (
    <div className="container player-detail-page">
      <div className="player-header">
        <h1>{profile.display_name}</h1>
        <span className="role-chip">{profile.role.replace('_', '-')}</span>
      </div>

      {profile.career_batting && (
        <section className="player-section">
          <h2>Batting overview</h2>
          <StatGrid stats={profile.career_batting} labels={STAT_LABELS_BATTING} />
        </section>
      )}
      {profile.career_bowling && (
        <section className="player-section">
          <h2>Bowling overview</h2>
          <StatGrid stats={profile.career_bowling} labels={STAT_LABELS_BOWLING} />
        </section>
      )}

      {profile.visualizations?.season_trend && (
        <section className="player-section">
          <h2>Career progression</h2>
          <ChartRenderer spec={profile.visualizations.season_trend} title="Season progression" />
        </section>
      )}

      {(Object.keys(profile.phase_batting).length > 0 || Object.keys(profile.phase_bowling).length > 0) && (
        <section className="player-section">
          <h2>Phase profile</h2>
          <div className="phase-grid">
            {PHASES.map((phase) => {
              const bat = profile.phase_batting[phase]
              const bowl = profile.phase_bowling[phase]
              if (!bat && !bowl) return null
              return (
                <div className="phase-card" key={phase}>
                  <h3>{phase}</h3>
                  {bat && (
                    <p>
                      {bat.runs} runs, SR {Math.round(bat.strike_rate * 10) / 10 || '—'}, {bat.balls_faced} balls
                    </p>
                  )}
                  {bowl && (
                    <p>
                      {bowl.wickets} wkts, econ {Math.round(bowl.economy * 100) / 100 || '—'}, {bowl.legal_balls} balls
                    </p>
                  )}
                </div>
              )
            })}
          </div>
        </section>
      )}

      <section className="player-section">
        <h2>Ask about this player</h2>
        <div className="ask-shortcuts">
          <button className="btn-secondary" onClick={() => navigate(`/ask?q=${encodeURIComponent(`${profile.display_name}'s career story`)}`)}>
            Career story
          </button>
          <button className="btn-secondary" onClick={() => navigate(`/compare?a=${encodeURIComponent(profile.display_name)}`)}>
            Compare with another player
          </button>
          <button className="btn-secondary" onClick={() => setShowCareerStory(true)}>
            {showCareerStory ? 'Career story shown below ↓' : 'Show full evidence-backed career story'}
          </button>
        </div>
      </section>

      {showCareerStory && (
        <section className="player-section">
          <h2>Career story</h2>
          {storyLoading && <LoadingState label="Building career story…" />}
          {careerStory && (
            <ErrorBoundary>
              <StoryView story={careerStory.story} visualizations={careerStory.visualizations} />
            </ErrorBoundary>
          )}
        </section>
      )}
    </div>
  )
}
