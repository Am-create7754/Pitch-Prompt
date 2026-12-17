/**
 * Removable "active condition" chips for a structured CricketQuery (Phase 13). Pure
 * presentation of the AST the backend returned -- no cricket logic here: removing a
 * chip just drops that condition/filter from the query, which is then resubmitted and
 * re-validated by the backend.
 */

const OP_SYMBOL = { '=': '=', '!=': '≠', '>': '>', '>=': '≥', '<': '<', '<=': '≤', between: 'between', in: 'in' }

const FILTER_LABELS = {
  team: 'team', opponent_team: 'vs', venue: 'venue', season: 'season', date_from: 'from', date_to: 'to',
  phase: 'phase', player: 'player', batter: 'batter', bowler: 'bowler',
}

function checkpointText(cp) {
  if (!cp) return ''
  if (cp.before_score != null) return ` before ${cp.before_score}`
  if (cp.after_over != null) return ` after ${cp.after_over + 1} ov`
  if (cp.at_over != null) return ` after ${cp.at_over + 1} ov`
  if (cp.after_balls != null) return ` after ${cp.after_balls} balls`
  return ''
}

function conditionText(c) {
  const field = c.field.replace(/_/g, ' ')
  if (c.field === 'chase_successful') return c.value ? 'successful chase' : 'failed chase'
  if (c.op === 'between') return `${field}${checkpointText(c.checkpoint)} ${c.value}–${c.value2}`
  return `${field}${checkpointText(c.checkpoint)} ${OP_SYMBOL[c.op] || c.op} ${c.value}`
}

/** @returns {{key: string, label: string, remove: (q: object) => object}[]} */
export function queryChips(query) {
  if (!query) return []
  const chips = (query.conditions || []).map((c, i) => ({
    key: `c${i}`,
    label: conditionText(c),
    remove: (q) => ({ ...q, conditions: q.conditions.filter((_, j) => j !== i) }),
  }))
  for (const [name, label] of Object.entries(FILTER_LABELS)) {
    if (query[name] != null && query[name] !== '') {
      chips.push({ key: name, label: `${label}: ${query[name]}`, remove: (q) => ({ ...q, [name]: null }) })
    }
  }
  if (query.innings != null) {
    chips.push({ key: 'innings', label: query.innings === 2 ? 'chasing' : 'batting first', remove: (q) => ({ ...q, innings: null }) })
  }
  return chips
}
