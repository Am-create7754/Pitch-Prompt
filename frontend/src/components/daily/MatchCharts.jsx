import { notationBalls, num, teamColor } from './dailyFormat'

/** Replay-synced charts. Every plotted value comes from the analysis payload (per-over
 * runs and cumulative scores, fall of wickets, projections); this file only positions
 * them, revealing each innings up to the replay cursor. */



function axisTicks(max, target = 5) {
  const raw = max / target
  const pow = 10 ** Math.floor(Math.log10(Math.max(raw, 1)))
  const step = [1, 2, 5, 10].map((m) => m * pow).find((s) => s >= raw) || pow * 10
  const out = []
  for (let v = 0; v <= max + 1e-9; v += step) out.push(v)
  return out
}

function Frame({ title, subtitle, children }) {
  return (
    <figure className="mchart">
      <figcaption>
        <span className="mchart-title">{title}</span>
        {subtitle && <span className="mchart-sub">{subtitle}</span>}
      </figcaption>
      {children}
    </figure>
  )
}

/** Run progress of every innings by over; the current innings stops at the cursor. */
export function Worm({ innings, ball, teams }) {
  const regular = innings.filter((i) => !i.is_super_over)
  if (!regular.length || !ball) return null
  const W = 560
  const H = 240
  const L = 40
  const B = 26
  const maxOvers = Math.max(...regular.map((i) => i.overs_detail.length), 1)
  const maxRuns = Math.max(...regular.map((i) => i.runs), 10)
  const x = (overs) => L + (overs / maxOvers) * (W - L - 12)
  const y = (r) => H - B - (r / maxRuns) * (H - B - 14)
  const order = regular.map((i) => i.innings_number)
  const curPos = order.indexOf(ball.innings)
  const ballsNow = notationBalls(ball.overs)
  return (
    <Frame title="Run progress" subtitle="cumulative runs by over · dots = wickets">
      <svg viewBox={`0 0 ${W} ${H}`} className="mchart-svg" role="img" aria-label="Run progress of each innings by over">
        {axisTicks(maxRuns).map((v) => (
          <g key={v}>
            <line x1={L} x2={W - 12} y1={y(v)} y2={y(v)} className="mgrid" />
            <text x={L - 6} y={y(v) + 4} className="maxis" textAnchor="end">{v}</text>
          </g>
        ))}
        {axisTicks(maxOvers, 6).map((v) => (
          <text key={v} x={x(v)} y={H - 8} className="maxis" textAnchor="middle">{v}</text>
        ))}
        {regular.map((inn, k) => {
          const pos = order.indexOf(inn.innings_number)
          if (curPos >= 0 && pos > curPos) return null
          const live = inn.innings_number === ball.innings
          const done = live ? inn.overs_detail.filter((o) => o.over * 6 <= ballsNow) : inn.overs_detail
          const pts = [[0, 0], ...done.map((o) => [o.over, o.cumulative_runs])]
          if (live) pts.push([ballsNow / 6, ball.score])
          const fow = inn.fall_of_wickets.filter((f) => !live || notationBalls(f.overs) <= ballsNow)
          return (
            <g key={inn.innings_number}>
              <polyline fill="none" stroke={teamColor(inn.batting_team, teams)} strokeWidth={k > 1 ? 1.75 : 2.5} strokeDasharray={k > 1 ? '5 4' : undefined}
                strokeLinejoin="round" points={pts.map(([o, r]) => `${x(o)},${y(r)}`).join(' ')} />
              {fow.map((f) => (
                <circle key={f.wicket} cx={x(notationBalls(f.overs) / 6)} cy={y(f.runs)} r="3.5" className="mwicket" stroke={teamColor(inn.batting_team, teams)}>
                  <title>{`${f.wicket}-${f.runs} (${f.name}, ${f.overs} ov)`}</title>
                </circle>
              ))}
              {live && <circle cx={x(ballsNow / 6)} cy={y(ball.score)} r="5" fill={teamColor(inn.batting_team, teams)} className="mnow" />}
            </g>
          )
        })}
      </svg>
      <div className="mlegend">
        {regular.map((inn, k) => (
          <span key={inn.innings_number}><i style={{ background: teamColor(inn.batting_team, teams) }} />{inn.batting_team}{regular.length > 2 ? ` (${k < 2 ? '1st' : '2nd'})` : ''}</span>
        ))}
      </div>
    </Frame>
  )
}

