import { useEffect, useRef } from 'react'
import './media.css'

/** A ground's location on an OpenStreetMap map (Leaflet, loaded only when a map is
 * shown). Coordinates come from Wikidata via scripts/fetch_media.py; the tile
 * attribution OpenStreetMap requires is always visible. */
export default function VenueMap({ lat, lon, label, height = 220 }) {
  const ref = useRef(null)
  useEffect(() => {
    let map
    let cancelled = false
    Promise.all([import('leaflet'), import('leaflet/dist/leaflet.css')]).then(([L]) => {
      if (cancelled || !ref.current) return
      map = L.map(ref.current, { zoomControl: false, attributionControl: true, scrollWheelZoom: false, dragging: true })
      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 18,
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
      }).addTo(map)
      const icon = L.divIcon({ className: 'venue-pin', html: '<span></span>', iconSize: [22, 22], iconAnchor: [11, 11] })
      L.marker([lat, lon], { icon, title: label }).addTo(map)
      map.setView([lat, lon], 14)
      L.control.zoom({ position: 'bottomright' }).addTo(map)
    })
    return () => {
      cancelled = true
      map?.remove()
    }
  }, [lat, lon, label])
  return <div ref={ref} className="venue-map" style={{ height }} role="img" aria-label={`Map: ${label}`} />
}
