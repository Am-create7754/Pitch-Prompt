import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import SearchResultsView from './SearchResultsView'
import { queryChips } from './queryChips'

const query = {
  target: 'match', innings: 2, team: 'rcb', date_from: '2021-01-01', pattern: null,
  conditions: [
    { field: 'chase_successful', op: '=', value: true, checkpoint: null },
    { field: 'target_runs', op: '>=', value: 180, checkpoint: null },
    { field: 'wickets', op: '>=', value: 3, checkpoint: { before_score: 50 } },
  ],
}

const detectiveResponse = {
  query: { target: 'match', pattern: 'collapse', conditions: [] },
  interpretation: { target: 'match', conditions_described: ['pattern: Collapse — >= 4 wickets for <= 25 runs'], source: 'deterministic', sort_described: 'pattern strength, highest first' },
  result_count: 2,
  total_count: 7,
  items: [
    {
      entity_id: 'm1:1', display_label: 'CSK vs MI — 2023', match_id: 'm1', innings_number: 1, metrics: [], evidence_ids: ['P1'],
      navigation_target: '/matches/m1', pattern_strength: 0.571, summary: 'CSK: 42/0 → 48/4 (4 wickets for 6 runs, overs 5-6).',
      why_matched: ['4 wickets fell for 6 runs between overs 5 and 6 (rule: >= 4 wickets for <= 25 runs).'],
      timeline: [{ label: 'Collapse began', over: 5, score: '42/0' }, { label: 'Collapse ended', over: 6, score: '48/4' }],
      result: 'won',
    },
    {
      entity_id: 'm2:2', display_label: 'KKR vs RR — 2024', match_id: 'm2', innings_number: 2, metrics: [], evidence_ids: ['P2'],
      navigation_target: '/matches/m2', pattern_strength: 0.3, summary: 'RR: 10/1 → 30/5', why_matched: ['second reason'], timeline: [], result: 'lost',
    },
  ],
  evidence: { P1: { evidence_id: 'P1', over_range: [5, 6], highlight_range: [30, 42], visualization_ref: 'P1:score_progression' }, P2: { evidence_id: 'P2' } },
  visualizations: {},
  warnings: [{ code: 'truncated', message: 'Showing 2 of 7' }],
  errors: [],
}

function renderView(props) {
  return render(<MemoryRouter><SearchResultsView {...props} /></MemoryRouter>)
}

describe('queryChips', () => {
  it('describes each condition and filter and removes exactly one', () => {
    const chips = queryChips(query)
    expect(chips.map((c) => c.label)).toEqual([
      'successful chase', 'target runs ≥ 180', 'wickets before 50 ≥ 3', 'team: rcb', 'from: 2021-01-01', 'chasing',
    ])
    const withoutTeam = chips.find((c) => c.key === 'team').remove(query)
    expect(withoutTeam.team).toBeNull()
    expect(withoutTeam.conditions).toHaveLength(3)
    const withoutTarget = chips.find((c) => c.label === 'target runs ≥ 180').remove(query)
    expect(withoutTarget.conditions.map((c) => c.field)).toEqual(['chase_successful', 'wickets'])
  })
})

describe('SearchResultsView', () => {
  it('shows interpretation, honest counts, why-matched and the timeline for the selected result', () => {
    renderView({ response: detectiveResponse })
    expect(screen.getByText(/pattern: Collapse/)).toBeInTheDocument()
    expect(screen.getByText('Showing 2 of 7 results', { exact: false })).toBeInTheDocument()
    expect(screen.getByText(/4 wickets fell for 6 runs/)).toBeInTheDocument()
    expect(screen.getByText('42/0')).toBeInTheDocument()
    expect(screen.getByText('48/4')).toBeInTheDocument()
    fireEvent.click(screen.getByText('KKR vs RR — 2024', { selector: '.result-label' }))
    expect(screen.getByText('second reason')).toBeInTheDocument()
  })

  it('removing a chip resubmits the structured query without it', () => {
    const onRunQuery = vi.fn()
    renderView({ response: { ...detectiveResponse, query }, onRunQuery })
    fireEvent.click(screen.getByRole('button', { name: /team: rcb/ }))
    const sent = onRunQuery.mock.calls[0][0]
    expect(sent.team).toBeNull()
    expect(sent.conditions).toEqual(query.conditions)
  })

  it('sends a refinement', () => {
    const onRefine = vi.fn()
    renderView({ response: detectiveResponse, onRefine })
    fireEvent.change(screen.getByLabelText('Refine'), { target: { value: 'Only after 2020' } })
    fireEvent.click(screen.getByText('Apply'))
    expect(onRefine).toHaveBeenCalledWith('Only after 2020')
  })

  it('shows a structured error and no fabricated results', () => {
    renderView({
      response: {
        ...detectiveResponse, items: [], result_count: 0, total_count: 0,
        errors: [{ code: 'unsupported_condition', message: 'Not searchable: no bowling-style data.' }],
      },
    })
    expect(screen.getByRole('alert')).toHaveTextContent('no bowling-style data')
    expect(screen.queryByText(/results?$/)).toBeNull()
  })

  it('treats zero results as a real, verified empty answer', () => {
    renderView({ response: { ...detectiveResponse, items: [], result_count: 0, total_count: 0, warnings: [] } })
    expect(screen.getByText('No results matched this search in the dataset.')).toBeInTheDocument()
  })
})
