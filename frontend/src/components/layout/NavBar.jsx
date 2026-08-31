import { NavLink } from 'react-router-dom'
import './layout.css'

const LINKS = [
  { to: '/ask', label: 'Ask AI' },
  { to: '/players', label: 'Players' },
  { to: '/matches', label: 'Matches' },
  { to: '/compare', label: 'Compare' },
  { to: '/leaderboards', label: 'Leaderboards' },
]

/** Phase 11 requirement 55: keep primary navigation focused -- 5 items, not 15. */
export default function NavBar() {
  return (
    <header className="nav-bar">
      <div className="container nav-bar-inner">
        <NavLink to="/" className="nav-brand">
          IPL Intelligence
        </NavLink>
        <nav aria-label="Primary">
          {LINKS.map((l) => (
            <NavLink key={l.to} to={l.to} className={({ isActive }) => (isActive ? 'nav-link active' : 'nav-link')}>
              {l.label}
            </NavLink>
          ))}
        </nav>
      </div>
    </header>
  )
}
