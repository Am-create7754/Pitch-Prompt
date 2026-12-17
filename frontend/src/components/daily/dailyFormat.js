/** Presentation-only helpers for Daily Matches (values arrive computed by the API). */
import { formatDate } from '../../utils/metaLabels'

export const FORMAT_LABEL = { Test: 'Test', ODI: 'ODI', T20: 'T20I' }
export const GENDER_LABEL = { male: 'Men', female: 'Women' }

export { formatDate }

const TEAM_CODES = {
  India: 'IND', Australia: 'AUS', England: 'ENG', 'South Africa': 'SA', 'New Zealand': 'NZ', Pakistan: 'PAK', 'Sri Lanka': 'SL',
  Bangladesh: 'BAN', Afghanistan: 'AFG', 'West Indies': 'WI', Zimbabwe: 'ZIM', Ireland: 'IRE', Netherlands: 'NED',
  Scotland: 'SCO', 'United Arab Emirates': 'UAE', Nepal: 'NEP', Oman: 'OMA', Namibia: 'NAM', 'United States of America': 'USA',
  Canada: 'CAN', 'Papua New Guinea': 'PNG', Kenya: 'KEN', Uganda: 'UGA', Nigeria: 'NGA', 'Hong Kong': 'HK', Germany: 'GER',
}

/** Standard code for common teams ("Netherlands" -> "NED"), else initials / first letters. */
export function teamCode(name) {
  if (TEAM_CODES[name]) return TEAM_CODES[name]
  const words = String(name || '').replace(/[^A-Za-z ]/g, ' ').split(/\s+/).filter(Boolean)
  if (!words.length) return '?'
  if (words.length === 1) return words[0].slice(0, 3).toUpperCase()
  return words.map((w) => w[0]).join('').slice(0, 4).toUpperCase()
}

/** Whole numbers exact, rates to 2 decimals, missing as an em dash. */
export function num(v, digits = 2) {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  return Number.isInteger(v) ? v.toLocaleString('en-US') : v.toFixed(digits)
}

export function pct(v, digits = 0) {
  if (v === null || v === undefined) return '—'
  return `${(v * 100).toFixed(digits)}%`
}

export function scoreText(inn) {
  const w = inn.wickets === 10 ? '' : `/${inn.wickets}`
  return `${inn.runs}${w}${inn.declared ? 'd' : ''}`
}

const TAG_WEIGHT = {
  'Super Over': 9, Tied: 9, 'Last-over finish': 8, 'Big chase': 7, 'Narrow win': 6, 'Follow-on': 5,
  'Innings victory': 4, 'Rain-affected (DLS)': 2,
}

/** The lead story: the most notable match of the newest day (by its deterministic tags). */
export function leadMatch(matches) {
  if (!matches?.length) return null
  const score = (m) => m.tags.reduce((s, t) => s + (TAG_WEIGHT[t] ?? (t.endsWith('total') ? 5 : 3)), 0) + (m.gender === 'male' ? 0.5 : 0)
  return [...matches].sort((a, b) => score(b) - score(a))[0]
}

export const EVENT_LABEL = {
  four: 'FOUR', six: 'SIX', wicket: 'WICKET', fifty: '50', hundred: '100', one_fifty: '150', double_hundred: '200',
  two_fifty: '250', triple_hundred: '300', partnership_50: '50 stand', partnership_100: '100 stand',
  partnership_150: '150 stand', partnership_200: '200 stand',
}

/** "12.3" (cricket notation) -> balls, for chart positioning only. */
export function notationBalls(overs) {
  const [o, b] = String(overs).split('.')
  return Number(o) * 6 + Number(b || 0)
}

/** One colour per team (first-listed = A), so a line always matches its team badge. */
export function teamColor(team, teams) {
  return team === teams?.[0] ? 'var(--wire-a)' : 'var(--wire-b)'
}
