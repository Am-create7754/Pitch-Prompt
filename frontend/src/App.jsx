import { Route, Routes } from 'react-router-dom'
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

export default function App() {
  return (
    <>
      <NavBar />
      <main className="app-main" id="main-content">
        <ErrorBoundary>
          <Routes>
            <Route path="/" element={<AskPage />} />
            <Route path="/ask" element={<AskPage />} />
            <Route path="/players" element={<PlayersPage />} />
            <Route path="/players/:playerId" element={<PlayerDetailPage />} />
            <Route path="/matches" element={<MatchesPage />} />
            <Route path="/matches/:matchId" element={<MatchDetailPage />} />
            <Route path="/compare" element={<ComparePage />} />
            <Route path="/leaderboards" element={<LeaderboardsPage />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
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
