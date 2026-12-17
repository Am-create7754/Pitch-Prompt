import { useState } from 'react'
import { playerImageUrl } from '../../assets/playerImages'
import { creditText, usePlayerMedia } from '../../assets/media'
import { initials } from '../../utils/statFormat'

/**
 * A player's photo: the project's own mapping file (`assets/playerImages.js`) first,
 * then a freely licensed Wikimedia Commons photo (matched by ESPNcricinfo id, credited
 * on hover), else -- or when the image fails to load -- a dark initials badge of the
 * SAME size, so layout never shifts.
 */
export default function PlayerAvatar({ playerId, name, size = 48, src }) {
  const commons = usePlayerMedia(playerId)
  const local = src ?? playerImageUrl(playerId)
  const url = local || commons?.url
  const credit = !local && commons ? creditText(commons) : undefined
  const [failed, setFailed] = useState(false)
  const style = { width: size, height: size, fontSize: Math.max(11, Math.round(size * 0.36)) }

  if (url && !failed) {
    return (
      <img
        className="player-avatar"
        src={url}
        alt={name || 'Player'}
        style={style}
        onError={() => setFailed(true)}
        loading="lazy"
        title={credit}
        referrerPolicy="no-referrer"
      />
    )
  }
  return (
    <span className="player-avatar player-avatar-initials" style={style} role="img" aria-label={name ? `${name} (no photo)` : 'Player (no photo)'}>
      {initials(name)}
    </span>
  )
}
