import { useEffect, useState } from 'react'
import { api } from '../api/client'

/**
 * Display labels the backend derives from the dataset and serves once via
 * `/api/meta`: season keys -> IPL year, team ids -> team names, venue ids -> venue
 * names. Loaded once per page and shared, so result rows can show names without
 * the browser guessing them from an id.
 */

let cached = null

export function loadMeta() {
  if (!cached) {
    cached = api
      .meta()
      .then((meta) => meta || {})
      .catch(() => {
        cached = null // retry next time rather than caching a failure
        return {}
      })
  }
  return cached
}

const EMPTY = { seasons: {}, teams: {}, venues: {} }

export function useMetaLabels() {
  const [labels, setLabels] = useState(EMPTY)
  useEffect(() => {
    let alive = true
    loadMeta().then((meta) => {
      if (alive) setLabels({ seasons: meta.season_labels || {}, teams: meta.team_labels || {}, venues: meta.venue_labels || {} })
    })
    return () => {
      alive = false
    }
  }, [])
  return labels
}

/** A team or venue id shown by its dataset name; an unknown id keeps its own text
 * (underscores as spaces), never a guessed name. */
export function labelFor(id, labels) {
  if (id === null || id === undefined || id === '') return '—'
  return labels?.[id] || String(id).replace(/_/g, ' ')
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** "2016-05-18" -> "18 May 2016". Parsed from the text (no timezone shift); anything
 * that isn't an ISO date is shown as-is. */
export function formatDate(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ''))
  if (!m) return iso ? String(iso) : '—'
  return `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]} ${m[1]}`
}
