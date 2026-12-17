import { useEffect, useState } from 'react'
import { loadMeta } from './metaLabels'

/**
 * Season display labels. The backend's raw season keys ("2007/08", "2009/10",
 * "2020/21") are mapped to the IPL year they're known by using `/api/meta`'s
 * `season_labels`, which the backend derives from when each season's matches were
 * actually played -- no rule on the raw string is right for all of them (2007/08 ->
 * 2008 but 2020/21 -> 2020). An unmapped season shows its raw text, never a guess.
 */

function loadSeasonLabels() {
  return loadMeta().then((meta) => meta?.season_labels || {})
}

export function useSeasonLabels() {
  const [labels, setLabels] = useState({})
  useEffect(() => {
    let alive = true
    loadSeasonLabels().then((l) => alive && setLabels(l))
    return () => {
      alive = false
    }
  }, [])
  return labels
}

export function formatSeason(raw, labels) {
  if (raw === null || raw === undefined || raw === '') return '—'
  return (labels && labels[raw]) || String(raw)
}

/** ['2007/08', '2009', '2009/10'] -> "2008, 2009, 2010". */
export function formatSeasonList(list, labels) {
  if (!Array.isArray(list) || list.length === 0) return '—'
  return list.map((s) => formatSeason(s, labels)).join(', ')
}

/** "2008 – 2026" from a chronological list of raw seasons. */
export function formatSeasonSpan(list, labels) {
  if (!Array.isArray(list) || list.length === 0) return '—'
  const first = formatSeason(list[0], labels)
  const last = formatSeason(list[list.length - 1], labels)
  return first === last ? first : `${first} – ${last}`
}

/** A chart spec with season keys on its x-axis shown by their display labels. Only
 * labels change -- every y value (the data) is untouched. */
export function relabelSeasonAxis(spec, labels) {
  if (!spec || !labels || !Object.keys(labels).length || !Array.isArray(spec.series)) return spec
  let changed = false
  const series = spec.series.map((s) => ({
    ...s,
    points: (s.points || []).map((p) => {
      if (typeof p.x === 'string' && labels[p.x]) {
        changed = true
        return { ...p, x: labels[p.x] }
      }
      return p
    }),
  }))
  if (!changed) return spec
  const categoryLabels = spec.category_labels ? spec.category_labels.map((c) => labels[c] || c) : spec.category_labels
  return { ...spec, series, category_labels: categoryLabels }
}

/** The keys of a season-keyed object in chronological order. Needed because JS
 * objects list integer-like keys ("2009") BEFORE other strings ("2007/08"), so a
 * parsed `{"2007/08": .., "2009": ..}` no longer iterates in season order. Sorted by
 * the season's display year (from match dates), else by its first 4 digits. */
export function chronologicalSeasons(bySeason, labels) {
  const year = (s) => {
    const label = labels && labels[s]
    const n = parseInt(label || String(s).slice(0, 4), 10)
    return Number.isNaN(n) ? Number.MAX_SAFE_INTEGER : n
  }
  return Object.keys(bySeason || {}).sort((a, b) => year(a) - year(b) || String(a).localeCompare(String(b)))
}
