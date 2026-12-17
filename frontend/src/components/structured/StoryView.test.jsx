import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import StoryView from './StoryView'

vi.mock('../charts/ChartRenderer', () => ({ default: () => null }))

const conclusion = 'SP Narine leads on economy with 7.25, qualified under at least 300 balls bowled.'
const story = {
  conclusion,
  sections: [
    { kind: 'headline', title: 'Verdict', body: conclusion, claim_ids: ['C1'] },
    { kind: 'finding', title: 'Field spread', body: 'The gap from #1 (7.25) to #3 (7.90) is 0.65.', claim_ids: [] },
  ],
  claims: [{ claim_id: 'C1', statement: conclusion, strength: 'strong', evidence_ids: [], counter_evidence_ids: [] }],
  evidence: [],
  methodology: [],
  limitations: [],
}

describe('StoryView', () => {
  it('shows the conclusion once, with its evidence strength and "why" under it', () => {
    render(<StoryView story={story} visualizations={{}} />)
    expect(screen.getAllByText(conclusion)).toHaveLength(1)
    expect(screen.getByRole('button', { name: /Why this conclusion/ })).toBeInTheDocument()
    expect(screen.getByText(/The gap from #1/)).toBeInTheDocument()
  })
})
