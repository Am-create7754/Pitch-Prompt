import { fireEvent, render, screen, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import StructuredAnswer from './StructuredAnswer'

vi.mock('../../api/client', () => ({ api: { meta: () => Promise.resolve({ season_labels: {}, team_labels: {}, venue_labels: {} }) } }))

const metadata = { route: 'deterministic', iterations: 0, duration_ms: 20, tool_count: 1, ai_enabled: false, ai_used: false }
const empty = { investigation: null, story: null, search: null, simple_result: null, visualizations: {}, warnings: [] }

// Real /api/ask payloads (trimmed) for the understanding layer's three outcomes.
const clarify = {
  ...empty, route: 'clarify', metadata,
  answer: 'Did you mean:\n  1. Batters ranked by runs, highest first — ask: "most runs"',
  interpretation: {
    confidence: 'low', interpreted_as: null, canonical_question: null, assumptions: [], unavailable: [], needed: null,
    options: [
      { question: 'most runs', label: 'Batters ranked by runs, highest first' },
      { question: 'highest batting strike rate', label: 'Batters ranked by batting strike rate, highest first' },
      { question: 'highest batting average', label: 'Batters ranked by batting average, highest first' },
    ],
  },
}

const bumrah = {
  player_id: '462411b3', display_name: 'JJ Bumrah', matches: 158, innings_bowled: 158, overs_display: '594.1', legal_balls: 3565,
  wickets: 187, runs_conceded: 4360, economy: 7.33847424951804, average: 23.31, strike_rate: 19.06, meets_qualification: true,
}
const medium = {
  ...empty, route: 'deterministic', metadata, answer: 'display_name=JJ Bumrah, wickets=187',
  simple_result: { result: bumrah, context: { intent: 'player_stats', stat_type: 'bowling', metric: null, phase: null, season: null } },
  interpretation: {
    confidence: 'medium', interpreted_as: "JJ Bumrah's bowling record", canonical_question: 'JJ Bumrah bowling stats',
    assumptions: ['JJ Bumrah mainly bowls in the IPL data, so this shows the bowling record.'], unavailable: [], needed: null,
    options: [{ question: 'JJ Bumrah batting stats', label: "JJ Bumrah's batting record" }],
  },
}

const unavailable = {
  ...empty, route: 'clarify', metadata, answer: "Bowling style isn't in the dataset, so spin and pace bowlers can't be told apart.",
  interpretation: {
    confidence: 'low', interpreted_as: null, canonical_question: null, assumptions: [], needed: null,
    unavailable: ["Bowling style isn't in the dataset, so spin and pace bowlers can't be told apart."],
    options: [{ question: 'best economy in the powerplay', label: 'Bowlers ranked by economy, lowest first, in the powerplay (overs 1–6)' }],
  },
}

describe('query understanding UI', () => {
  it('LOW: offers the grounded readings and asks the chosen one, never the raw text', () => {
    const onAsk = vi.fn()
    render(<StructuredAnswer response={clarify} onAsk={onAsk} />)
    expect(screen.getByText('needs clarification')).toBeInTheDocument()
    const options = screen.getByRole('list', { name: 'Did you mean' })
    expect(within(options).getAllByRole('button')).toHaveLength(3)
    expect(screen.queryByText(/ask: "most runs"/)).toBeNull() // the plain-text form is replaced
    fireEvent.click(screen.getByRole('button', { name: /highest batting strike rate/ }))
    expect(onAsk).toHaveBeenCalledWith('highest batting strike rate')
  })

  it('MEDIUM: shows the answer, then the reading with Yes / Not quite', () => {
    const onAsk = vi.fn()
    render(<StructuredAnswer response={medium} onAsk={onAsk} />)
    expect(screen.getByRole('heading', { name: 'JJ Bumrah' })).toBeInTheDocument() // the answer itself
    const note = screen.getByRole('region', { name: 'How your question was interpreted' })
    expect(note).toHaveTextContent("I interpreted your question as JJ Bumrah's bowling record")
    expect(note).toHaveTextContent('mainly bowls')

    fireEvent.click(within(note).getByRole('button', { name: 'Not quite' }))
    fireEvent.click(within(note).getByRole('button', { name: /JJ Bumrah's batting record/ }))
    expect(onAsk).toHaveBeenCalledWith('JJ Bumrah batting stats')
  })

  it('MEDIUM: "Yes" confirms without asking anything', () => {
    const onAsk = vi.fn()
    render(<StructuredAnswer response={medium} onAsk={onAsk} />)
    fireEvent.click(screen.getByRole('button', { name: 'Yes' }))
    expect(screen.getByRole('status')).toHaveTextContent("glad that's what you meant")
    expect(onAsk).not.toHaveBeenCalled()
  })

  it('unavailable data is named, and the nearest answerable question offered', () => {
    render(<StructuredAnswer response={unavailable} onAsk={vi.fn()} />)
    expect(screen.getByRole('note')).toHaveTextContent('Not in the data')
    expect(screen.getByRole('note')).toHaveTextContent('Bowling style')
    expect(screen.getByText('The closest questions I can answer')).toBeInTheDocument()
  })

  it('UNCLEAR: says what is needed', () => {
    const unclear = {
      ...empty, route: 'blocked', metadata, answer: "This question isn't one the deterministic engine recognizes.",
      interpretation: { confidence: 'unclear', assumptions: [], unavailable: [], options: [], needed: 'Name a player, a statistic, a phase or a season.' },
    }
    render(<StructuredAnswer response={unclear} onAsk={vi.fn()} />)
    expect(screen.getByText('Not answered')).toBeInTheDocument()
    expect(screen.getByText('Name a player, a statistic, a phase or a season.')).toBeInTheDocument()
  })

  it('HIGH or no interpretation: nothing extra is shown', () => {
    render(<StructuredAnswer response={{ ...medium, interpretation: { ...medium.interpretation, confidence: 'high' } }} />)
    expect(screen.queryByRole('region', { name: 'How your question was interpreted' })).toBeNull()
  })
})
