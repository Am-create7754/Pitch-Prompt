/**
 * Centralized API client (Phase 11 requirement 40: "do not scatter fetch() calls
 * throughout components"). Every request goes through `request()`, which normalizes
 * errors into an `ApiClientError` carrying the backend's structured `ApiError` body
 * (`code`/`message`/`candidates` -- see `ipl_intelligence.api.models.ApiError`) so
 * components can branch on `code` (e.g. "ambiguous" -> show candidate picker)
 * instead of parsing a message string.
 *
 * Base URL is `''` in dev (Vite's proxy forwards `/api/*` to the FastAPI backend --
 * see vite.config.js) and can be overridden via `VITE_API_BASE_URL` for a
 * production-style build served separately from the API.
 */

const BASE_URL = import.meta.env.VITE_API_BASE_URL || ''

export class ApiClientError extends Error {
  /** @param {string} message @param {string} code @param {Array<{id:string,display_name:string}>} candidates @param {number} status */
  constructor(message, code, candidates, status) {
    super(message)
    this.name = 'ApiClientError'
    this.code = code
    this.candidates = candidates || []
    this.status = status
  }
}

/**
 * @param {string} path e.g. "/api/players/search"
 * @param {{method?: string, params?: Record<string,any>, body?: any, signal?: AbortSignal}} [options]
 */
async function request(path, options = {}) {
  const { method = 'GET', params, body, signal } = options
  const url = new URL(BASE_URL + path, window.location.origin)
  if (params) {
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== null && value !== '') url.searchParams.set(key, value)
    }
  }

  let response
  try {
    response = await fetch(url, {
      method,
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
      signal,
    })
  } catch (networkError) {
    if (networkError.name === 'AbortError') throw networkError
    throw new ApiClientError('Could not reach the IPL Intelligence API. Is the backend running?', 'network_error', [], 0)
  }

  if (response.status === 204) return null
  let payload = null
  try {
    payload = await response.json()
  } catch {
    // A non-JSON response (e.g. a raw 500 from an unrelated proxy) -- fall through
    // to the generic error below rather than throwing a confusing parse error.
  }

  if (!response.ok) {
    const code = payload?.code || 'internal_error'
    const message = payload?.message || `Request failed (${response.status}).`
    throw new ApiClientError(message, code, payload?.candidates, response.status)
  }
  return payload
}

export const api = {
  health: () => request('/api/health'),
  meta: () => request('/api/meta'),

  ask: (body, signal) => request('/api/ask', { method: 'POST', body, signal }),

  searchPlayers: (q, signal) => request('/api/players/search', { params: { q }, signal }),
  playerProfile: (playerId, signal) => request(`/api/players/${encodeURIComponent(playerId)}`, { signal }),
  playerStory: (playerId, params, signal) => request(`/api/players/${encodeURIComponent(playerId)}/story`, { params, signal }),
  // Phase 15: Player DNA + similar players, and a pairwise DNA comparison.
  playerDna: (playerId, signal) => request(`/api/players/${encodeURIComponent(playerId)}/dna`, { signal }),
  compareDna: (playerId, otherId, role, signal) =>
    request(`/api/players/${encodeURIComponent(playerId)}/dna/compare/${encodeURIComponent(otherId)}`, { params: { role }, signal }),
  // Phase 16: archetypes, strengths/weaknesses, and "similar but stronger here".
  playerWeaknesses: (playerId, role, signal) =>
    request(`/api/players/${encodeURIComponent(playerId)}/weaknesses`, { params: role ? { role } : {}, signal }),
  similarStronger: (playerId, params, signal) =>
    request(`/api/players/${encodeURIComponent(playerId)}/similar-stronger`, { params, signal }),
  archetypes: (role, signal) => request('/api/archetypes', { params: { role }, signal }),

  searchMatches: (q, signal) => request('/api/matches/search', { params: { q }, signal }),
  matchDetail: (matchId, signal) => request(`/api/matches/${encodeURIComponent(matchId)}`, { signal }),
  investigateMatch: (matchId, body, signal) =>
    request(`/api/matches/${encodeURIComponent(matchId)}/investigate`, { method: 'POST', body, signal }),
  matchStory: (matchId, params, signal) => request(`/api/matches/${encodeURIComponent(matchId)}/story`, { params, signal }),

  compare: (body, signal) => request('/api/compare', { method: 'POST', body, signal }),
  matchup: (body, signal) => request('/api/matchup', { method: 'POST', body, signal }),

  leaderboard: (params, signal) => request('/api/leaderboards', { params, signal }),

  // Phase 13: Universal Search + Cricket Detective. Body is {question} or {query}
  // (a structured CricketQuery), plus optional use_ai.
  search: (body, signal) => request('/api/search', { method: 'POST', body, signal }),
  detective: (body, signal) => request('/api/detective', { method: 'POST', body, signal }),
  refineSearch: (body, signal) => request('/api/search/refine', { method: 'POST', body, signal }),
  searchCapabilities: (signal) => request('/api/search/capabilities', { signal }),
  // Phase 17: the autonomous research agent (also reachable through /api/ask).
  research: (body, signal) => request('/api/research', { method: 'POST', body, signal }),
  // Phase 18: Daily Matches -- every international Test / ODI / T20I, analysed after it ends.
  dailyFeed: (params, signal) => request('/api/matchcentre/feed', { params, signal }),
  dailyCoverage: (signal) => request('/api/matchcentre/coverage', { signal }),
  dailyMatch: (matchId, signal) => request(`/api/matchcentre/matches/${encodeURIComponent(matchId)}`, { signal }),
}
