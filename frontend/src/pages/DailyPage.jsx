import { useMemo, useState } from 'react'
import { api } from '../api/client'
import { ErrorState, LoadingState } from '../components/common/States'
import ScoreTicket from '../components/daily/ScoreTicket'
import { FORMAT_LABEL, formatDate, leadMatch, num } from '../components/daily/dailyFormat'
import { useAsync } from '../utils/useAsync'
import '../components/dashboard/dashboard.css'
import '../components/daily/daily.css'

const FORMATS = [['', 'All formats'], ['Test', 'Tests'], ['ODI', 'ODIs'], ['T20', 'T20Is']]
const GENDERS = [['', 'Men & women'], ['male', 'Men'], ['female', 'Women']]

function when(iso) {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const day = formatDate(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`)
  return `${day}, ${d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`
}

/** When the daily sync last looked at Cricsheet, and whether Cricsheet itself is behind
 * (so a gap after the newest match is never mistaken for missing data). */
export function Freshness({ sync, latest }) {
  if (!sync) return <p className="wire-fresh">Not synced with Cricsheet yet — run the daily sync to add new matches.</p>
  const published = sync.newest_published
  const daysBehind = published ? Math.floor((new Date(sync.last_checked) - new Date(`${published}T23:59:59Z`)) / 86400000) : null
  return (
    <div className={`wire-fresh ${sync.ok ? '' : 'wire-fresh-warn'}`} role="status">
      <span className="wire-fresh-dot" aria-hidden="true" />
      <span>
        {sync.ok ? 'Checked Cricsheet' : 'Last check failed'} <b>{when(sync.last_checked)}</b>
        {published && <> · Cricsheet's newest upload: <b>{formatDate(published)}</b></>}
        {sync.ok && sync.added > 0 && <> · {sync.added} new {sync.added === 1 ? 'match' : 'matches'} added</>}
      </span>
      {sync.ok && published && latest && published <= latest && daysBehind >= 2 && (
        <span className="wire-fresh-note">
          Cricsheet hasn't published any match after {formatDate(published)} yet, so nothing is missing here — new matches appear
          automatically after the daily check once Cricsheet uploads them.
        </span>
      )}
      {!sync.ok && sync.last_success && <span className="wire-fresh-note">Showing data as of the last successful check, {when(sync.last_success)}.</span>}
    </div>
  )
}

/** The Daily Matches section ("The Match Wire"): every international match of the last
 * days, each opening a full ball-by-ball analysis. */
export default function DailyPage() {
  const [fmt, setFmt] = useState('')
  const [gender, setGender] = useState('')
  const [day, setDay] = useState(null)
  const feed = useAsync(
    (signal) => api.dailyFeed({ days: 21, ...(fmt ? { format: fmt } : {}), ...(gender ? { gender } : {}) }, signal),
    [fmt, gender],
  )
  const coverage = useAsync((signal) => api.dailyCoverage(signal), [])
  const days = useMemo(() => feed.data?.days || [], [feed.data])
  const shownDays = day ? days.filter((d) => d.date === day) : days
  const lead = days.length ? leadMatch(days[0].matches) : null

  return (
    <div className="container answer-surface wire">
      <header className="wire-masthead">
        <div className="wire-masthead-copy">
          <span className="wire-section-tag">
            <span className="wire-pulse" aria-hidden="true" /> Daily match analysis
          </span>
          <h1 className="wire-title">The Match <span className="wire-title-hl">Wire</span></h1>
          <p className="wire-definition">
            Every international Test, ODI and T20I, men's and women's, analysed ball by ball once the final ball is bowled:
            the full scorecard, a replay you can scrub through, the batters and bowlers as they arrive, and what earlier
            matches in the same situation went on to do.
          </p>
        </div>
        <dl className="wire-stats">
          <div>
            <dt>Newest match</dt>
            <dd>{feed.data?.latest_date ? formatDate(feed.data.latest_date) : '—'}</dd>
          </div>
          <div>
            <dt>In the last 21 days</dt>
            <dd>{feed.data ? num(feed.data.total_matches) : '—'}</dd>
          </div>
          <div>
            <dt>Internationals on record</dt>
            <dd>{coverage.data ? num(coverage.data.total_matches) : '—'}</dd>
          </div>
        </dl>
      </header>
      <p className="wire-source">
        Source: Cricsheet ball-by-ball data, published after each match ends — this is post-match analysis, not a live feed.
      </p>
      {coverage.data && <Freshness sync={coverage.data.sync} latest={coverage.data.latest_date} />}

      <div className="wire-controls">
        <div className="wire-dial" role="group" aria-label="Format">
          {FORMATS.map(([value, label]) => (
            <button key={label} type="button" className={fmt === value ? 'on' : ''} aria-pressed={fmt === value}
              onClick={() => { setFmt(value); setDay(null) }}>{label}</button>
          ))}
        </div>
        <div className="wire-dial" role="group" aria-label="Gender">
          {GENDERS.map(([value, label]) => (
            <button key={label} type="button" className={gender === value ? 'on' : ''} aria-pressed={gender === value}
              onClick={() => { setGender(value); setDay(null) }}>{label}</button>
          ))}
        </div>
      </div>

      {days.length > 0 && (
        <nav className="wire-rail" aria-label="Match days">
          <button type="button" className={`wire-rail-day ${day === null ? 'on' : ''}`} onClick={() => setDay(null)}>
            <span className="wire-rail-date">All days</span>
            <span className="wire-rail-count">{feed.data.total_matches}</span>
          </button>
          {days.map((d) => (
            <button key={d.date} type="button" className={`wire-rail-day ${day === d.date ? 'on' : ''}`} aria-pressed={day === d.date}
              onClick={() => setDay(day === d.date ? null : d.date)}>
              <span className="wire-rail-date">{formatDate(d.date).replace(/ \d{4}$/, '')}</span>
              <span className="wire-rail-dots" aria-hidden="true">
                {d.matches.slice(0, 8).map((m) => <i key={m.match_id} className={`dot-${m.format}`} />)}
              </span>
              <span className="wire-rail-count">{d.matches.length} {d.matches.length === 1 ? 'match' : 'matches'}</span>
            </button>
          ))}
        </nav>
      )}

      {feed.loading && <LoadingState label="Loading the match wire…" />}
      {feed.error && <ErrorState error={feed.error} onRetry={feed.retry} />}
      {!feed.loading && !feed.error && days.length === 0 && (
        <div className="wire-empty">No {fmt ? FORMAT_LABEL[fmt] : ''} matches in the last 21 match days of the dataset.</div>
      )}

      {lead && !day && (
        <section className="wire-lead" aria-label="Lead story">
          <span className="wire-lead-kicker">Pick of {formatDate(days[0].date)}</span>
          <ScoreTicket match={lead} lead />
        </section>
      )}

      {shownDays.map((d) => (
        <section key={d.date} className="wire-day" aria-label={formatDate(d.date)}>
          <h2 className="wire-day-head">
            <span>{formatDate(d.date)}</span>
            <span className="wire-day-line" aria-hidden="true" />
            <span className="wire-day-count">{d.matches.length} {d.matches.length === 1 ? 'match' : 'matches'}</span>
          </h2>
          <div className="wire-grid">
            {d.matches.map((m) => (
              <ScoreTicket key={m.match_id} match={m} />
            ))}
          </div>
        </section>
      ))}
    </div>
  )
}
