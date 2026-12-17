/**
 * Presentation building blocks shared by every answer view, so a player, a team, a
 * statistic or a match link looks the same wherever it appears. Nothing here
 * computes a statistic -- values arrive already computed by the backend.
 */
import { useState } from 'react'
import { Link } from 'react-router-dom'
import PlayerAvatar from '../player/PlayerAvatar'
import { teamLogoUrl } from '../../assets/teamLogos'
import { formatDate, labelFor } from '../../utils/metaLabels'
import { formatSeason } from '../../utils/seasons'

/** A team as a rounded pill: its logo when one is mapped, always its name. Takes a
 * name directly, or an id resolved through `/api/meta`'s team labels. */
export function TeamPill({ teamId, name, labels }) {
  const [failed, setFailed] = useState(false)
  const text = name || labelFor(teamId, labels)
  const logo = !failed ? teamLogoUrl(teamId) : null
  return (
    <span className="team-pill" title={text}>
      {logo && <img className="team-pill-logo" src={logo} alt="" onError={() => setFailed(true)} />}
      <span className="team-pill-name">{text}</span>
    </span>
  )
}

/** Avatar + name, the one way a player is shown in rows and lists. */
export function PlayerLine({ playerId, name, size = 28, sub }) {
  return (
    <span className="player-cell">
      <PlayerAvatar playerId={playerId} name={name} size={size} />
      <span className="player-line-text">
        <span className="player-cell-name">{name || '—'}</span>
        {sub && <span className="player-line-sub">{sub}</span>}
      </span>
    </span>
  )
}

/** One statistic: value over label (the profile-view tile). */
export function StatTile({ label, value, title }) {
  return (
    <div className="stat-tile" title={title}>
      <span className="stat-tile-value">{value}</span>
      <span className="stat-tile-label">{label}</span>
    </div>
  )
}

/** A headline number (the comparison-card badge). */
export function HeadlineBadge({ label, value, large, title }) {
  return (
    <div className={`headline-badge ${large ? 'headline-badge-lg' : ''}`} title={title}>
      <span className="headline-value">{value}</span>
      <span className="headline-label">{label}</span>
    </div>
  )
}

/** Where and when a match was played, as one quiet line: venue · date · season. */
export function MatchMeta({ venueId, date, season, venueLabels, seasonLabels }) {
  const parts = []
  if (venueId) parts.push(labelFor(venueId, venueLabels))
  if (date) parts.push(formatDate(date))
  if (season) parts.push(`IPL ${formatSeason(season, seasonLabels)}`)
  return <span className="match-meta">{parts.join(' · ')}</span>
}

export function MatchLink({ matchId }) {
  if (!matchId) return null
  return (
    <Link className="match-link" to={`/matches/${encodeURIComponent(matchId)}`}>
      Match <span aria-hidden="true">→</span>
      <span className="sr-only"> {matchId}</span>
    </Link>
  )
}

/** A proven-empty answer, stated as such. */
export function EmptyResult({ children }) {
  return <div className="dash-card empty-result">{children || 'No matching records were found — a proven result, not missing data.'}</div>
}
