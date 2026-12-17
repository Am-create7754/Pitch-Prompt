import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import fx from './__fixtures__/daily.json'
import { teamCode, scoreText, leadMatch } from './dailyFormat'
import { ArrivalCard } from './Replay'

// Real /api/matchcentre/feed and /api/matchcentre/matches/{id} payloads.
const dailyFeed = vi.fn(() => Promise.resolve(fx.feed))
vi.mock('../../api/client', () => ({
  api: {
    dailyFeed: (...args) => dailyFeed(...args),
    dailyCoverage: () => Promise.resolve({ formats: [], total_matches: 9992, latest_date: '2026-10-25', analysed: 65 }),
    dailyMatch: () => Promise.resolve(fx.match),
    meta: () => Promise.resolve({ season_labels: {}, team_labels: {}, venue_labels: {} }),
  },
}))

const { default: DailyPage } = await import('../../pages/DailyPage')
const { default: DailyMatchPage } = await import('../../pages/DailyMatchPage')

const renderAt = (path) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/daily" element={<DailyPage />} />
        <Route path="/daily/:matchId" element={<DailyMatchPage />} />
      </Routes>
    </MemoryRouter>,
  )

describe('The Match Wire (Daily Matches section)', () => {
  it('carries the section tag and says what the section is', async () => {
    renderAt('/daily')
    expect(screen.getByText(/Daily match analysis/i)).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'The Match Wire' })).toBeInTheDocument()
    expect(screen.getByText(/analysed ball by ball once the final ball is bowled/)).toBeInTheDocument()
    expect(screen.getByText(/post-match analysis, not a live feed/)).toBeInTheDocument()
    await screen.findByText('9,992')
  })

  it('lists every match of each day as a ticket with its result, tags and a link to its analysis', async () => {
    renderAt('/daily')
    const day = await screen.findByRole('region', { name: '25 Oct 2026' })
    const tickets = within(day).getAllByRole('link')
    expect(tickets).toHaveLength(fx.feed.days[0].matches.length)
    const eng = tickets.find((t) => t.textContent.includes('Pakistan won by 1 wicket'))
    expect(eng).toHaveAttribute('href', '/daily/1550716')
    expect(eng).toHaveTextContent('243/9')
    expect(eng).toHaveTextContent('Narrow win')
    expect(within(eng).getByRole('img', { name: /Run progress: England v Pakistan/ })).toBeInTheDocument()
  })

  it('leads with the most notable match of the newest day', async () => {
    renderAt('/daily')
    const lead = await screen.findByRole('region', { name: 'Lead story' })
    expect(lead).toHaveTextContent(leadMatch(fx.feed.days[0].matches).result)
  })

  it('filters by format and by day', async () => {
    renderAt('/daily')
    await screen.findByRole('region', { name: '25 Oct 2026' })
    fireEvent.click(screen.getByRole('button', { name: 'T20Is' }))
    await waitFor(() => expect(dailyFeed).toHaveBeenLastCalledWith(expect.objectContaining({ format: 'T20' }), expect.anything()))
    await screen.findByRole('region', { name: '25 Oct 2026' })
    fireEvent.click(screen.getByRole('button', { name: /24 Oct/ }))
    expect(screen.queryByRole('region', { name: '25 Oct 2026' })).toBeNull()
    expect(screen.getByRole('region', { name: '24 Oct 2026' })).toBeInTheDocument()
  })
})

