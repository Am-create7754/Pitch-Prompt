import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
import './layout.css'

const LINKS = [
  { to: '/ask', label: 'Ask' },
  { to: '/daily', label: 'Daily Matches', tag: 'New' },
  { to: '/search', label: 'Search' },
  { to: '/players', label: 'Players' },
  { to: '/matches', label: 'IPL Matches' },
  { to: '/compare', label: 'Compare' },
  { to: '/leaderboards', label: 'Leaderboards' },
  { to: '/archetypes', label: 'Archetypes' },
]

/** The PitchPrompt mark: a ball's seam drawn as two arcs. */
export function BrandMark({ size = 28 }) {
  return (
    <svg className="brand-mark" width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <defs>
        <radialGradient id="pp-ball" cx="35%" cy="30%" r="75%">
          <stop offset="0%" stopColor="#e9ff9e" />
          <stop offset="55%" stopColor="#c6ff3d" />
          <stop offset="100%" stopColor="#6f9e18" />
        </radialGradient>
      </defs>
      <circle cx="16" cy="16" r="14" fill="url(#pp-ball)" />
      <path d="M9 5.5c4.5 5.5 4.5 15.5 0 21" fill="none" stroke="#0a0d06" strokeWidth="1.6" strokeLinecap="round" strokeDasharray="1.6 2.2" />
      <path d="M23 5.5c-4.5 5.5-4.5 15.5 0 21" fill="none" stroke="#0a0d06" strokeWidth="1.6" strokeLinecap="round" strokeDasharray="1.6 2.2" />
    </svg>
  )
}

/** A floating glass bar; a lime pill slides under the active section. */
export default function NavBar() {
  const location = useLocation()
  const navRef = useRef(null)
  const [pill, setPill] = useState(null)

  const measure = useCallback(() => {
    const active = navRef.current?.querySelector('.nav-link.active')
    setPill(active ? { left: active.offsetLeft, width: active.offsetWidth } : null)
  }, [])

  useLayoutEffect(() => {
    measure()
    navRef.current?.querySelector('.nav-link.active')?.scrollIntoView?.({ block: 'nearest', inline: 'nearest' })
  }, [location.pathname, measure])

  // Link widths change once the web fonts arrive and whenever the bar resizes --
  // re-measure then, or the pill drifts off its link.
  useEffect(() => {
    const nav = navRef.current
    if (!nav) return undefined
    document.fonts?.ready?.then(measure)
    if (typeof ResizeObserver === 'undefined') return undefined
    const ro = new ResizeObserver(measure)
    ro.observe(nav)
    return () => ro.disconnect()
  }, [measure])

  return (
    <header className="nav-wrap">
      <div className="nav-bar glass">
        <NavLink to="/" className="nav-brand" aria-label="PitchPrompt home">
          <BrandMark />
          <span>Pitch<b>Prompt</b></span>
        </NavLink>
        <nav aria-label="Primary" ref={navRef}>
          {pill && <span className="nav-pill" style={{ transform: `translateX(${pill.left}px)`, width: pill.width }} aria-hidden="true" />}
          {LINKS.map((l) => (
            <NavLink key={l.to} to={l.to} className={({ isActive }) => (isActive ? 'nav-link active' : 'nav-link')}>
              {l.label}
              {l.tag && <span className="nav-tag">{l.tag}</span>}
            </NavLink>
          ))}
        </nav>
      </div>
    </header>
  )
}
