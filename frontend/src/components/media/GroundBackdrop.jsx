import { creditText, useVenueMedia } from '../../assets/media'
import './media.css'

/** The ground's Commons photo behind a scoreboard hero -- darkened so the scores stay
 * readable -- with the photo credit in the corner. Renders nothing without a photo. */
export default function GroundBackdrop({ venueId }) {
  const media = useVenueMedia(venueId)
  const photo = media?.photo
  if (!photo?.url) return null
  return (
    <>
      <div className="ground-backdrop" style={{ backgroundImage: `url("${photo.url}")` }} aria-hidden="true" />
      <a className="ground-credit" href={photo.page} target="_blank" rel="noreferrer">{creditText(photo)}</a>
    </>
  )
}
