/**
 * Team logo mapping: dataset `team_id` -> image URL under frontend/public/teams/.
 * A team without an entry (or whose file fails to load) shows its name only
 * (TeamPill), so the pill never depends on a logo existing.
 */
const TEAM_LOGOS = {}

export function teamLogoUrl(teamId) {
  return (teamId && TEAM_LOGOS[teamId]) || null
}
