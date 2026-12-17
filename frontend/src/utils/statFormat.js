/**
 * Presentation-only formatting for backend statistics. Nothing here computes a
 * cricket statistic (CLAUDE.md rule 1) -- it only maps backend field names to
 * human-friendly labels and formats values the API already returned.
 */

export const STAT_LABELS = {
  display_name: 'Player Name',
  matches: 'Matches',
  innings: 'Innings',
  innings_bowled: 'Innings',
  not_outs: 'Not Outs',
  runs: 'Runs',
  balls_faced: 'Balls Faced',
  highest_score: 'High Score',
  average: 'Average',
  strike_rate: 'Strike Rate',
  fours: 'Fours',
  sixes: 'Sixes',
  dot_balls: 'Dot Balls',
  dot_ball_percentage: 'Dot Ball %',
  thirties_plus: '30+ Scores',
  fifties: '50s',
  hundreds: '100s',
  legal_balls: 'Balls Bowled',
  overs_display: 'Overs',
  runs_conceded: 'Runs Conceded',
  wickets: 'Wickets',
  economy: 'Economy',
  fours_conceded: 'Fours Conceded',
  sixes_conceded: 'Sixes Conceded',
  best_bowling_figures_display: 'Best Figures',
  best_bowling_wickets: 'Best Figures (Wickets)',
  best_bowling_runs_conceded: 'Best Figures (Runs)',
  // head-to-head matchups
  balls: 'Balls',
  dismissals: 'Dismissals',
  boundary_runs: 'Boundary Runs',
  // record searches
  figures_display: 'Figures',
  total_runs: 'Match Aggregate',
  first_innings_runs: '1st Innings',
  second_innings_runs: '2nd Innings',
  innings_number: 'Innings',
  season_raw: 'Season',
  start_date: 'Date',
  venue_id: 'Venue',
  team_id: 'Team',
  opponent_team_id: 'Opponent',
  batting_team_id: 'Batting Team',
  bowling_team_id: 'Bowling Team',
  match_id: 'Match',
  win_percentage: 'Win %',
}

/** Bowling rows use the same field names as batting for different things. */
const BOWLING_LABELS = { strike_rate: 'Bowling Strike Rate', average: 'Bowling Average' }

export function statLabel(field, statType) {
  if (statType === 'bowling' && BOWLING_LABELS[field]) return BOWLING_LABELS[field]
  return STAT_LABELS[field] || field.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
}

export const MISSING = '—'

/** Rate statistics are decimals by definition. JSON can't tell `6.0` from `6` once
 * parsed in JavaScript, so these always get 2 decimals even when whole. */
const RATE_FIELDS = new Set(['average', 'strike_rate', 'economy', 'dot_ball_percentage', 'win_percentage'])

/** Integers keep their exact value (with thousands separators); every non-integer
 * number -- and every rate field -- is shown with exactly 2 decimal places;
 * null/undefined/NaN -> "—". */
export function formatStat(value, field) {
  if (value === null || value === undefined) return MISSING
  if (typeof value === 'number') {
    if (!Number.isFinite(value)) return MISSING
    if (RATE_FIELDS.has(field)) return value.toFixed(2)
    return Number.isInteger(value) ? value.toLocaleString('en-US') : value.toFixed(2)
  }
  if (typeof value === 'boolean') return value ? 'Yes' : 'No'
  const text = String(value).trim()
  return text === '' ? MISSING : text
}

/** A backend-computed difference with an explicit sign ("+24.50", "−3", "0"). */
export function formatDelta(value, field) {
  if (value === null || value === undefined || (typeof value === 'number' && !Number.isFinite(value))) return MISSING
  if (value === 0) return RATE_FIELDS.has(field) ? '0.00' : '0'
  const body = formatStat(Math.abs(value), field)
  return `${value > 0 ? '+' : '−'}${body}`
}

/** "V Kohli" -> "VK", "MS Dhoni" -> "MD", "Rashid Khan" -> "RK", "" -> "?". */
export function initials(name) {
  const parts = String(name || '').trim().split(/\s+/).filter(Boolean)
  if (!parts.length) return '?'
  const first = parts[0][0]
  const last = parts.length > 1 ? parts[parts.length - 1][0] : parts[0][1] || ''
  return (first + last).toUpperCase()
}

/** High score with the not-out asterisk, straight from the two backend fields. */
export function formatHighScore(row) {
  if (row?.highest_score === null || row?.highest_score === undefined) return MISSING
  return `${formatStat(row.highest_score)}${row.highest_score_is_not_out ? '*' : ''}`
}

/** "batting" | "bowling" -- from what the backend executed, else from the row's fields. */
export function statTypeOf(row, context) {
  if (context?.stat_type) return context.stat_type
  return row && ('wickets' in row || 'economy' in row) ? 'bowling' : 'batting'
}

/** Compact column headers for phone-width tables (the full label stays available). */
const SHORT_LABELS = {
  runs: 'Runs', wickets: 'Wkts', economy: 'Econ', strike_rate: 'SR', average: 'Avg', matches: 'M', innings: 'Inns',
  fours: '4s', sixes: '6s', hundreds: '100s', fifties: '50s', dot_ball_percentage: 'Dot %', runs_conceded: 'Runs',
  balls: 'Balls', dismissals: 'Outs',
}

export function statShortLabel(field) {
  return SHORT_LABELS[field] || statLabel(field)
}
