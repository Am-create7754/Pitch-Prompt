import { useState } from 'react'
import { creditText } from '../../assets/media'
import './media.css'

/** A ground's Commons photo with its credit line (author, licence, link). */
export default function VenuePhoto({ photo, alt, className = '' }) {
  const [failed, setFailed] = useState(false)
  if (!photo?.url || failed) return null
  return (
    <figure className={`venue-photo ${className}`}>
      <img src={photo.url} alt={alt} loading="lazy" referrerPolicy="no-referrer" onError={() => setFailed(true)} />
      <figcaption>
        <a href={photo.page} target="_blank" rel="noreferrer">{creditText(photo)}</a>
      </figcaption>
    </figure>
  )
}
