/** Which record shape the backend returned (`analytics.models`), from its fields. */
export function recordKind(row) {
  if (!row || typeof row !== 'object') return null
  if ('figures_display' in row) return 'bowling_innings'
  if ('balls_faced' in row && 'display_name' in row) return 'batting_innings'
  if ('batting_team' in row) return 'team_innings'
  if ('total_runs' in row && 'teams' in row) return 'match_aggregate'
  return null
}
