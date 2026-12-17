import { act, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { __setMediaForTests } from '../../assets/media'
import PlayerAvatar from '../player/PlayerAvatar'
import VenuePhoto from './VenuePhoto'
import GroundBackdrop from './GroundBackdrop'

vi.mock('../../assets/playerImages', () => ({ playerImageUrl: (id) => (id === 'local1' ? '/players/local1.webp' : null) }))

const commonsPlayer = { url: 'https://upload.wikimedia.org/x/320px-Player.jpg', author: 'Jane Doe', license: 'CC BY-SA 4.0', page: 'https://commons.wikimedia.org/wiki/File:Player.jpg' }
const ground = { lat: -34.9156, lon: 138.5961, label: 'Adelaide Oval', wikidata: 'Q2068', photo: { url: 'https://upload.wikimedia.org/x/1600px-Adelaide.jpg', author: 'John Roe', license: 'CC BY 2.0', page: 'https://commons.wikimedia.org/wiki/File:Adelaide.jpg' } }

describe('Commons media', () => {
  it('prefers the project photo, falls back to a credited Commons photo, then initials', () => {
    act(() => __setMediaForTests({ c1: commonsPlayer, local1: commonsPlayer }, {}))
    const { rerender } = render(<PlayerAvatar playerId="local1" name="Local Player" />)
    expect(screen.getByRole('img', { name: 'Local Player' })).toHaveAttribute('src', '/players/local1.webp')
    expect(screen.getByRole('img', { name: 'Local Player' })).not.toHaveAttribute('title')
    rerender(<PlayerAvatar playerId="c1" name="Commons Player" />)
    const img = screen.getByRole('img', { name: 'Commons Player' })
    expect(img).toHaveAttribute('src', commonsPlayer.url)
    expect(img).toHaveAttribute('title', 'Photo: Jane Doe · CC BY-SA 4.0 · Wikimedia Commons')
    rerender(<PlayerAvatar playerId="none" name="No Photo" />)
    expect(screen.getByRole('img', { name: 'No Photo (no photo)' })).toHaveTextContent('NP')
  })

  it('always shows the credit with a ground photo, linked to its Commons page', () => {
    render(<VenuePhoto photo={ground.photo} alt="Adelaide Oval" />)
    const credit = screen.getByRole('link', { name: 'Photo: John Roe · CC BY 2.0 · Wikimedia Commons' })
    expect(credit).toHaveAttribute('href', ground.photo.page)
  })

  it('puts the ground behind the scoreboard only when a photo exists', () => {
    act(() => __setMediaForTests({}, { adelaide_oval: ground, no_photo: { ...ground, photo: null } }))
    const { container, rerender } = render(<GroundBackdrop venueId="adelaide_oval" />)
    expect(container.querySelector('.ground-backdrop')).not.toBeNull()
    expect(screen.getByRole('link', { name: /John Roe/ })).toBeInTheDocument()
    rerender(<GroundBackdrop venueId="no_photo" />)
    expect(container.querySelector('.ground-backdrop')).toBeNull()
  })
})
