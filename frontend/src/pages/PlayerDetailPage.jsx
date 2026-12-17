import { useState } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import { useAsync } from '../utils/useAsync'
import { LoadingState, ErrorState } from '../components/common/States'
import ErrorBoundary from '../components/common/ErrorBoundary'
import ChartRenderer from '../components/charts/ChartRenderer'
import CareerStoryView from '../components/dashboard/CareerStoryView'
import PlayerDnaView from '../components/dashboard/PlayerDnaView'
import DnaCompareView from '../components/dashboard/DnaCompareView'
import WeaknessView from '../components/dashboard/WeaknessView'
import StrongerSearchView from '../components/dashboard/StrongerSearchView'
import PlayerAvatar from '../components/player/PlayerAvatar'
import { playerImageUrl } from '../assets/playerImages'
import { creditText, usePlayerMedia } from '../assets/media'
import { formatStat, statLabel } from '../utils/statFormat'
import { StatTile } from '../components/dashboard/primitives'
import './players-page.css'

const STAT_LABELS_BATTING = ['matches', 'innings', 'runs', 'average', 'strike_rate', 'highest_score', 'fours', 'sixes', 'hundreds', 'fifties']
const STAT_LABELS_BOWLING = ['matches', 'innings_bowled', 'overs_display', 'wickets', 'economy', 'average', 'strike_rate', 'best_bowling_figures_display']

function StatGrid({ stats, labels, statType }) {
  return (
    <div className="stat-grid">
      {labels
        .filter((k) => stats[k] !== null && stats[k] !== undefined)
        .map((k) => <StatTile key={k} label={statLabel(k, statType)} value={formatStat(stats[k], k)} />)}
    </div>
  )
}

const PHASES = ['powerplay', 'middle', 'death']

/** Portrait hero: photo (or initials) in a lime ring over a blurred copy of the same
 * photo, the name in display type, the role and the headline career numbers. */
function PlayerHero({ profile }) {
  const commons = usePlayerMedia(profile.player_id)
  const local = playerImageUrl(profile.player_id)
  const photo = local || commons?.url
  const credit = !local && commons ? commons : null
  const bat = profile.career_batting
  const bowl = profile.career_bowling
  const tiles = []
  if (bat) tiles.push(['Runs', formatStat(bat.runs)], ['Bat avg', formatStat(bat.average, 'average')], ['Strike rate', formatStat(bat.strike_rate, 'strike_rate')])
  if (bowl && bowl.wickets) tiles.push(['Wickets', formatStat(bowl.wickets)], ['Economy', formatStat(bowl.economy, 'economy')])
  const matches = Math.max(bat?.matches || 0, bowl?.matches || 0)
  return (
    <header className="player-hero">
      {photo && <div className="player-hero-backdrop" style={{ backgroundImage: `url(${photo})` }} aria-hidden="true" />}
      <div className="player-hero-portrait">
        <PlayerAvatar playerId={profile.player_id} name={profile.display_name} size={148} />
      </div>
      <div className="player-hero-copy">
        <span className="eyebrow">IPL · {profile.role.replace('_', '-')} · {matches} matches</span>
        <h1 className="player-hero-name">{profile.display_name}</h1>
        <dl className="player-hero-stats">
          {tiles.slice(0, 5).map(([label, value]) => (
            <div key={label}><dt>{label}</dt><dd>{value}</dd></div>
          ))}
        </dl>
        {credit && <a className="player-hero-credit" href={credit.page} target="_blank" rel="noreferrer">{creditText(credit)}</a>}
      </div>
    </header>
  )
}

export default function PlayerDetailPage() {
  const { playerId } = useParams()
  const navigate = useNavigate()
  const [showCareerStory, setShowCareerStory] = useState(false)
  const [dnaCompare, setDnaCompare] = useState(null) // {otherId, role}
  const [stronger, setStronger] = useState(null) // {role, dimension}
  const { data: weak, loading: weakLoading } = useAsync((signal) => api.playerWeaknesses(playerId, null, signal), [playerId])
  const { data: strongerData, loading: strongerLoading } = useAsync(
    (signal) => api.similarStronger(playerId, { role: stronger.role, dimension: stronger.dimension }, signal),
    [playerId, stronger?.role, stronger?.dimension],
    { skip: !stronger }
  )
  const { data: dna, loading: dnaLoading, error: dnaError } = useAsync((signal) => api.playerDna(playerId, signal), [playerId])
  const { data: dnaComparison, loading: dnaCompareLoading } = useAsync(
    (signal) => api.compareDna(playerId, dnaCompare.otherId, dnaCompare.role, signal),
    [playerId, dnaCompare?.otherId, dnaCompare?.role],
    { skip: !dnaCompare }
  )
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
      <PlayerHero profile={profile} />

      {profile.career_batting && (
        <section className="player-section">
          <h2>Batting overview</h2>
          <StatGrid stats={profile.career_batting} labels={STAT_LABELS_BATTING} statType="batting" />
        </section>
      )}
      {profile.career_bowling && (
        <section className="player-section">
          <h2>Bowling overview</h2>
          <StatGrid stats={profile.career_bowling} labels={STAT_LABELS_BOWLING} statType="bowling" />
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

      <section className="player-section" aria-label="Player DNA">
        <h2>Playing DNA</h2>
        {dnaLoading && <LoadingState label="Building Player DNA…" />}
        {dnaError && <ErrorState error={dnaError} />}
        {dna && (
          <ErrorBoundary>
            <PlayerDnaView
              report={dna.report}
              visualizations={dna.visualizations}
              onCompare={(s, role) => setDnaCompare({ otherId: s.player_id, role })}
            />
          </ErrorBoundary>
        )}
        {dnaCompare && dnaCompareLoading && <LoadingState label="Comparing DNA…" />}
        {dnaCompare && dnaComparison && (
          <ErrorBoundary>
            <div className="dna-compare-inline">
              <button type="button" className="btn-secondary" onClick={() => setDnaCompare(null)}>Close comparison</button>
              <DnaCompareView comparison={dnaComparison.comparison} visualizations={dnaComparison.visualizations} />
            </div>
          </ErrorBoundary>
        )}
      </section>

      <section className="player-section" aria-label="Strengths and weaknesses">
        <h2>Strengths and weaknesses</h2>
        {weakLoading && <LoadingState label="Checking strengths and weaknesses…" />}
        {weak && (
          <ErrorBoundary>
            <WeaknessView
              report={weak.report}
              visualizations={weak.visualizations}
              onFindStronger={(f) => setStronger({ role: weak.report.role, dimension: f.dimension_key })}
            />
          </ErrorBoundary>
        )}
        {weak?.report.eligible && (
          <div className="ask-shortcuts">
            <button type="button" className="btn-secondary" onClick={() => setStronger({ role: weak.report.role, dimension: null })}>
              Similar players stronger in their weakest area
            </button>
          </div>
        )}
        {stronger && strongerLoading && <LoadingState label="Searching similar players…" />}
        {stronger && strongerData && (
          <ErrorBoundary>
            <StrongerSearchView search={strongerData.search} />
          </ErrorBoundary>
        )}
      </section>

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
              <CareerStoryView story={careerStory.story} visualizations={careerStory.visualizations} />
            </ErrorBoundary>
          )}
        </section>
      )}
    </div>
  )
}
