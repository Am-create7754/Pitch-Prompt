import ComparisonView from '../dashboard/ComparisonView'
import DataView from '../dashboard/DataView'
import LeaderboardView from '../dashboard/LeaderboardView'
import MatchupListView from '../dashboard/MatchupListView'
import MatchupView from '../dashboard/MatchupView'
import PlayerProfileView from '../dashboard/PlayerProfileView'
import RecordListView from '../dashboard/RecordListView'
import { dashboardKind } from './dashboardKind'
import './structured.css'

/** Renders a Phase 5/6 structured result with the view for the intent the backend
 * EXECUTED (`context.intent`) -- never guessed from the rows' shape -- and the generic
 * labelled DataView for anything else. Never invents a field. */
export default function SimpleResultView({ result, visualizations, context, differences, onAsk }) {
  const kind = dashboardKind({ result, context })
  if (!kind) return null
  if (kind === 'comparison') return <ComparisonView rows={result} differences={differences} context={context} visualizations={visualizations} />
  if (kind === 'leaderboard') return <LeaderboardView rows={result} context={context} visualizations={visualizations} />
  if (kind === 'profile') return <PlayerProfileView row={result} context={context} visualizations={visualizations} onAsk={onAsk} />
  if (kind === 'matchup') return <MatchupView row={result} context={context} visualizations={visualizations} />
  if (kind === 'matchup_list') return <MatchupListView rows={result} context={context} />
  if (kind === 'records') return <RecordListView rows={result} context={context} />
  return <DataView result={result} context={context} visualizations={visualizations} />
}
