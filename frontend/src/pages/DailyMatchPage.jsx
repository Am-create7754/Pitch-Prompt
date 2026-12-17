import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api/client'
import { ErrorState, LoadingState } from '../components/common/States'
import { FORMAT_LABEL, GENDER_LABEL, formatDate, scoreText } from '../components/daily/dailyFormat'
import InningsDeepDive, { VenueCard } from '../components/daily/InningsDeepDive'
import { Manhattan, ProjectionTrack, Worm } from '../components/daily/MatchCharts'
import { ArrivalCard, CreasePanel, EventToast, MatchStrip, ProjectionPanel } from '../components/daily/Replay'
import { TeamMark } from '../components/daily/ScoreTicket'
import { useAsync } from '../utils/useAsync'
import GroundBackdrop from '../components/media/GroundBackdrop'
import '../components/dashboard/dashboard.css'
import '../components/daily/daily.css'

const SPEEDS = [1, 4, 12, 30]

/** One match: the broadcast-style replay (strip scrubber + synced scoreboard, crease,
 * charts and "what history says"), then the full scorecards and the ground. */
export default function DailyMatchPage() {
  const { matchId } = useParams()
  const { data, error, loading, retry } = useAsync((signal) => api.dailyMatch(matchId, signal), [matchId])
  if (loading) return <div className="container answer-surface wire"><LoadingState label="Building the match analysis…" /></div>
  if (error) return <div className="container answer-surface wire"><ErrorState error={error} onRetry={retry} /></div>
  return <MatchView analysis={data} />
}

