import { formatStat } from '../../utils/statFormat'

/** Every DNA value is a rate or a percentage: always 2 decimals (CLAUDE.md rule 20). */
export function dnaValue(value) {
  return formatStat(value, 'strike_rate')
}

/** 1 -> "1st", 92 -> "92nd", 13 -> "13th". */
export function ordinal(n) {
  const v = Math.round(n)
  const s = ['th', 'st', 'nd', 'rd']
  const m = v % 100
  return `${v}${s[(m - 20) % 10] || s[m] || s[0]}`
}

const PHASE_AREA = { powerplay: 'the powerplay', middle: 'the middle overs', death: 'the death overs' }

/** The words that map a finding back to its DNA dimension in a follow-up question
 * ("players similar to X but stronger in the death overs"). */
export function areaPhrase(finding) {
  const phase = finding.dimension_key?.split('_')[0]
  return PHASE_AREA[phase] || finding.title.toLowerCase()
}
