import { lazy, Suspense, useState } from 'react'
import { useVenueMedia } from '../../assets/media'
import VenuePhoto from '../media/VenuePhoto'

const VenueMap = lazy(() => import('../media/VenueMap'))
import { PlayerLine } from '../dashboard/primitives'
import { num, pct, scoreText } from './dailyFormat'

function BattingCard({ inn }) {
  return (
    <div className="dd-table-wrap">
      <table className="dd-table">
        <caption className="sr-only">Batting, {inn.batting_team}</caption>
        <thead>
          <tr><th scope="col">Batter</th><th scope="col" className="dd-dis">Dismissal</th><th scope="col">R</th><th scope="col">B</th><th scope="col">4s</th><th scope="col">6s</th><th scope="col">SR</th></tr>
        </thead>
        <tbody>
          {inn.batting.map((b) => (
            <tr key={b.order} className={b.not_out ? 'dd-notout' : ''}>
              <td><PlayerLine playerId={b.player_id} name={b.name} size={26} sub={<span className="dd-dis-inline">{b.dismissal}</span>} /></td>
              <td className="dd-dis">{b.dismissal}</td>
              <td className="dd-strong">{b.runs}{b.not_out && b.dismissal === 'not out' ? '*' : ''}</td>
              <td>{b.balls}</td><td>{b.fours}</td><td>{b.sixes}</td><td>{num(b.strike_rate)}</td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr>
            <td colSpan={2}>
              Extras {inn.extras.total}
              <span className="dd-extras"> (b {inn.extras.byes}, lb {inn.extras.legbyes}, w {inn.extras.wides}, nb {inn.extras.noballs}{inn.extras.penalty ? `, pen ${inn.extras.penalty}` : ''})</span>
            </td>
            <td className="dd-strong" colSpan={5}>{scoreText(inn)} ({inn.overs} ov, RR {num(inn.run_rate)})</td>
          </tr>
        </tfoot>
      </table>
    </div>
  )
}

function BowlingCard({ inn }) {
  return (
    <div className="dd-table-wrap">
      <table className="dd-table">
        <caption className="sr-only">Bowling against {inn.batting_team}</caption>
        <thead>
          <tr><th scope="col">Bowler</th><th scope="col">O</th><th scope="col">M</th><th scope="col">R</th><th scope="col">W</th><th scope="col">Econ</th><th scope="col">Dots</th><th scope="col" className="dd-dis">Wd / Nb</th></tr>
        </thead>
        <tbody>
          {inn.bowling.map((b) => (
            <tr key={b.name}>
              <td><PlayerLine playerId={b.player_id} name={b.name} size={26} /></td>
              <td>{b.overs}</td><td>{b.maidens}</td><td>{b.runs}</td><td className="dd-strong">{b.wickets}</td>
              <td>{num(b.economy)}</td><td>{b.dots}</td><td className="dd-dis">{b.wides} / {b.noballs}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** Each stand as a bar split into the two batters' contributions (extras = the rest). */
function PartnershipLadder({ inn }) {
  const max = Math.max(...inn.partnerships.map((p) => p.runs), 1)
  return (
    <ol className="ladder" aria-label="Partnerships">
      {inn.partnerships.map((p, k) => {
        const extras = p.runs - p.batter1_runs - p.batter2_runs
        return (
          <li key={k}>
            <span className="ladder-wkt">{p.wicket}</span>
            <span className="ladder-bar" style={{ width: `${(p.runs / max) * 100}%` }}>
              <i className="ladder-a" style={{ flexGrow: p.batter1_runs }} title={`${p.batter1.name} ${p.batter1_runs} (${p.batter1_balls})`} />
              <i className="ladder-x" style={{ flexGrow: Math.max(extras, 0) }} title={`extras ${extras}`} />
              <i className="ladder-b" style={{ flexGrow: p.batter2_runs }} title={`${p.batter2.name} ${p.batter2_runs} (${p.batter2_balls})`} />
            </span>
            <span className="ladder-text">
              <b>{p.runs}</b>{p.unbroken ? '*' : ''} ({p.balls}) · {p.batter1.name} {p.batter1_runs}, {p.batter2.name} {p.batter2_runs}
            </span>
          </li>
        )
      })}
    </ol>
  )
}

/** How the runs came: share of balls faced by outcome, from the scoring breakdown. */
function ScoringBar({ inn }) {
  const s = inn.scoring
  const parts = [['dots', 'Dots', s.dots], ['ones', '1s', s.ones], ['twos', '2s', s.twos], ['threes', '3s', s.threes],
    ['fours', '4s', s.fours], ['sixes', '6s', s.sixes]].filter(([, , v]) => v > 0)
  return (
    <div className="scoring">
      <div className="scoring-bar" role="img" aria-label={parts.map(([, l, v]) => `${l} ${v}`).join(', ')}>
        {parts.map(([k, l, v]) => <i key={k} className={`sc-${k}`} style={{ flexGrow: v }} title={`${l}: ${v} balls`} />)}
      </div>
      <div className="scoring-legend">
        {parts.map(([k, l, v]) => <span key={k}><i className={`sc-${k}`} />{l} <b>{v}</b></span>)}
        <span>Boundaries made <b>{pct(s.boundary_share)}</b> of the total</span>
      </div>
    </div>
  )
}

export default function InningsDeepDive({ innings }) {
  const regular = innings.filter((i) => i.legal_balls > 0)
  const [active, setActive] = useState(regular[0]?.innings_number)
  const inn = regular.find((i) => i.innings_number === active) || regular[0]
  if (!inn) return null
  return (
    <section className="deep" aria-label="Scorecards">
      <div className="deep-tabs" role="tablist" aria-label="Innings">
        {regular.map((i) => (
          <button key={i.innings_number} role="tab" type="button" aria-selected={i.innings_number === inn.innings_number}
            className={i.innings_number === inn.innings_number ? 'on' : ''} onClick={() => setActive(i.innings_number)}>
            <span>{i.is_super_over ? 'Super Over' : i.batting_team}</span>
            <b>{scoreText(i)}</b>
            {i.follow_on && <em>following on</em>}
          </button>
        ))}
      </div>
      <div className="deep-grid" role="tabpanel">
        <div className="deep-main">
          <h3 className="deep-h">Batting</h3>
          <BattingCard inn={inn} />
          <h3 className="deep-h">Bowling · {inn.bowling_team}</h3>
          <BowlingCard inn={inn} />
        </div>
        <div className="deep-side">
          <h3 className="deep-h">Partnerships</h3>
          <PartnershipLadder inn={inn} />
          <h3 className="deep-h">Fall of wickets</h3>
          <p className="fow">
            {inn.fall_of_wickets.length
              ? inn.fall_of_wickets.map((f) => <span key={f.wicket}><b>{f.wicket}-{f.runs}</b> {f.name} ({f.overs} ov)</span>)
              : 'No wickets fell.'}
          </p>
          <h3 className="deep-h">How the runs came</h3>
          <ScoringBar inn={inn} />
        </div>
      </div>
    </section>
  )
}

export function VenueCard({ venue }) {
  const media = useVenueMedia(venue?.venue_id)
  if (!venue) return null
  const test = venue.format === 'Test'
  return (
    <section className="venue" aria-label="Venue">
      {media?.photo && <VenuePhoto photo={media.photo} alt={venue.name} className="venue-card-photo" />}
      <span className="venue-kicker">The ground</span>
      <h3>{venue.name}{venue.city ? <small> · {venue.city}</small> : null}</h3>
      {venue.matches_before === 0 ? (
        <p>First {venue.format === 'T20' ? 'T20I' : venue.format} here in Cricsheet's records.</p>
      ) : (
        <dl className="venue-stats">
          <div><dt>Earlier matches</dt><dd>{venue.matches_before}</dd></div>
          <div><dt>Avg 1st-innings score</dt><dd>{num(venue.first_innings_average, 1)}</dd></div>
          <div><dt>Highest total</dt><dd>{venue.highest_total ?? '—'}<small>{venue.highest_total_team ? ` ${venue.highest_total_team}` : ''}</small></dd></div>
          {test ? (
            <div><dt>Draws</dt><dd>{venue.draws} of {venue.matches_before}</dd></div>
          ) : (
            <div><dt>Won chasing</dt><dd>{venue.chasing_wins} of {venue.decided_matches}</dd></div>
          )}
        </dl>
      )}
      {media && (
        <Suspense fallback={<div className="venue-map skeleton" style={{ height: 200 }} />}>
          <VenueMap lat={media.lat} lon={media.lon} label={venue.name} height={200} />
        </Suspense>
      )}
      {media?.wikidata && (
        <a className="venue-wikidata" href={`https://www.wikidata.org/wiki/${media.wikidata}`} target="_blank" rel="noreferrer">Ground data: Wikidata</a>
      )}
    </section>
  )
}
