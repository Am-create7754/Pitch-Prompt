import PlayerAvatar from '../player/PlayerAvatar'
import { EVENT_LABEL, num, pct } from './dailyFormat'

/** The match strip: every delivery as one tick (height = runs, colour = what
 * happened), innings separated -- and the scrubber for the whole replay. */
export function MatchStrip({ timeline, innings, cursor, onSeek }) {
  const n = timeline.length
  const W = 1000
  const H = 64
  const step = W / Math.max(n, 1)
  const xOf = (i) => i * step
  const breaks = []
  for (let i = 1; i < n; i++) if (timeline[i].innings !== timeline[i - 1].innings) breaks.push(i)
  const seek = (evt) => {
    const box = evt.currentTarget.getBoundingClientRect()
    const ratio = Math.min(Math.max((evt.clientX - box.left) / box.width, 0), 1)
    onSeek(Math.min(n - 1, Math.round(ratio * (n - 1))))
  }
  const onKey = (evt) => {
    if (evt.key === 'ArrowRight') onSeek(Math.min(n - 1, cursor + 1))
    else if (evt.key === 'ArrowLeft') onSeek(Math.max(0, cursor - 1))
    else if (evt.key === 'Home') onSeek(0)
    else if (evt.key === 'End') onSeek(n - 1)
    else return
    evt.preventDefault()
  }
  const t = timeline[cursor]
  return (
    <div className="strip-wrap">
      <svg
        className="strip"
        viewBox={`0 0 ${W} ${H}`}
        preserveAspectRatio="none"
        role="slider"
        tabIndex={0}
        aria-label="Replay position"
        aria-valuemin={1}
        aria-valuemax={n}
        aria-valuenow={cursor + 1}
        aria-valuetext={t ? `Innings ${t.innings}, over ${t.over_label}: ${t.score}/${t.wickets}` : ''}
        onPointerDown={(e) => { e.currentTarget.setPointerCapture?.(e.pointerId); seek(e) }}
        onPointerMove={(e) => { if (e.buttons) seek(e) }}
        onKeyDown={onKey}
      >
        {timeline.map((b, i) => {
          const kind = b.wicket ? 'w' : b.events.includes('six') ? 's' : b.events.includes('four') ? 'f' : b.total > 0 ? 'r' : 'd'
          const h = b.wicket ? H : kind === 'd' ? 4 : Math.min(H, 8 + b.total * 8)
          return <rect key={i} className={`tick tick-${kind} ${i > cursor ? 'ahead' : ''}`} x={xOf(i)} y={H - h} width={Math.max(step * 0.82, 0.6)} height={h} />
        })}
        {breaks.map((i) => <line key={i} className="strip-break" x1={xOf(i)} x2={xOf(i)} y1="0" y2={H} />)}
        <line className="strip-cursor" x1={xOf(cursor) + step / 2} x2={xOf(cursor) + step / 2} y1="0" y2={H} />
      </svg>
      <div className="strip-innings" aria-hidden="true">
        {innings.map((inn) => {
          const first = timeline.findIndex((b) => b.innings === inn.innings_number)
          return first < 0 ? null : (
            <span key={inn.innings_number} style={{ left: `${(first / n) * 100}%` }}>
              {inn.is_super_over ? 'SO' : `${inn.innings_number} · ${inn.batting_team}`}
            </span>
          )
        })}
      </div>
      <div className="strip-legend" aria-hidden="true">
        <span><i className="lg-d" /> dot</span><span><i className="lg-r" /> runs</span><span><i className="lg-f" /> four</span>
        <span><i className="lg-s" /> six</span><span><i className="lg-w" /> wicket</span>
      </div>
    </div>
  )
}

function BallChip({ b }) {
  const label = b.wicket ? 'W' : b.extra_type === 'wd' ? `${b.total}wd` : b.extra_type === 'nb' ? `${b.total}nb`
    : b.extra_type === 'lb' ? `${b.total}lb` : b.extra_type === 'b' ? `${b.total}b` : String(b.total)
  const cls = b.wicket ? 'w' : b.events.includes('six') ? 's' : b.events.includes('four') ? 'f' : b.total === 0 ? 'd' : 'r'
  return <span className={`ball ball-${cls}`} title={`${b.over_label}`}>{b.total === 0 && !b.wicket && !b.extra_type ? '•' : label}</span>
}

/** Who is at the crease, the bowler, the stand, this over, and the chase equation --
 * all read from the timeline entry at the cursor. */
export function CreasePanel({ ball, names, innings, overBalls }) {
  if (!ball) return null
  const nm = (id) => names[id] || '—'
  const batters = [
    { side: 'on strike', ...ball.striker },
    { side: 'non-striker', ...ball.non_striker },
  ]
  return (
    <div className="crease">
      <div className="crease-batters">
        {batters.map((bt) => (
          <div key={bt.side} className={`crease-batter ${bt.side === 'on strike' ? 'striker' : ''}`}>
            <PlayerAvatar playerId={bt.player_id} name={nm(bt.player_id)} size={40} />
            <span className="crease-name">{nm(bt.player_id)}<small>{bt.side}</small></span>
            <span className="crease-fig">{bt.runs}<small> ({bt.balls})</small></span>
          </div>
        ))}
      </div>
      <div className="crease-bowler">
        <PlayerAvatar playerId={ball.bowler.player_id} name={nm(ball.bowler.player_id)} size={32} />
        <span className="crease-name">{nm(ball.bowler.player_id)}<small>bowling</small></span>
        <span className="crease-fig">
          {ball.bowler.wickets}-{ball.bowler.runs}<small> ({ball.bowler.overs})</small>
        </span>
      </div>
      <div className="crease-row">
        <span className="crease-chip">Stand <b>{ball.partnership_runs}</b> ({ball.partnership_balls})</span>
        {ball.chase && (
          <span className="crease-chip crease-chase">
            Need <b>{ball.chase.runs_needed}</b>
            {ball.chase.balls_left !== null && <> off <b>{ball.chase.balls_left}</b></>}
            {ball.chase.required_rate !== null && <> · RRR <b>{num(ball.chase.required_rate)}</b></>}
          </span>
        )}
        {innings?.target && !ball.chase && <span className="crease-chip">Target {innings.target}</span>}
      </div>
      <div className="crease-over" aria-label="This over">
        <span className="crease-over-label">This over</span>
        {overBalls.map((b) => <BallChip key={b.i} b={b} />)}
      </div>
    </div>
  )
}

