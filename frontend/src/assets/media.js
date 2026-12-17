/**
 * Freely licensed pictures and ground locations from Wikidata + Wikimedia Commons
 * (built by scripts/fetch_media.py into public/media/*.json). Loaded once, lazily, and
 * shared: every image comes with its author and licence, which the UI shows wherever
 * the picture is shown (Commons licences require attribution).
 */
import { useSyncExternalStore } from 'react'

// Replaced (never mutated) on every load, so useSyncExternalStore sees the change.
let store = { players: null, venues: null }
const listeners = new Set()
let started = false

function emit() {
  for (const l of listeners) l()
}

async function load(name) {
  try {
    const res = await fetch(`${import.meta.env.BASE_URL}media/${name}.json`)
    if (!res.ok) throw new Error(String(res.status))
    const data = await res.json()
    delete data._meta
    store = { ...store, [name]: data }
  } catch {
    store = { ...store, [name]: {} } // no media file -> initials / no map, never an error
  }
  emit()
}

function ensureLoaded() {
  if (started || typeof fetch === 'undefined' || import.meta.env?.MODE === 'test') return
  started = true
  load('players')
  load('venues')
}

function subscribe(listener) {
  ensureLoaded()
  listeners.add(listener)
  return () => listeners.delete(listener)
}

/** { url, author, license, license_url, page, wikidata } or null. */
export function usePlayerMedia(playerId) {
  return useSyncExternalStore(subscribe, () => (playerId && store.players?.[playerId]) || null, () => null)
}

/** { lat, lon, label, wikidata, photo: {url, author, license, ...} | null } or null. */
export function useVenueMedia(venueId) {
  return useSyncExternalStore(subscribe, () => (venueId && store.venues?.[venueId]) || null, () => null)
}

/** Every Commons picture known, for the credits page. */
export function useAllMedia() {
  return useSyncExternalStore(subscribe, () => store, () => store)
}

/** "Photo: Author · CC BY-SA 4.0 · Wikimedia Commons" */
export function creditText(m) {
  if (!m) return ''
  return `Photo: ${m.author} · ${m.license} · Wikimedia Commons`
}

/** Tests only: put known media into the store. */
export function __setMediaForTests(players = {}, venues = {}) {
  store = { players, venues }
  emit()
}
