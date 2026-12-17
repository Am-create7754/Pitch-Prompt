import { render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import MatchupView from './MatchupView'
import MatchupListView from './MatchupListView'
import RecordListView from './RecordListView'
import { recordKind } from './recordKind'
import DataView from './DataView'
import { TeamPill } from './primitives'
import { dashboardKind } from '../structured/dashboardKind'

// /api/meta labels exactly as the backend serves them from the teams/venues tables.
vi.mock('../../api/client', () => ({
  api: {
    meta: () =>
      Promise.resolve({
        season_labels: { 2016: '2016', 2026: '2026', '2020/21': '2020' },
        team_labels: { royal_challengers_bangalore: 'Royal Challengers Bangalore', kings_xi_punjab: 'Kings XI Punjab', punjab_kings: 'Punjab Kings', delhi_capitals: 'Delhi Capitals' },
        venue_labels: { m_chinnaswamy_stadium: 'M Chinnaswamy Stadium', arun_jaitley_stadium: 'Arun Jaitley Stadium' },
      }),
  },
}))

const inRouter = (ui) => render(<MemoryRouter>{ui}</MemoryRouter>)

// Real /api/ask payloads (trimmed to one or a few rows).
const kohliVsBumrah = {
  batter_id: 'ba607b88', batter_display_name: 'V Kohli', bowler_id: '462411b3', bowler_display_name: 'JJ Bumrah',
  matches: 18, innings: 18, runs: 159, balls: 108, strike_rate: 147.22222222222223, strike_rate_undefined_reason: null,
  dismissals: 5, dot_balls: 34, dot_ball_percentage: 31.48148148148148, fours: 16, sixes: 6, boundary_runs: 100, sample_size: 108,
}
const rohitDismissers = ['SP Narine', 'A Mishra', 'R Vinay Kumar', 'Sandeep Sharma'].map((name, i) => ({
  ...kohliVsBumrah, batter_id: '740742ef', batter_display_name: 'RG Sharma', bowler_id: `b${i}`, bowler_display_name: name, dismissals: 8 - i, runs: 100 + i,
}))
const kohli113 = {
  player_id: 'ba607b88', display_name: 'V Kohli', match_id: '980999', innings_number: 1, season_raw: '2016', start_date: '2016-05-18',
  team_id: 'royal_challengers_bangalore', opponent_team_id: 'kings_xi_punjab', venue_id: 'm_chinnaswamy_stadium',
  runs: 113, balls_faced: 50, fours: 12, sixes: 8, strike_rate: 225.99999999999997, strike_rate_undefined_reason: null, is_out: true, dismissal_kind: null,
}
const chase265 = {
  match_id: '1529278', innings_number: 2, runs: 265, wickets: 4, overs_display: '18.5', batting_team_id: 'punjab_kings', batting_team: 'Punjab Kings',
  bowling_team_id: 'delhi_capitals', season_raw: '2026', start_date: '2026-04-25', venue_id: 'arun_jaitley_stadium',
}
const aggregate549 = {
  match_id: '1426268', season_raw: '2024', start_date: '2024-04-15', venue_id: 'm_chinnaswamy_stadium',
  teams: ['Sunrisers Hyderabad', 'Royal Challengers Bengaluru'], total_runs: 549, first_innings_runs: 287, second_innings_runs: 262,
}

describe('dashboardKind for the remaining intents', () => {
  it('routes matchups, discoveries and record searches to their own views', () => {
    expect(dashboardKind({ context: { intent: 'matchup' }, result: kohliVsBumrah })).toBe('matchup')
    expect(dashboardKind({ context: { intent: 'matchup_discovery' }, result: rohitDismissers })).toBe('matchup_list')
    expect(dashboardKind({ context: { intent: 'record_search' }, result: [kohli113] })).toBe('records')
    expect(dashboardKind({ context: { intent: 'record_search' }, result: [] })).toBe('records')
    expect(recordKind(chase265)).toBe('team_innings')
    expect(recordKind(aggregate549)).toBe('match_aggregate')
  })
})

describe('MatchupView', () => {
  it('shows batter VS bowler with formatted head-to-head numbers', () => {
    render(<MatchupView row={kohliVsBumrah} context={{ intent: 'matchup' }} />)
    expect(screen.getByRole('article', { name: 'Batter: V Kohli' })).toBeInTheDocument()
    expect(screen.getByRole('article', { name: 'Bowler: JJ Bumrah' })).toBeInTheDocument()
    const head = screen.getByLabelText('Head-to-head')
    expect(head).toHaveTextContent('159')
    expect(head).toHaveTextContent('147.22')
    expect(screen.getByText('31.48')).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/batter_display_name|=\d/)
  })

  it('states a never-faced pair as a proven empty result', () => {
    render(<MatchupView row={{ ...kohliVsBumrah, balls: 0, runs: 0, strike_rate: null }} context={{}} />)
    expect(screen.getByText(/never faced a ball/)).toBeInTheDocument()
  })
})

