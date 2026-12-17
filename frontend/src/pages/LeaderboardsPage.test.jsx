import { fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'

const batter = (id, name, strike_rate, runs) => ({
  player_id: id, display_name: name, matches: 30, innings: 30, not_outs: 2, runs, balls_faced: 400,
  highest_score: 90, highest_score_is_not_out: false, average: 30.123, average_undefined_reason: null,
  strike_rate, strike_rate_undefined_reason: null, fours: 40, sixes: 20, dot_balls: 120,
  dot_ball_percentage: 30, thirties_plus: 8, fifties: 3, hundreds: 0, meets_qualification: true,
})
const rows = [
  batter('p1', 'V Suryavanshi', 228.9473684, 1028),
  batter('p2', 'Priyansh Arya', 192.9936306, 909),
  batter('p3', 'A Mhatre', 183.75, 441),
  batter('p4', 'TH David', 177.0792, 1151),
]
const conclusion = 'V Suryavanshi leads on strike rate with 228.95, qualified under at least 200 balls faced.'
const leaderboard = vi.fn(() => Promise.resolve({
  story: { conclusion, claims: [], evidence: [] }, visualizations: {},
  rows, stat_type: 'batting', qualification: 'at least 200 balls faced',
}))
vi.mock('../api/client', () => ({
  ApiClientError: class extends Error {},
  api: {
    leaderboard: (...a) => leaderboard(...a),
    meta: () => Promise.resolve({ season_labels: { '2007/08': '2008', '2026': '2026' } }),
  },
}))

const { default: LeaderboardsPage } = await import('./LeaderboardsPage')

const renderPage = () => render(<MemoryRouter><LeaderboardsPage /></MemoryRouter>)

describe('Leaderboards page', () => {
  it('shows the verdict, a medal podium and the ranked rows with formatted values', async () => {
    renderPage()
    expect(await screen.findByText(conclusion)).toBeInTheDocument()
    const podium = screen.getByRole('list', { name: 'Top 3' })
    const medals = within(podium).getAllByRole('listitem')
    expect(medals).toHaveLength(3)
    expect(medals[0]).toHaveTextContent('V Suryavanshi')
    expect(medals[0]).toHaveTextContent('228.95')
    expect(screen.getByRole('row', { name: /TH David/ })).toHaveTextContent('177.08')
    expect(screen.getByText(/Qualification: at least 200 balls faced/)).toBeInTheDocument()
    expect(document.body.textContent).not.toContain('strike_rate') // no raw field names
  })

  it('switches role, phase and metric through labelled controls', async () => {
    renderPage()
    await screen.findByText(conclusion)
    fireEvent.click(within(screen.getByRole('group', { name: 'Role' })).getByRole('button', { name: 'Bowling' }))
    fireEvent.click(within(screen.getByRole('group', { name: 'Phase' })).getByRole('button', { name: 'Death overs' }))
    fireEvent.click(within(screen.getByRole('group', { name: 'Metric' })).getByRole('button', { name: 'Economy' }))
    expect(leaderboard).toHaveBeenLastCalledWith(
      expect.objectContaining({ role: 'bowling', phase: 'death', metric: 'economy', limit: 10 }), expect.anything())
  })

  it('states an empty result honestly', async () => {
    leaderboard.mockImplementationOnce(() => Promise.resolve({
      story: { conclusion: 'No player meets', claims: [], evidence: [] }, visualizations: {},
      rows: [], stat_type: 'batting', qualification: 'at least 200 balls faced',
    }))
    renderPage()
    expect(await screen.findByText(/a proven result, not missing data/)).toBeInTheDocument()
  })
})