describe('Match replay page', () => {
  it('shows the scoreboard and result at the end of the match', async () => {
    renderAt('/daily/1557529')
    const result = await screen.findByText('Uganda won by 10 wickets')
    const hero = within(result.closest('header'))
    expect(hero.getByText('Mozambique')).toBeInTheDocument()
    expect(hero.getByText('Uganda')).toBeInTheDocument()
    expect(hero.getByText('23/0')).toBeInTheDocument()
    expect(hero.getByText(/Toss: /)).toBeInTheDocument()
  })

  it('scrubs the strip: the scoreboard, crease and "what history says" follow the cursor', async () => {
    renderAt('/daily/1557529')
    const strip = await screen.findByRole('slider', { name: 'Replay position' })
    expect(strip).toHaveAttribute('aria-valuenow', String(fx.match.timeline.length))
    fireEvent.keyDown(strip, { key: 'Home' })
    expect(strip).toHaveAttribute('aria-valuenow', '1')
    expect(screen.getByText(/Replay · innings 1, over 0.1/)).toBeInTheDocument()
    expect(screen.getByText(/Comparable-match projections start/)).toBeInTheDocument()
    for (let k = 0; k < 6; k++) fireEvent.keyDown(strip, { key: 'ArrowRight' })
    const p = fx.match.projections[0]
    expect(screen.getByText(p.current)).toBeInTheDocument()
    expect(screen.getByText(/comparable innings; 8 in 10 of them finished between/)).toHaveTextContent(String(p.total_p50))
    expect(screen.getByText(/A count of real matches, not a forecast/)).toBeInTheDocument()
    const crease = screen.getByLabelText('This over').closest('.crease')
    const b = fx.match.timeline[6]
    expect(crease).toHaveTextContent(`${b.striker.runs}`)
  })

  it('jumps between wickets and innings', async () => {
    renderAt('/daily/1557529')
    const strip = await screen.findByRole('slider', { name: 'Replay position' })
    fireEvent.keyDown(strip, { key: 'Home' })
    fireEvent.click(screen.getByRole('button', { name: 'Wicket →' }))
    const firstWicket = fx.match.timeline.find((t) => t.wicket)
    expect(strip).toHaveAttribute('aria-valuenow', String(firstWicket.i + 1))
    expect(screen.getAllByText('WICKET').length).toBeGreaterThan(0)
    fireEvent.click(screen.getByRole('button', { name: 'Inns 2' }))
    const start2 = fx.match.timeline.find((t) => t.innings === 2)
    expect(strip).toHaveAttribute('aria-valuenow', String(start2.i + 1))
  })

  it('has full scorecards per innings, partnerships, the ground and the data notes', async () => {
    renderAt('/daily/1557529')
    const cards = await screen.findByRole('region', { name: 'Scorecards' })
    expect(within(cards).getByText('JJ Huo')).toBeInTheDocument()
    expect(within(cards).getAllByText('c CN Kakuru b AR Ramjani').length).toBeGreaterThan(0)
    fireEvent.click(within(cards).getByRole('tab', { name: /Uganda/ }))
    expect(within(cards).getByText('Raghav Dhawan')).toBeInTheDocument()
    expect(within(cards).getByLabelText('Partnerships')).toHaveTextContent('Raghav Dhawan')
    const venue = screen.getByRole('region', { name: 'Venue' })
    expect(venue).toHaveTextContent('Nigeria Cricket Federation Oval 2')
    expect(venue).toHaveTextContent('5 of 9')
    expect(screen.getByRole('region', { name: 'About this analysis' })).toHaveTextContent(/no wagon wheel/)
    expect(screen.getByRole('img', { name: 'Run progress of each innings by over' })).toBeInTheDocument()
  })
})

describe('ArrivalCard', () => {
  it("shows the newcomer's career in this format as of the day before the match", () => {
    const card = fx.match.players.d816fc1c
    render(<ArrivalCard card={card} role="batter" onClose={() => {}} />)
    expect(screen.getByText('JJ Huo')).toBeInTheDocument()
    expect(screen.getByText('818')).toBeInTheDocument()
    expect(screen.getByText('34.08')).toBeInTheDocument()
    expect(screen.getByText(/30 earlier T20Is · up to 2026-10-23/)).toBeInTheDocument()
  })

  it('says so for a debut instead of showing zeros', () => {
    render(<ArrivalCard card={{ ...fx.match.players.d816fc1c, batting: null, bowling: null, first_match: true }} role="batter" onClose={() => {}} />)
    expect(screen.getByText(/First T20I in Cricsheet's records/)).toBeInTheDocument()
  })
})

describe('Freshness (daily sync status)', () => {
  it('says when Cricsheet is the one behind, so a gap is not read as missing data', async () => {
    const { Freshness } = await import('../../pages/DailyPage')
    render(<Freshness latest="2026-10-25" sync={{ ok: true, last_checked: '2026-11-02T18:06:31+00:00', newest_published: '2026-10-25', added: 0 }} />)
    expect(screen.getByRole('status')).toHaveTextContent("Cricsheet's newest upload: 25 Oct 2026")
    expect(screen.getByText(/hasn't published any match after 25 Oct 2026 yet/)).toBeInTheDocument()
  })

  it('reports a failed check and the last good one', async () => {
    const { Freshness } = await import('../../pages/DailyPage')
    render(<Freshness latest="2026-10-25" sync={{ ok: false, last_checked: '2026-11-03T08:00:00+00:00', last_success: '2026-11-02T18:06:31+00:00', newest_published: '2026-10-25' }} />)
    expect(screen.getByRole('status')).toHaveTextContent('Last check failed')
    expect(screen.getByText(/Showing data as of the last successful check/)).toBeInTheDocument()
  })

  it('asks for a first sync when none has run', async () => {
    const { Freshness } = await import('../../pages/DailyPage')
    render(<Freshness latest="2026-10-25" sync={null} />)
    expect(screen.getByText(/Not synced with Cricsheet yet/)).toBeInTheDocument()
  })
})

describe('dailyFormat', () => {
  it('codes teams and writes scores', () => {
    expect(teamCode('Netherlands')).toBe('NED')
    expect(teamCode('Mozambique')).toBe('MOZ')
    expect(teamCode('Papua New Guinea')).toBe('PNG')
    expect(scoreText({ runs: 540, wickets: 8, declared: true })).toBe('540/8d')
    expect(scoreText({ runs: 19, wickets: 10 })).toBe('19')
  })
})
