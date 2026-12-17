import { Link } from 'react-router-dom'
import { useAsync } from '../../utils/useAsync'
import { api } from '../../api/client'
import { BrandMark } from './NavBar'
import { formatSeason } from '../../utils/seasons'
import './layout.css'

/** Phase 11 requirement 52: unobtrusive product metadata for trust -- dataset
 * coverage/scale, never implying live coverage. */
export default function Footer() {
  const { data: meta } = useAsync((signal) => api.meta(signal), [])
  if (!meta) return null

  return (
    <footer className="app-footer">
      <div className="container app-footer-inner">
        <span className="app-footer-brand"><BrandMark size={18} /> PitchPrompt</span>
        <Link to="/credits" className="app-footer-link">Photo &amp; data credits</Link>
        <span>
          Historical IPL data ({meta.data_source}), seasons {formatSeason(meta.season_min, meta.season_labels)}–{formatSeason(meta.season_max, meta.season_labels)}
        </span>
        <span>
          {meta.match_count.toLocaleString('en-US')} matches · {meta.delivery_count.toLocaleString('en-US')} deliveries · {meta.player_count.toLocaleString('en-US')} players
        </span>
        <span>
          {!meta.ai_configured
            ? 'Deterministic mode — no AI provider configured'
            : meta.ai_unavailable_reason
              ? `Deterministic mode — AI unavailable right now (${meta.ai_provider})`
              : `AI-assisted answers enabled when needed (${meta.ai_provider})`}
        </span>
      </div>
    </footer>
  )
}
