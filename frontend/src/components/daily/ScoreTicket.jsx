import { Link } from 'react-router-dom'
import { FORMAT_LABEL, GENDER_LABEL, formatDate, scoreText, teamCode, teamColor } from './dailyFormat'

/** Run progress of each innings on one scale (score at the end of each over, or every
 * 10 overs in a Test) -- points come straight from the feed. */
export function Sparkline({ innings, teams, height = 46, width = 220, label }) {
  const regular = innings.filter((i) => !i.is_super_over && i.worm?.length)
  if (!regular.length) return null
  const maxLen = Math.max(...regular.map((i) => i.worm.length))
  const maxRuns = Math.max(...regular.map((i) => Math.max(i.runs, ...i.worm)), 1)
  const x = (k) => (maxLen <= 1 ? 0 : (k / (maxLen - 1)) * (width - 4)) + 2
  const y = (r) => height - 3 - (r / maxRuns) * (height - 8)
  return (
    <svg className="wire-spark" viewBox={`0 0 ${width} ${height}`} role="img" aria-label={label || 'Run progress of each innings'}>
      <line x1="0" x2={width} y1={height - 2} y2={height - 2} className="wire-spark-base" />
      {regular.map((inn, idx) => (
        <polyline
          key={idx}
          fill="none"
          stroke={teamColor(inn.team, teams)}
          strokeWidth={idx > 1 ? 1.25 : 2}
          strokeDasharray={idx > 1 ? '3 3' : undefined}
          strokeLinejoin="round"
          points={inn.worm.map((r, k) => `${x(k)},${y(r)}`).join(' ')}
        />
      ))}
    </svg>
  )
}

export function TeamMark({ name, side }) {
  return (
    <span className={`wire-mark wire-mark-${side}`} title={name} aria-hidden="true">
      {teamCode(name)}
    </span>
  )
}

/** One match as a scoreboard ticket: stub (format + date), the teams with their
 * innings, the run-progress sparkline, the result and its tags. */
export default function ScoreTicket({ match, lead = false }) {
  const [a, b] = match.teams
  const byTeam = (t) => match.innings.filter((i) => i.team === t && !i.is_super_over)
  return (
    <Link to={`/daily/${encodeURIComponent(match.match_id)}`} className={`wire-ticket ${lead ? 'wire-ticket-lead' : ''}`}>
      <span className="wire-stub">
        <span className={`wire-format wire-format-${match.format}`}>{FORMAT_LABEL[match.format]}</span>
        <span className="wire-stub-gender">{GENDER_LABEL[match.gender]}</span>
        <span className="wire-stub-date">{formatDate(match.date)}</span>
      </span>
      <span className="wire-ticket-body">
        <span className="wire-event">{match.event_name || 'International'}{match.city ? ` · ${match.city}` : ''}</span>
        {[a, b].map((team, k) => {
          const inns = byTeam(team)
          const won = match.winner === team
          return (
            <span key={team} className={`wire-row ${won ? 'wire-row-won' : ''}`}>
              <TeamMark name={team} side={k === 0 ? 'a' : 'b'} />
              <span className="wire-team">{team}</span>
              <span className="wire-score">
                {inns.length ? inns.map((i) => scoreText(i)).join(' & ') : <span className="wire-dnb">did not bat</span>}
              </span>
              <span className="wire-overs">{inns.length > 0 && match.format !== 'Test' ? `${inns[0].overs} ov` : ''}</span>
            </span>
          )
        })}
        <Sparkline innings={match.innings} teams={match.teams} width={lead ? 520 : 240} height={lead ? 90 : 44} label={`Run progress: ${a} v ${b}`} />
        <span className="wire-result">{match.result}</span>
        {match.tags.length > 0 && (
          <span className="wire-tags">
            {match.tags.map((t) => (
              <span className="wire-tag" key={t}>{t}</span>
            ))}
          </span>
        )}
      </span>
    </Link>
  )
}