/** A player card for an arrival at the crease or a new bowler: career in this format
 * as of the day before the match (from the API), never including this match. */
export function ArrivalCard({ card, role, onClose }) {
  if (!card) return null
  const bat = card.batting
  const bowl = card.bowling
  return (
    <aside className="arrival" aria-live="polite" aria-label={`${card.name} arrives`}>
      <button type="button" className="arrival-close" onClick={onClose} aria-label="Close player card">×</button>
      <span className="arrival-kicker">{role === 'bowler' ? 'Into the attack' : 'New batter'}</span>
      <div className="arrival-head">
        <PlayerAvatar playerId={card.player_id} name={card.name} size={56} />
        <div>
          <strong className="arrival-name">{card.name}</strong>
          <span className="arrival-team">{card.team}</span>
        </div>
      </div>
      {card.first_match ? (
        <p className="arrival-debut">First {card.format === 'T20' ? 'T20I' : card.format} in Cricsheet's records.</p>
      ) : (
        <dl className="arrival-stats">
          {role !== 'bowler' && bat && (
            <>
              <div><dt>Runs</dt><dd>{num(bat.runs)}</dd></div>
              <div><dt>Average</dt><dd>{num(bat.average)}</dd></div>
              <div><dt>Strike rate</dt><dd>{num(bat.strike_rate)}</dd></div>
              <div><dt>100s / 50s</dt><dd>{bat.hundreds} / {bat.fifties}</dd></div>
            </>
          )}
          {(role === 'bowler' || !bat) && bowl && (
            <>
              <div><dt>Wickets</dt><dd>{num(bowl.wickets)}</dd></div>
              <div><dt>Economy</dt><dd>{num(bowl.economy)}</dd></div>
              <div><dt>Average</dt><dd>{num(bowl.bowling_average)}</dd></div>
              <div><dt>Best</dt><dd>{bowl.best_bowling || '—'}</dd></div>
            </>
          )}
        </dl>
      )}
      <p className="arrival-foot">
        {(role === 'bowler' ? bowl : bat)?.matches ?? 0} earlier {card.format === 'T20' ? 'T20Is' : `${card.format}s`} · up to {card.as_of}
      </p>
    </aside>
  )
}

/** "What history says" at the cursor: the latest comparables projection taken at or
 * before this ball -- counts of real earlier innings, shown as counts. */
export function ProjectionPanel({ projection, format }) {
  if (!projection) {
    return (
      <div className="history history-empty">
        <span className="history-kicker">What history says</span>
        <p>Comparable-match projections start at the end of the first over{format === 'Test' ? ' of the fourth innings (every 10 overs)' : ''}.</p>
      </div>
    )
  }
  const p = projection
  return (
    <div className="history">
      <span className="history-kicker">What history says</span>
      <p className="history-state">{p.current}</p>
      {p.kind === 'total' ? (
        <>
          <div className="history-range" role="img" aria-label={`Comparable innings finished between ${p.total_p10} and ${p.total_p90}, middle ${p.total_p50}`}>
            <span className="history-range-lo">{p.total_p10}</span>
            <span className="history-range-bar"><i /></span>
            <span className="history-range-hi">{p.total_p90}</span>
          </div>
          <p className="history-line">
            Sides in this position went on to make <b>{p.total_p50}</b> (the middle of {p.comparables} comparable innings; 8 in 10 of them finished between {p.total_p10} and {p.total_p90}).
          </p>
        </>
      ) : (
        <>
          <div className="history-split" role="img" aria-label={`${p.won} won, ${p.tied_or_drawn} ${p.kind === 'test_fourth' ? 'drawn' : 'tied'}, ${p.lost} lost`}>
            <i className="won" style={{ flexGrow: p.won }} />
            <i className="tied" style={{ flexGrow: p.tied_or_drawn }} />
            <i className="lost" style={{ flexGrow: p.lost }} />
          </div>
          <p className="history-line">
            <b>{p.won}</b> of {p.comparables} comparable {p.kind === 'test_fourth' ? '4th innings' : 'chases'} were won
            ({pct(p.win_rate)}, 95% range {pct(p.win_low)}–{pct(p.win_high)})
            {p.tied_or_drawn ? `, ${p.tied_or_drawn} ${p.kind === 'test_fourth' ? 'drawn' : 'tied'}` : ''}.
          </p>
        </>
      )}
      <p className="history-foot">Earlier {format === 'T20' ? 'T20Is' : `${format}s`} only · {p.window}. A count of real matches, not a forecast.</p>
    </div>
  )
}

export function EventToast({ ball }) {
  if (!ball) return null
  const shown = ball.events.filter((e) => EVENT_LABEL[e])
  if (!shown.length) return null
  return (
    <div className="event-flash" aria-live="polite">
      {shown.map((e) => <span key={e} className={`event-flash-${e.startsWith('partnership') ? 'stand' : e}`}>{EVENT_LABEL[e]}</span>)}
      {ball.wicket && <span className="event-flash-text">{ball.wicket.name} {ball.wicket.text}</span>}
    </div>
  )
}
