/**
 * Deterministic, capability-based follow-up suggestions (Phase 11 requirement 31:
 * "prefer deterministic suggestions based on available capabilities... do not
 * generate irrelevant generic prompts"). Every suggestion here maps to a real,
 * already-implemented question shape (`nlu.rules`) -- never an invented capability.
 */
export function suggestFollowUps(response) {
  if (response.story?.story_type === 'player_comparison') {
    const entities = [...new Set(response.story.dimension_results.flatMap((d) => Object.keys(d.metric_values)))]
    const [a, b] = entities
    const suggestions = []
    if (response.story.depth !== 'deep_dive') suggestions.push(`Compare ${a} and ${b} deeply`)
    if (!response.story.dimension_results.some((d) => d.dimension.startsWith('death'))) {
      suggestions.push(`Who has been better at the death: ${a} or ${b}?`)
    }
    suggestions.push(`Tell me ${a}'s IPL career story`)
    return suggestions
  }

  if (response.investigation) {
    const matchId = response.investigation.match_id
    const suggestions = []
    if (response.investigation.investigation_type !== 'turning_point_analysis') {
      suggestions.push(`What was the turning point of the match in match ${matchId}?`)
    }
    if (response.investigation.investigation_type !== 'innings_comparison') {
      suggestions.push(`Compare the two innings in match ${matchId}`)
    }
    return suggestions
  }

  if (response.search && !response.search.errors?.length && response.search.result_count > 0) {
    // Phase 13 search follow-ups -- each is a refinement `search.parser.parse_refinement`
    // understands, applied to the previous structured query (never a new guess).
    const q = response.search.query
    const suggestions = []
    if (!q.date_from && !q.season) suggestions.push('Only after 2020')
    if (q.innings == null && ['match', 'innings', 'team_innings'].includes(q.target)) suggestions.push('Only chases')
    if (response.search.total_count > 5) suggestions.push('Top 5')
    return suggestions
  }

  if (response.story?.story_type === 'player_career') {
    return [`Tell me the story of this match`]
  }

  if (response.simple_result?.result?.batter_display_name) {
    const { batter_display_name: batter, bowler_display_name: bowler } = response.simple_result.result
    return [`${batter} vs ${bowler} at the death`, `${batter}'s career story`]
  }

  return []
}
