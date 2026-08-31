import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import ClaimCard from './ClaimCard'

const evidenceById = {
  E1: { evidence_id: 'E1', evidence_type: 'DIMENSION', significance: 'V Kohli leads runs', sample_size: 9336, qualification_met: true },
  E2: { evidence_id: 'E2', evidence_type: 'DIMENSION', significance: 'RG Sharma leads boundary %', sample_size: 500, qualification_met: true },
}

describe('ClaimCard — the "Why this conclusion?" signature feature', () => {
  it('starts collapsed and reveals evidence only after the toggle is clicked', () => {
    const claim = { claim_id: 'C1', statement: 'V Kohli leads in runs.', strength: 'strong', evidence_ids: ['E1'] }
    render(<ClaimCard claim={claim} evidenceById={evidenceById} />)

    expect(screen.queryByText('Supporting evidence')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Why this conclusion/ }))
    expect(screen.getByText('Supporting evidence')).toBeInTheDocument()
    expect(screen.getByText(/V Kohli leads runs/)).toBeInTheDocument()
  })

  it('renders counter-evidence separately from supporting evidence', () => {
    const claim = {
      claim_id: 'C1', statement: 'V Kohli leads overall.', strength: 'moderate',
      evidence_ids: ['E1'], counter_evidence_ids: ['E2'],
    }
    render(<ClaimCard claim={claim} evidenceById={evidenceById} defaultOpen />)
    expect(screen.getByText('Counter-evidence')).toBeInTheDocument()
    expect(screen.getByText(/RG Sharma leads boundary/)).toBeInTheDocument()
  })

  it('renders limitations when present', () => {
    const claim = { claim_id: 'C1', statement: 'x', strength: 'limited', evidence_ids: ['E1'], limitations: ['Small sample size.'] }
    render(<ClaimCard claim={claim} evidenceById={evidenceById} defaultOpen />)
    expect(screen.getByText('Small sample size.')).toBeInTheDocument()
  })

  it('never renders an evidence id that is not in evidenceById (no fabricated evidence)', () => {
    const claim = { claim_id: 'C1', statement: 'x', strength: 'limited', evidence_ids: ['E1', 'E999'] }
    render(<ClaimCard claim={claim} evidenceById={evidenceById} defaultOpen />)
    // Only E1's significance text should appear -- E999 has no entry and is silently skipped.
    expect(screen.getAllByText(/leads/).length).toBe(1)
  })

  it('shows the strength label in text, never color alone (accessibility)', () => {
    const claim = { claim_id: 'C1', statement: 'x', strength: 'strong', evidence_ids: ['E1'] }
    render(<ClaimCard claim={claim} evidenceById={evidenceById} />)
    expect(screen.getByText('Strong evidence')).toBeInTheDocument()
  })
})
