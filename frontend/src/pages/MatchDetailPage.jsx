import { useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { api, ApiClientError } from '../api/client'
import { useAsync } from '../utils/useAsync'
import { LoadingState, ErrorState } from '../components/common/States'
import ErrorBoundary from '../components/common/ErrorBoundary'
import ChartRenderer from '../components/charts/ChartRenderer'
import InvestigationView from '../components/structured/InvestigationView'
import { TeamPill } from '../components/dashboard/primitives'
import { formatDate } from '../utils/metaLabels'
import { formatSeason, useSeasonLabels } from '../utils/seasons'
import GroundBackdrop from '../components/media/GroundBackdrop'
import './match-page.css'

const INVESTIGATION_TYPES = [
  ['match_explanation', 'Explain this match'],
  ['loss_analysis', 'Why did they lose?'],
  ['chase_analysis', 'Chase analysis'],
  ['collapse_analysis', 'Collapse analysis'],
  ['turning_point_analysis', 'Turning points'],
  ['innings_comparison', 'Compare innings'],
]

function ResultLine({ match }) {
  if (match.winner) {
    const margin = match.win_by_runs ? `by ${Math.round(match.win_by_runs)} runs` : match.win_by_wickets ? `by ${Math.round(match.win_by_wickets)} wickets` : ''
    return <p className="match-result">{match.winner} won {margin}</p>
  }
  if (match.result_special === 'tie' && match.eliminator_winner) {
    return <p className="match-result">Tied in regulation — {match.eliminator_winner} won the Super Over</p>
  }
  if (match.result_special) return <p className="match-result">{match.result_special}</p>
  return null
}

/** Scoreboard hero: the event line, each side with its innings score in display type
 * (the winner bright, the other dimmed) and the result. */
function MatchHero({ match }) {
  const seasonLabels = useSeasonLabels()
  const regular = match.innings.filter((i) => !i.is_super_over)
  return (
    <header className="match-hero">
      <GroundBackdrop venueId={match.venue_id} />
      <span className="eyebrow">
        IPL {formatSeason(match.season_raw, seasonLabels)} · {formatDate(match.start_date)} · {match.venue_display_name || match.venue_id}
        {match.dls_applied ? ' · DLS' : ''}
      </span>
      <div className="match-hero-board">
        {match.teams.map((team) => {
          const inn = regular.find((i) => i.batting_team === team)
          return (
            <div key={team} className={`match-hero-row ${match.winner === team ? 'won' : match.winner ? 'lost' : ''}`}>
              <TeamPill name={team} />
              <span className="match-hero-team">{team}</span>
              <span className="match-hero-score">{inn ? `${inn.runs}/${inn.wickets}` : '—'}</span>
              <span className="match-hero-overs">{inn ? `${inn.overs_display} ov` : ''}</span>
            </div>
          )
        })}
      </div>
      <ResultLine match={match} />
    </header>
  )
}

export default function MatchDetailPage() {
  const { matchId } = useParams()
  const navigate = useNavigate()
  const { data, error, loading, retry } = useAsync((signal) => api.matchDetail(matchId, signal), [matchId])
  const [highlightRange, setHighlightRange] = useState(null)
  const [investigationType, setInvestigationType] = useState(null)
  const [investigation, setInvestigation] = useState(null)
  const [investigationError, setInvestigationError] = useState(null)
  const [investigationLoading, setInvestigationLoading] = useState(false)
  const scoreChartRef = useRef(null)

  function highlightOvers(startOver, endOver) {
    setHighlightRange([startOver, endOver + 1])
    scoreChartRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }

  async function runInvestigation(type) {
    setInvestigationType(type)
    setInvestigationLoading(true)
    setInvestigationError(null)
    try {
      const response = await api.investigateMatch(matchId, { investigation_type: type })
      setInvestigation(response)
    } catch (err) {
      setInvestigationError(err)
    } finally {
      setInvestigationLoading(false)
    }
  }

  if (loading) return <div className="container"><LoadingState label="Loading match…" /></div>
  if (error) return <div className="container"><ErrorState error={error} onRetry={retry} /></div>
  if (!data) return null

  const { match, visualizations } = data

  return (
    <div className="container match-page">
      <MatchHero match={match} />

      <div className="innings-cards">
        {match.innings.map((inn) => (
          <div className="innings-card" key={inn.innings_number}>
            <h3>{inn.batting_team}</h3>
            <p className="innings-score">
              {inn.runs}/{inn.wickets} <span className="innings-overs">({inn.overs_display} ov)</span>
            </p>
            <p className="innings-phase-line">PP {inn.powerplay_runs} · Mid {inn.middle_runs} · Death {inn.death_runs}</p>
            {inn.is_chase && <p className="innings-chase-line">Chasing {inn.target_runs} — {inn.chase_successful ? 'successful' : 'fell short'}</p>}
          </div>
        ))}
      </div>

      <section className="match-section" ref={scoreChartRef}>
        <h2>Score progression</h2>
        {highlightRange && <p className="highlight-caption">Highlighted: overs {highlightRange[0]}–{highlightRange[1] - 1}</p>}
        <ChartRenderer spec={visualizations.score_progression} highlightRange={highlightRange} />
      </section>

      {visualizations.chase_pressure && (
        <section className="match-section">
          <h2>Chase pressure</h2>
          <ChartRenderer spec={visualizations.chase_pressure} highlightRange={highlightRange} />
        </section>
      )}

      <section className="match-section">
        <h2>Over-by-over runs</h2>
        <ChartRenderer spec={visualizations.over_by_over_runs} />
      </section>

      <section className="match-section">
        <h2>Phase analysis</h2>
        <div className="two-col-charts">
          {match.innings.map((inn) => (
            <ChartRenderer key={inn.innings_number} spec={visualizations[`phase_comparison_innings_${inn.innings_number}`]} />
          ))}
        </div>
      </section>

      {match.partnerships?.length > 0 && (
        <section className="match-section">
          <h2>Partnerships</h2>
          <div className="scroll-x">
            <table className="evidence-table-plain">
              <thead>
                <tr><th>Innings</th><th>Pair</th><th>Runs</th><th>Balls</th><th>Overs</th><th>Ended by</th></tr>
              </thead>
              <tbody>
                {match.partnerships.map((p, i) => (
                  <tr key={i} className="clickable-row" onClick={() => highlightOvers(p.start_over, p.end_over)}>
                    <td>{p.innings_number}</td>
                    <td>{p.batter_a_display_name} &amp; {p.batter_b_display_name}</td>
                    <td>{p.runs}</td>
                    <td>{p.legal_balls}</td>
                    <td>{p.start_over}–{p.end_over}</td>
                    <td>{p.ended_by_dismissal ? `${p.dismissal_kind} (${p.dismissed_player})` : 'unbeaten'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {match.collapses?.length > 0 && (
        <section className="match-section">
          <h2>Collapses</h2>
          {match.collapses.map((c, i) => (
            <div className="collapse-card clickable-row" key={i} onClick={() => highlightOvers(c.start_over, c.end_over)}>
              <span className="collapse-score-line">{c.start_score} → {c.end_score}</span>
              <span>{c.wickets_lost} wickets for {c.runs_added} runs off {c.legal_balls} balls (overs {c.start_over}–{c.end_over})</span>
            </div>
          ))}
        </section>
      )}

      {match.turning_points?.length > 0 && (
        <section className="match-section">
          <h2>Turning-point candidates</h2>
          {match.turning_points.map((tp, i) => (
            <div className="turning-point-card clickable-row" key={i} onClick={() => highlightOvers(tp.start_over, tp.end_over)}>
              <span className="tp-kind">{tp.kind.replace(/_/g, ' ')}</span>
              <p>{tp.description}</p>
              <span className="tp-overs">overs {tp.start_over}–{tp.end_over}</span>
            </div>
          ))}
        </section>
      )}

      <section className="match-section">
        <h2>Investigate this match</h2>
        <div className="investigation-buttons">
          {INVESTIGATION_TYPES.map(([type, label]) => (
            <button key={type} className={`btn-secondary ${investigationType === type ? 'active' : ''}`} onClick={() => runInvestigation(type)}>
              {label}
            </button>
          ))}
          <button className="btn-secondary" onClick={() => navigate(`/ask?q=${encodeURIComponent(`Tell me the story of this match in match ${matchId}`)}`)}>
            Ask about this match →
          </button>
        </div>
        {investigationLoading && <LoadingState label="Investigating…" />}
        {investigationError && <ErrorState error={investigationError instanceof ApiClientError ? investigationError : { code: 'internal_error', message: String(investigationError) }} onRetry={() => runInvestigation(investigationType)} />}
        {investigation && (
          <ErrorBoundary>
            <InvestigationView investigation={investigation.investigation} visualizations={investigation.visualizations} />
          </ErrorBoundary>
        )}
      </section>
    </div>
  )
}