function MatchView({ analysis }) {
  const { header, innings, timeline, players, projections, venue, notes } = analysis
  const last = timeline.length - 1
  const [cursor, setCursor] = useState(last)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(4)
  const [arrival, setArrival] = useState(null)
  const timer = useRef(null)

  const names = useMemo(() => {
    const out = {}
    for (const inn of innings) {
      for (const b of inn.batting) if (b.player_id) out[b.player_id] = b.name
      for (const b of inn.bowling) if (b.player_id) out[b.player_id] = b.name
    }
    return out
  }, [innings])

  // First ball of each player in each innings, to know who just arrived.
  const firstSeen = useMemo(() => {
    const seen = new Map()
    for (const b of timeline) {
      for (const [pid, role] of [[b.batter_id, 'batter'], [b.non_striker_id, 'batter'], [b.bowler_id, 'bowler']]) {
        const key = `${b.innings}:${pid}:${role}`
        if (pid && !seen.has(key)) seen.set(key, b.i)
      }
    }
    const byBall = new Map()
    for (const [key, i] of seen) {
      const [, pid, role] = key.split(':')
      if (!byBall.has(i)) byBall.set(i, [])
      byBall.get(i).push({ pid, role })
    }
    return byBall
  }, [timeline])

  // An arrival card stays for a few seconds, then gets out of the way.
  useEffect(() => {
    if (!arrival) return undefined
    const t = setTimeout(() => setArrival(null), 6000)
    return () => clearTimeout(t)
  }, [arrival])

  const cursorRef = useRef(cursor)
  useEffect(() => {
    cursorRef.current = cursor
  }, [cursor])

  useEffect(() => {
    if (!playing) return undefined
    timer.current = setInterval(() => {
      const next = cursorRef.current + 1
      if (next > last) {
        setPlaying(false)
        return
      }
      setCursor(next)
      // A player card when someone arrives during playback (not when scrubbing).
      const arrivals = firstSeen.get(next)
      const pick = arrivals?.find((a) => a.role === 'batter') || arrivals?.[0]
      if (pick && players[pick.pid]) setArrival({ card: players[pick.pid], role: pick.role })
    }, Math.max(16, 600 / speed))
    return () => clearInterval(timer.current)
  }, [playing, speed, last, firstSeen, players])

  const ball = timeline[cursor]
  const inn = innings.find((i) => i.innings_number === ball?.innings)
  const overNo = ball ? Number(String(ball.over_label).split('.')[0]) : 0
  const overBalls = timeline.filter((b) => b.innings === ball?.innings && Number(String(b.over_label).split('.')[0]) === overNo && b.i <= cursor)
  const projection = [...projections].reverse().find((p) => p.i <= cursor && p.innings === ball?.innings) || null
  const atEnd = cursor === last

  const jumpWicket = (dir) => {
    const list = timeline.filter((b) => b.wicket).map((b) => b.i)
    const next = dir > 0 ? list.find((i) => i > cursor) : [...list].reverse().find((i) => i < cursor)
    if (next !== undefined) setCursor(next)
  }
  const inningsStarts = innings.map((i) => timeline.findIndex((b) => b.innings === i.innings_number)).filter((i) => i >= 0)

  // Scoreboard as of the cursor: completed innings from the scorecard, the live one from the ball.
  const board = innings.map((i) => {
    if (!ball || i.innings_number < ball.innings) return { ...i, state: 'done' }
    if (i.innings_number === ball.innings) return { ...i, runs: ball.score, wickets: ball.wickets, overs: ball.overs, state: atEnd ? 'done' : 'live' }
    return { ...i, state: 'ahead' }
  })

  return (
    <div className="container answer-surface wire match">
      <Link to="/daily" className="match-back">← The Match Wire</Link>
      <header className="hero">
        <GroundBackdrop venueId={header.venue_id} />
        <div className="hero-meta">
          <span className="wire-section-tag"><span className="wire-pulse" aria-hidden="true" /> Daily match analysis</span>
          <span className={`wire-format wire-format-${header.format}`}>{FORMAT_LABEL[header.format]}</span>
          <span>{GENDER_LABEL[header.gender]}</span>
          <span>{header.event_name}</span>
          <span>{header.venue_name}{header.city ? `, ${header.city}` : ''}</span>
          <span>{header.dates.length > 1 ? `${formatDate(header.dates[0])} – ${formatDate(header.dates[header.dates.length - 1])}` : formatDate(header.dates[0])}</span>
        </div>
        <div className="hero-board">
          {header.teams.map((team, k) => {
            const inns = board.filter((i) => i.batting_team === team && !i.is_super_over && i.state !== 'ahead')
            return (
              <div key={team} className={`hero-team ${header.winner === team && atEnd ? 'won' : ''}`}>
                <TeamMark name={team} side={k === 0 ? 'a' : 'b'} />
                <span className="hero-name">{team}</span>
                <span className="hero-score">
                  {inns.length ? inns.map((i, j) => (
                    <span key={i.innings_number} className={i.state === 'live' ? 'live' : ''}>
                      {j > 0 && <span className="hero-amp"> & </span>}{scoreText(i)}
                    </span>
                  )) : <span className="hero-yet">yet to bat</span>}
                </span>
                <span className="hero-overs">{inns.length > 0 && header.format !== 'Test' ? `${inns[inns.length - 1].overs} ov` : ''}</span>
              </div>
            )
          })}
        </div>
        <p className="hero-result">{atEnd ? header.result : `Replay · innings ${ball?.innings}, over ${ball?.over_label}`}</p>
        <p className="hero-sub">
          Toss: {header.toss_winner} chose to {header.toss_decision}
          {header.player_of_match.length > 0 && <> · Player of the match: {header.player_of_match.map((p) => p.name).join(', ')}</>}
        </p>
      </header>

      <section className="deck" aria-label="Replay">
        <div className="deck-controls">
          <button type="button" className="deck-play" onClick={() => { if (atEnd) setCursor(0); setPlaying((p) => !p) }}
            aria-label={playing ? 'Pause replay' : 'Play replay'}>{playing ? '❚❚' : '▶'}</button>
          <div className="deck-speed" role="group" aria-label="Replay speed">
            {SPEEDS.map((s) => (
              <button key={s} type="button" className={speed === s ? 'on' : ''} aria-pressed={speed === s} onClick={() => setSpeed(s)}>{s}×</button>
            ))}
          </div>
          <button type="button" onClick={() => jumpWicket(-1)}>← Wicket</button>
          <button type="button" onClick={() => jumpWicket(1)}>Wicket →</button>
          {inningsStarts.map((i, k) => (
            <button key={i} type="button" onClick={() => setCursor(i)}>{innings[k]?.is_super_over ? 'Super Over' : `Inns ${k + 1}`}</button>
          ))}
          <button type="button" onClick={() => { setPlaying(false); setCursor(last) }}>End</button>
          <span className="deck-pos">{ball?.over_label} · {ball?.score}/{ball?.wickets}</span>
        </div>
        <MatchStrip timeline={timeline} innings={innings} cursor={cursor} onSeek={(i) => { setPlaying(false); setCursor(i) }} />
        <EventToast ball={ball} />
        <ArrivalCard key={arrival?.card.player_id} card={arrival?.card} role={arrival?.role} onClose={() => setArrival(null)} />
        <div className="deck-panels">
          <CreasePanel ball={ball} names={names} innings={inn} overBalls={overBalls} />
          <ProjectionPanel projection={projection} format={header.format} />
        </div>
      </section>

      <section className="charts" aria-label="Charts">
        <Worm innings={innings} ball={ball} teams={header.teams} />
        <Manhattan inn={inn} ball={ball} />
        <ProjectionTrack projections={projections} ball={ball} inn={inn} timeline={timeline} />
      </section>

      <InningsDeepDive innings={innings} />

      <div className="match-foot">
        <VenueCard venue={venue} />
        <section className="notes" aria-label="About this analysis">
          <span className="venue-kicker">About this analysis</span>
          <ul>{notes.map((n) => <li key={n}>{n}</li>)}</ul>
        </section>
      </div>
    </div>
  )
}
