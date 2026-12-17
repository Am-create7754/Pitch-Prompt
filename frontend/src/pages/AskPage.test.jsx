import { fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import { SessionProvider } from '../context/SessionContext'

const ask = vi.fn(() => Promise.resolve({
  session_id: 's1', question: 'Who dismissed RG Sharma most?', route: 'blocked',
  answer: 'Not answerable from the data.', warnings: [], visualizations: {},
  metadata: { route: 'blocked', iterations: 0, duration_ms: 12, tool_count: 0, ai_enabled: true, ai_used: false },
}))
vi.mock('../api/client', () => ({
  ApiClientError: class extends Error {},
  api: {
    ask: (...a) => ask(...a),
    meta: () => Promise.resolve({
      match_count: 1243, delivery_count: 295732, player_count: 964, season_min: '2007/08', season_max: '2026',
      season_labels: { '2007/08': '2008' }, ai_configured: true, ai_provider: 'gemini', data_source: 'Cricsheet',
    }),
  },
}))

const { default: AskPage } = await import('./AskPage')

const renderPage = () => render(<MemoryRouter><SessionProvider><AskPage /></SessionProvider></MemoryRouter>)

describe('Ask page', () => {
  it('opens on a hero with one command bar and the real dataset scale', async () => {
    renderPage()
    expect(screen.getByRole('heading', { name: /Ask the game anything/i })).toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: 'Ask a question about IPL data' })).toBeInTheDocument()
    const trust = await screen.findByLabelText('What the answers are computed from')
    expect(trust).toHaveTextContent('1,243')
    expect(trust).toHaveTextContent('295,732')
    expect(trust).toHaveTextContent('2008–2026') // the first season shown by its IPL year, not "2007/08"
  })

  it('offers each example as a labelled card', async () => {
    renderPage()
    const examples = screen.getByRole('region', { name: 'Try one of these' })
    const cards = within(examples).getAllByRole('button')
    expect(cards.length).toBeGreaterThanOrEqual(6)
    expect(cards[0]).toHaveTextContent('Compare')
    expect(cards[0]).toHaveTextContent('Compare V Kohli and RG Sharma')
    expect(within(examples).getByText('Research')).toBeInTheDocument()
  })

  it('asks a question and shows it as the head of the answer thread', async () => {
    renderPage()
    fireEvent.click(screen.getByText('Who dismissed RG Sharma most?'))
    expect(ask).toHaveBeenCalledWith(expect.objectContaining({ question: 'Who dismissed RG Sharma most?' }), expect.anything())
    const turn = await screen.findByText('You asked')
    expect(turn.closest('p')).toHaveTextContent('Who dismissed RG Sharma most?')
    expect(screen.queryByRole('region', { name: 'Try one of these' })).toBeNull()
    expect(await screen.findByText('Not answerable from the data.')).toBeInTheDocument()
  })

  it('disables the send button until something is typed', () => {
    renderPage()
    const send = screen.getByRole('button', { name: 'Ask' })
    expect(send).toBeDisabled()
    fireEvent.change(screen.getByRole('textbox', { name: 'Ask a question about IPL data' }), { target: { value: 'Kohli strike rate' } })
    expect(send).toBeEnabled()
  })
})