/** Runs in each over of the innings at the cursor (completed overs). */
export function Manhattan({ inn, ball }) {
  if (!inn || !ball) return null
  const ballsNow = notationBalls(ball.overs)
  const done = inn.overs_detail.filter((o) => o.over * 6 <= ballsNow)
  const W = 560
  const H = 240
  const L = 32
  const B = 26
  const n = Math.max(inn.overs_detail.length, 1)
  const maxR = Math.max(...inn.overs_detail.map((o) => o.runs), 6)
  const bw = (W - L - 12) / n
  const y = (r) => H - B - (r / maxR) * (H - B - 14)
  const phaseEdges = inn.phases.slice(1).map((p) => p.first_over - 1)
  return (
    <Frame title={`Runs per over · ${inn.batting_team}`} subtitle="red cap = wicket in the over">
      <svg viewBox={`0 0 ${W} ${H}`} className="mchart-svg" role="img" aria-label={`Runs per over, ${inn.batting_team}`}>
        {axisTicks(maxR, 4).map((v) => (
          <g key={v}>
            <line x1={L} x2={W - 12} y1={y(v)} y2={y(v)} className="mgrid" />
            <text x={L - 6} y={y(v) + 4} className="maxis" textAnchor="end">{v}</text>
          </g>
        ))}
        {phaseEdges.map((e) => <line key={e} x1={L + e * bw} x2={L + e * bw} y1="8" y2={H - B} className="mphase" />)}
        {inn.overs_detail.map((o) => {
          const shown = done.includes(o)
          return (
            <g key={o.over} opacity={shown ? 1 : 0.12}>
              <rect x={L + (o.over - 1) * bw + bw * 0.12} y={y(o.runs)} width={bw * 0.76} height={H - B - y(o.runs)} className="mbar">
                <title>{`Over ${o.over}: ${o.runs} runs${o.wickets ? `, ${o.wickets} wkt` : ''} (${o.bowlers.join(', ')})`}</title>
              </rect>
              {o.wickets > 0 && <rect x={L + (o.over - 1) * bw + bw * 0.12} y={y(o.runs) - 4} width={bw * 0.76} height="4" className="mbar-w" />}
            </g>
          )
        })}
        {axisTicks(n, 6).filter((v) => v > 0).map((v) => (
          <text key={v} x={L + (v - 0.5) * bw} y={H - 8} className="maxis" textAnchor="middle">{v}</text>
        ))}
      </svg>
      <div className="mphases">
        {inn.phases.map((p) => (
          <span key={p.key}><b>{p.label}</b> {p.runs}/{p.wickets} · RR {num(p.run_rate)}</span>
        ))}
      </div>
    </Frame>
  )
}

/** The comparables projections of the innings at the cursor, over time. */
export function ProjectionTrack({ projections, ball, inn, timeline }) {
  if (!ball || !inn) return null
  const pts = projections.filter((p) => p.innings === ball.innings && p.i <= ball.i)
  const all = projections.filter((p) => p.innings === ball.innings)
  if (!all.length) return null
  const W = 560
  const H = 240
  const L = 40
  const B = 26
  const kind = all[0].kind
  const overOf = (p) => notationBalls(timeline[p.i].overs) / 6
  const maxO = Math.max(inn.overs_detail.length, 1)
  const x = (o) => L + (o / maxO) * (W - L - 12)
  const isRate = kind !== 'total'
  const hi = isRate ? 1 : Math.max(...all.map((p) => p.total_p90), 10)
  const lo = isRate ? 0 : Math.min(...all.map((p) => p.total_p10))
  const y = (v) => H - B - ((v - lo) / (hi - lo || 1)) * (H - B - 14)
  const band = pts.length
    ? [...pts.map((p) => `${x(overOf(p))},${y(isRate ? p.win_high : p.total_p90)}`),
       ...[...pts].reverse().map((p) => `${x(overOf(p))},${y(isRate ? p.win_low : p.total_p10)}`)].join(' ')
    : ''
  const line = pts.map((p) => `${x(overOf(p))},${y(isRate ? p.win_rate : p.total_p50)}`).join(' ')
  const ticks = isRate ? [0, 0.25, 0.5, 0.75, 1] : axisTicks(hi - lo, 4).map((v) => lo + v)
  return (
    <Frame
      title={isRate ? `Share of comparable ${kind === 'test_fourth' ? '4th innings' : 'chases'} won` : 'Where comparable innings finished'}
      subtitle={isRate ? 'line = share won · band = 95% range' : 'line = middle · band = 8 in 10 comparable innings'}
    >
      <svg viewBox={`0 0 ${W} ${H}`} className="mchart-svg" role="img" aria-label="Comparable-match projections over the innings">
        {ticks.map((v) => (
          <g key={v}>
            <line x1={L} x2={W - 12} y1={y(v)} y2={y(v)} className="mgrid" />
            <text x={L - 6} y={y(v) + 4} className="maxis" textAnchor="end">{isRate ? `${Math.round(v * 100)}%` : Math.round(v)}</text>
          </g>
        ))}
        {axisTicks(maxO, 6).map((v) => <text key={v} x={x(v)} y={H - 8} className="maxis" textAnchor="middle">{v}</text>)}
        {band && <polygon points={band} className="mband" />}
        {line && <polyline points={line} fill="none" className="mproj" />}
        {!isRate && pts.length > 0 && <circle cx={x(notationBalls(ball.overs) / 6)} cy={y(ball.score)} r="4" className="mnow-score" />}
      </svg>
    </Frame>
  )
}
