import { Route, Routes, useLocation } from 'react-router-dom'
import NavBar from './components/layout/NavBar'
import Footer from './components/layout/Footer'
import ErrorBoundary from './components/common/ErrorBoundary'
import AskPage from './pages/AskPage'
import PlayersPage from './pages/PlayersPage'
import PlayerDetailPage from './pages/PlayerDetailPage'
import MatchesPage from './pages/MatchesPage'
import MatchDetailPage from './pages/MatchDetailPage'
import ComparePage from './pages/ComparePage'
import LeaderboardsPage from './pages/LeaderboardsPage'
import SearchPage from './pages/SearchPage'
import ArchetypesPage from './pages/ArchetypesPage'
import DailyPage from './pages/DailyPage'
import DailyMatchPage from './pages/DailyMatchPage'
import CreditsPage from './pages/CreditsPage'
import { STATIC_DEMO } from './api/client'

export default function App() {
  const location = useLocation()
  // Keyed by the section (first path segment), so moving between sections replays the
  // page-enter animation but scrubbing within a page never re-mounts it.
  const section = location.pathname.split('/')[1] || 'ask'
  return (
    <>
      <NavBar />
      <main className="app-main" id="main-content">
        {STATIC_DEMO && (
          <p className="demo-note container">
            Online demo: a saved snapshot of real results — leaderboards, top players, recent matches, Daily Matches and the example questions. Run it locally for every query.
          </p>
        )}
        <ErrorBoundary>
          <div className="page-enter" key={section}>
          <Routes>
            <Route path="/" element={<AskPage />} />
            <Route path="/ask" element={<AskPage />} />
            <Route path="/players" element={<PlayersPage />} />
            <Route path="/players/:playerId" element={<PlayerDetailPage />} />
            <Route path="/matches" element={<MatchesPage />} />
            <Route path="/matches/:matchId" element={<MatchDetailPage />} />
            <Route path="/compare" element={<ComparePage />} />
            <Route path="/leaderboards" element={<LeaderboardsPage />} />
            <Route path="/search" element={<SearchPage />} />
            <Route path="/archetypes" element={<ArchetypesPage />} />
            <Route path="/daily" element={<DailyPage />} />
            <Route path="/daily/:matchId" element={<DailyMatchPage />} />
            <Route path="/credits" element={<CreditsPage />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
          </div>
        </ErrorBoundary>
      </main>
      <Footer />
    </>
  )
}

function NotFound() {
  return (
    <div className="container">
      <h1>Page not found</h1>
      <p>That route doesn't exist in the IPL Intelligence product.</p>
    </div>
  )
}
