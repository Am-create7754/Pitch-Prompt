import { fireEvent, render, screen, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import ComparisonView from './ComparisonView'
import LeaderboardView from './LeaderboardView'
import PlayerProfileView from './PlayerProfileView'
import PlayerAvatar from '../player/PlayerAvatar'
import { dashboardKind } from '../structured/dashboardKind'
import { formatDelta, formatStat, initials, statLabel } from '../../utils/statFormat'

// Shaped exactly like /api/ask `simple_result.result` rows (real field names).
const kohli = {
  player_id: 'ba607b88', display_name: 'V Kohli', matches: 275, innings: 275, not_outs: 44, runs: 9336, balls_faced: 6926,
  highest_score: 113, highest_score_is_not_out: true, average: 40.41558441558441, average_undefined_reason: null,
  strike_rate: 134.79641928963326, strike_rate_undefined_reason: null, fours: 844, sixes: 316, dot_balls: 2023,
  dot_ball_percentage: 29.208778515737798, thirties_plus: 135, fifties: 68, hundreds: 9, meets_qualification: true,
}
const rohit = {
  ...kohli, player_id: '740742ef', display_name: 'RG Sharma', matches: 272, innings: 267, runs: 7046, average: null,
  average_undefined_reason: 'no dismissals', strike_rate: 132.12, highest_score: 109, highest_score_is_not_out: false,
}
const bumrah = {
  player_id: '462411b3', display_name: 'JJ Bumrah', matches: 158, innings_bowled: 158, legal_balls: 3631, overs_display: '605.1',
  runs_conceded: 4441, wickets: 187, economy: 7.33847424951804, average: 23.74866310160428, strike_rate: 19.41711229946524,
  dot_balls: 1452, dot_ball_percentage: 39.98898375103278, fours_conceded: 403, sixes_conceded: 135, best_bowling_wickets: 5,
  best_bowling_runs_conceded: 10, best_bowling_figures_display: '5/10', meets_qualification: true,
}

describe('stat formatting', () => {
  it('shows floats with exactly 2 decimals, integers exactly, missing as a dash', () => {
    expect(formatStat(40.41558441558441)).toBe('40.42')
    expect(formatStat(7.3)).toBe('7.30')
    expect(formatStat(9336)).toBe('9,336')
    expect(formatStat(null)).toBe('—')
    expect(formatStat(undefined)).toBe('—')
    expect(formatStat(Number.NaN)).toBe('—')
    expect(formatStat('')).toBe('—')
  })

  it('keeps 2 decimals on a whole-number rate stat (JSON 6.0 parses as 6)', () => {
    expect(formatStat(6, 'economy')).toBe('6.00')
    expect(formatStat(150, 'strike_rate')).toBe('150.00')
    expect(formatStat(6, 'wickets')).toBe('6')
    expect(formatDelta(0, 'economy')).toBe('0.00')
  })

  it('signs deltas without rounding away information', () => {
    expect(formatDelta(2290)).toBe('+2,290')
    expect(formatDelta(-0.62)).toBe('−0.62')
    expect(formatDelta(0)).toBe('0')
    expect(formatDelta(null)).toBe('—')
  })

  it('maps technical keys to human labels', () => {
    expect(statLabel('display_name')).toBe('Player Name')
    expect(statLabel('strike_rate')).toBe('Strike Rate')
    expect(statLabel('strike_rate', 'bowling')).toBe('Bowling Strike Rate')
    expect(statLabel('some_new_field')).toBe('Some New Field')
  })

  it('builds initials', () => {
    expect(initials('V Kohli')).toBe('VK')
    expect(initials('MS Dhoni')).toBe('MD')
    expect(initials('Rashid')).toBe('RA')
    expect(initials('')).toBe('?')
  })
})

describe('PlayerAvatar', () => {
  it('shows an initials badge when no image is mapped', () => {
    render(<PlayerAvatar playerId="unknown" name="V Kohli" size={48} />)
    const badge = screen.getByRole('img', { name: 'V Kohli (no photo)' })
    expect(badge).toHaveTextContent('VK')
    expect(badge).toHaveStyle({ width: '48px', height: '48px' })
  })

  it('falls back to initials at the same size when the image fails to load', () => {
    render(<PlayerAvatar name="JJ Bumrah" size={72} src="/players/missing.jpg" />)
    fireEvent.error(screen.getByRole('img', { name: 'JJ Bumrah' }))
    const badge = screen.getByRole('img', { name: 'JJ Bumrah (no photo)' })
    expect(badge).toHaveTextContent('JB')
    expect(badge).toHaveStyle({ width: '72px', height: '72px' })
  })
})

describe('dashboardKind', () => {
  it('routes by the executed intent, never by row count', () => {
    expect(dashboardKind({ context: { intent: 'compare_players' }, result: [kohli, rohit] })).toBe('comparison')
    expect(dashboardKind({ context: { intent: 'leaderboard' }, result: [kohli, rohit] })).toBe('leaderboard')
    expect(dashboardKind({ context: { intent: 'player_stats' }, result: kohli })).toBe('profile')
    // Anything without a dedicated view still gets the labelled DataView, never raw text.
    expect(dashboardKind({ context: { intent: 'matchup' }, result: { runs: 1 } })).toBe('data')
    expect(dashboardKind({ result: [kohli, rohit] })).toBe('data')
    expect(dashboardKind({ context: { intent: 'leaderboard' }, result: null })).toBeNull()
  })
})

describe('ComparisonView', () => {
  const differences = { runs: 2290, strike_rate: 2.67641928963326, average: null, matches: 3 }

  it('renders both cards, a VS marker, headline badges and the backend deltas', () => {
    render(<ComparisonView rows={[kohli, rohit]} differences={differences} context={{ intent: 'compare_players', stat_type: 'batting' }} />)
    expect(screen.getByText('VS')).toBeInTheDocument()
    expect(screen.getByRole('article', { name: 'V Kohli' })).toHaveTextContent('9,336')
    const table = screen.getByRole('table')
    const runsRow = within(table).getByRole('row', { name: /^Runs/ })
    expect(runsRow).toHaveTextContent('9,336')
    expect(runsRow).toHaveTextContent('7,046')
    expect(runsRow).toHaveTextContent('+2,290')
    const srRow = within(table).getByRole('row', { name: /^Strike Rate/ })
    expect(srRow).toHaveTextContent('134.80')
    expect(srRow).toHaveTextContent('+2.68')
    const avgRow = within(table).getByRole('row', { name: /^Average/ })
    expect(avgRow).toHaveTextContent('40.42')
    expect(avgRow).toHaveTextContent('—') // undefined average + no delta: a dash, never a guess
    expect(within(table).getByRole('row', { name: /^High Score/ })).toHaveTextContent('113*')
  })

  it('never computes a delta in the browser: no backend difference -> dash', () => {
    render(<ComparisonView rows={[kohli, rohit]} differences={{}} context={{ intent: 'compare_players', stat_type: 'batting' }} />)
    const runsRow = within(screen.getByRole('table')).getByRole('row', { name: /^Runs/ })
    expect(runsRow).not.toHaveTextContent('2,290')
    expect(runsRow).toHaveTextContent('—')
  })
})

describe('PlayerProfileView', () => {
  it('renders the batting grid from the row, with no invented fielding stats', () => {
    render(<PlayerProfileView row={kohli} context={{ intent: 'player_stats', stat_type: 'batting' }} />)
    expect(screen.getByRole('heading', { name: 'V Kohli' })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Milestones' })).toHaveTextContent('68')
    expect(screen.getByRole('region', { name: 'Scoring' })).toHaveTextContent('113*')
    expect(screen.queryByText(/fielding/i)).toBeNull()
  })

  it('renders bowling figures and asks the backend for the other discipline', () => {
    const onAsk = vi.fn()
    render(<PlayerProfileView row={bumrah} context={{ intent: 'player_stats', stat_type: 'bowling' }} onAsk={onAsk} />)
    expect(screen.getByRole('region', { name: 'Wickets' })).toHaveTextContent('5/10')
    expect(screen.getByRole('region', { name: 'Economy' })).toHaveTextContent('7.34')
    fireEvent.click(screen.getByRole('tab', { name: 'Batting' }))
    expect(onAsk).toHaveBeenCalledWith('JJ Bumrah batting stats')
  })
})

describe('LeaderboardView', () => {
  const rows = Array.from({ length: 25 }, (_, i) => ({
    ...bumrah, player_id: `p${i}`, display_name: `Bowler ${i + 1}`, economy: 6 + i / 10, wickets: 200 - i,
  }))

  it('puts the top 3 on a podium and highlights the sorting metric column', () => {
    render(<LeaderboardView rows={rows} context={{ intent: 'leaderboard', stat_type: 'bowling', metric: 'economy', phase: 'death' }} />)
    const podium = screen.getByRole('list', { name: 'Top 3' })
    expect(within(podium).getAllByRole('listitem')).toHaveLength(3)
    expect(podium).toHaveTextContent('Bowler 1')
    expect(podium).toHaveTextContent('6.00')
    expect(screen.getByText('Death overs')).toBeInTheDocument()
    const header = screen.getByRole('columnheader', { name: 'Economy' })
    expect(header).toHaveClass('sorted-col')
    expect(screen.getByRole('columnheader', { name: 'Wickets' })).not.toHaveClass('sorted-col')
  })

  it('paginates ranks 4+ and keeps backend order as the rank', () => {
    render(<LeaderboardView rows={rows} context={{ intent: 'leaderboard', stat_type: 'bowling', metric: 'economy' }} />)
    expect(screen.getByText('Page 1 of 3')).toBeInTheDocument()
    expect(screen.getByRole('row', { name: /^4 Bowler 4/ })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    expect(screen.getByText('Page 2 of 3')).toBeInTheDocument()
    expect(screen.getByRole('row', { name: /^14 Bowler 14/ })).toBeInTheDocument()
  })

  it('works with fewer than 4 players (podium only, no empty table)', () => {
    render(<LeaderboardView rows={rows.slice(0, 2)} context={{ intent: 'leaderboard', stat_type: 'bowling', metric: 'economy' }} />)
    expect(within(screen.getByRole('list', { name: 'Top 3' })).getAllByRole('listitem')).toHaveLength(2)
    expect(screen.queryByRole('table')).toBeNull()
  })
})
