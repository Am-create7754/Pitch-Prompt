/**
 * Which view renders a `/api/ask` `simple_result`, decided from the backend's own
 * `context.intent` -- a 2-row leaderboard must never be drawn as a comparison.
 * Returns 'data' (the generic labelled view) for any other non-empty result, so no
 * result is ever shown as raw text; null only when there is no result at all.
 */
import { recordKind } from '../dashboard/recordKind'

const PROFILE_INTENTS = new Set(['player_stats', 'player_vs_team', 'player_at_venue'])

export function dashboardKind(simpleResult) {
  const intent = simpleResult?.context?.intent
  const result = simpleResult?.result
  if (result === null || result === undefined) return null
  const isStatRow = (row) => row && typeof row === 'object' && 'display_name' in row && 'matches' in row
  const isMatchupRow = (row) => row && typeof row === 'object' && 'batter_display_name' in row && 'bowler_display_name' in row
  if (intent === 'compare_players' && Array.isArray(result) && result.length === 2 && result.every(isStatRow)) return 'comparison'
  if (intent === 'leaderboard' && Array.isArray(result) && result.length > 0 && result.every(isStatRow)) return 'leaderboard'
  if (PROFILE_INTENTS.has(intent) && !Array.isArray(result) && isStatRow(result)) return 'profile'
  if (intent === 'matchup' && !Array.isArray(result) && isMatchupRow(result)) return 'matchup'
  if (intent === 'matchup_discovery' && Array.isArray(result) && result.length > 0 && result.every(isMatchupRow)) return 'matchup_list'
  if (intent === 'record_search' && Array.isArray(result) && (result.length === 0 || recordKind(result[0]))) return 'records'
  return 'data'
}
