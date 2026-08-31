import { useAsync } from '../../utils/useAsync'
import { api } from '../../api/client'
import './layout.css'

/** Phase 11 requirement 52: unobtrusive product metadata for trust -- dataset
 * coverage/scale, never implying live coverage. */
export default function Footer() {
  const { data: meta } = useAsync((signal) => api.meta(signal), [])
  if (!meta) return null

  return (
    <footer className="app-footer">
      <div className="container app-footer-inner">
        <span>
          Historical IPL data ({meta.data_source}), seasons {meta.season_min}–{meta.season_max}
        </span>
        <span>
          {meta.match_count.toLocaleString()} matches · {meta.delivery_count.toLocaleString()} deliveries · {meta.player_count.toLocaleString()} players
        </span>
        <span>{meta.ai_configured ? `AI-assisted answers enabled (${meta.ai_provider})` : 'Deterministic mode — no AI provider configured'}</span>
      </div>
    </footer>
  )
}
