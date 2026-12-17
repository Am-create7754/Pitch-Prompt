import { formatStat } from '../../utils/statFormat'
import { useMetaLabels } from '../../utils/metaLabels'
import { ScopeChips } from './common'
import { EmptyResult, MatchLink, MatchMeta, PlayerLine, StatTile, TeamPill } from './primitives'
import { recordKind } from './recordKind'
import './dashboard.css'

const TITLES = {
  batting_innings: ['batting innings', 'batting innings'],
  bowling_innings: ['bowling spell', 'bowling spells'],
  team_innings: ['team innings', 'team innings'],
  match_aggregate: ['match', 'matches'],
}

function BattingRecord({ row, labels }) {
  return {
    who: <PlayerLine playerId={row.player_id} name={row.display_name} size={36} />,
    teams: (
      <>
        <TeamPill teamId={row.team_id} labels={labels.teams} />
        <span className="vs-text">vs</span>
        <TeamPill teamId={row.opponent_team_id} labels={labels.teams} />
      </>
    ),
    headline: (
      <>
        {formatStat(row.runs, 'runs')}
        {row.is_out === false ? '*' : ''} <small>({formatStat(row.balls_faced, 'balls_faced')})</small>
      </>
    ),
    headlineLabel: row.is_out === false ? 'Runs (balls) · not out' : 'Runs (balls)',
    tiles: [
      ['Strike Rate', formatStat(row.strike_rate, 'strike_rate')],
      ['Fours', formatStat(row.fours, 'fours')],
      ['Sixes', formatStat(row.sixes, 'sixes')],
    ],
  }
}

function BowlingRecord({ row, labels }) {
  return {
    who: <PlayerLine playerId={row.player_id} name={row.display_name} size={36} />,
    teams: (
      <>
        <TeamPill teamId={row.team_id} labels={labels.teams} />
        <span className="vs-text">vs</span>
        <TeamPill teamId={row.opponent_team_id} labels={labels.teams} />
      </>
    ),
    headline: row.figures_display,
    headlineLabel: 'Figures',
    tiles: [
      ['Overs', formatStat(row.overs_display)],
      ['Economy', formatStat(row.economy, 'economy')],
    ],
  }
}

function TeamInningsRecord({ row, labels }) {
  return {
    who: <TeamPill teamId={row.batting_team_id} name={row.batting_team} />,
    teams: (
      <>
        <span className="vs-text">vs</span>
        <TeamPill teamId={row.bowling_team_id} labels={labels.teams} />
      </>
    ),
    headline: `${formatStat(row.runs, 'runs')}/${formatStat(row.wickets, 'wickets')}`,
    headlineLabel: `${formatStat(row.overs_display)} overs · innings ${row.innings_number}`,
    tiles: [],
  }
}

function AggregateRecord({ row }) {
  const [a, b] = row.teams || []
  return {
    who: (
      <span className="record-teams">
        <TeamPill name={a} />
        <span className="vs-text">vs</span>
        <TeamPill name={b} />
      </span>
    ),
    teams: null,
    headline: formatStat(row.total_runs, 'total_runs'),
    headlineLabel: 'Match aggregate',
    tiles: [
      ['1st Innings', formatStat(row.first_innings_runs)],
      ['2nd Innings', formatStat(row.second_innings_runs)],
    ],
  }
}

const RENDERERS = {
  batting_innings: BattingRecord,
  bowling_innings: BowlingRecord,
  team_innings: TeamInningsRecord,
  match_aggregate: AggregateRecord,
}

/** `record_search` -- the matching records in the order the backend returned them,
 * each as a card: who, the headline figure, where/when, and a link to the match. */
export default function RecordListView({ rows, context }) {
  const labels = useMetaLabels()
  if (!rows.length) return <div className="dash"><EmptyResult /></div>
  const kind = recordKind(rows[0])
  const render = RENDERERS[kind]
  const [one, many] = TITLES[kind]
  // A list as long as the engine's row cap may have been cut off -- say so.
  const limit = context?.limit
  const capped = Boolean(limit) && rows.length >= limit

  return (
    <div className="dash record-list-view">
      <div className="leaderboard-head">
        <span className="sorted-by">
          {capped ? (
            <>Showing the first <strong>{formatStat(rows.length)}</strong> {many} — the search returns at most {formatStat(limit)}</>
          ) : (
            <><strong>{formatStat(rows.length)}</strong> {rows.length === 1 ? one : many} found</>
          )}
        </span>
        <ScopeChips context={context} />
      </div>
      <ol className="record-list">
        {rows.map((row, i) => {
          const r = render({ row, labels })
          return (
            <li className="dash-card record-card" key={`${row.match_id}-${row.innings_number ?? ''}-${row.player_id ?? ''}-${i}`}>
              <span className="record-rank">{i + 1}</span>
              <div className="record-main">
                <div className="record-who">{r.who}</div>
                {r.teams && <div className="record-teams">{r.teams}</div>}
                <MatchMeta venueId={row.venue_id} date={row.start_date} season={row.season_raw} venueLabels={labels.venues} seasonLabels={labels.seasons} />
              </div>
              <div className="record-figure">
                <span className="record-headline">{r.headline}</span>
                <span className="record-headline-label">{r.headlineLabel}</span>
              </div>
              {r.tiles.length > 0 && (
                <div className="record-tiles">
                  {r.tiles.map(([label, value]) => (
                    <StatTile key={label} label={label} value={value} />
                  ))}
                </div>
              )}
              <MatchLink matchId={row.match_id} />
            </li>
          )
        })}
      </ol>
    </div>
  )
}