describe('MatchupListView', () => {
  it('ranks opponents in backend order with the fixed player named once', () => {
    inRouter(<MatchupListView rows={rohitDismissers} context={{ intent: 'matchup_discovery', metric: 'dismissals' }} />)
    expect(screen.getByRole('heading', { name: 'RG Sharma' })).toBeInTheDocument()
    const podium = within(screen.getByRole('list', { name: 'Top 3' })).getAllByRole('listitem')
    expect(podium[0]).toHaveTextContent('SP Narine')
    expect(podium[0]).toHaveTextContent('8')
    const table = screen.getByRole('table')
    expect(within(table).getByText('Sandeep Sharma')).toBeInTheDocument()
    expect(within(table).getAllByRole('columnheader').some((th) => th.className.includes('sorted-col'))).toBe(true)
  })
})

describe('RecordListView', () => {
  it('shows a batting innings with team pills and venue names from /api/meta, never raw ids', async () => {
    inRouter(<RecordListView rows={[kohli113]} context={{ intent: 'record_search' }} />)
    await waitFor(() => expect(screen.getByText('Kings XI Punjab')).toBeInTheDocument())
    expect(screen.getByText('Royal Challengers Bangalore')).toBeInTheDocument()
    expect(screen.getByText(/M Chinnaswamy Stadium · 18 May 2016 · IPL 2016/)).toBeInTheDocument()
    expect(screen.getByText('226.00')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Match/ })).toHaveAttribute('href', '/matches/980999')
    expect(document.body.textContent).not.toMatch(/kings_xi_punjab|season_raw|225\.99/)
  })

  it('shows team innings and match aggregates', async () => {
    const { unmount } = inRouter(<RecordListView rows={[chase265]} context={{}} />)
    await waitFor(() => expect(screen.getByText('Delhi Capitals')).toBeInTheDocument())
    expect(screen.getByText('265/4')).toBeInTheDocument()
    expect(screen.getByText(/18.5 overs/)).toBeInTheDocument()
    unmount()
    inRouter(<RecordListView rows={[aggregate549]} context={{}} />)
    expect(screen.getByText('549')).toBeInTheDocument()
    expect(screen.getByText('Sunrisers Hyderabad')).toBeInTheDocument()
  })

  it('says a list that hit the engine row cap is the first N, not everything', () => {
    const ten = Array.from({ length: 10 }, (_, i) => ({ ...chase265, match_id: String(i) }))
    const { unmount } = inRouter(<RecordListView rows={ten} context={{ intent: 'record_search', limit: 10 }} />)
    expect(screen.getByText(/Showing the first/)).toHaveTextContent('Showing the first 10 team innings — the search returns at most 10')
    unmount()
    inRouter(<RecordListView rows={ten.slice(0, 9)} context={{ intent: 'record_search', limit: 10 }} />)
    expect(screen.getByText(/found/)).toHaveTextContent('9 team innings found')
  })

  it('states an empty search as proven, not missing', () => {
    render(<RecordListView rows={[]} context={{}} />)
    expect(screen.getByText(/proven result, not missing data/)).toBeInTheDocument()
  })
})

describe('DataView and TeamPill', () => {
  it('turns an unknown result shape into labelled, formatted values', async () => {
    inRouter(<DataView result={[{ team_id: 'punjab_kings', win_percentage: 47.5, matches: 10, win_percentage_undefined_reason: null }]} context={{}} />)
    await waitFor(() => expect(screen.getByText('Punjab Kings')).toBeInTheDocument())
    expect(screen.getByText('Win %')).toBeInTheDocument()
    expect(screen.getByText('47.50')).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/_reason|punjab_kings/)
  })

  it('shows the team name when no logo is mapped', () => {
    render(<TeamPill teamId="punjab_kings" name="Punjab Kings" />)
    expect(screen.getByText('Punjab Kings')).toBeInTheDocument()
    expect(document.querySelector('img')).toBeNull()
  })
})
