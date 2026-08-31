import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import DimensionLeadershipTable from './DimensionLeadershipTable'

describe('DimensionLeadershipTable — "where A leads / where B leads"', () => {
  it('highlights the deterministic leader per dimension', () => {
    const dimensions = [
      { dimension: 'runs', definition: 'runs', leader: 'V Kohli', metric_values: { 'V Kohli': 9336, 'RG Sharma': 7329 } },
      { dimension: 'boundary_percentage', definition: 'boundary %', leader: 'RG Sharma', metric_values: { 'V Kohli': 16.75, 'RG Sharma': 17.85 } },
    ]
    render(<DimensionLeadershipTable dimensions={dimensions} />)
    const leaderChips = screen.getAllByText(/V Kohli|RG Sharma/, { selector: '.leader-chip' })
    expect(leaderChips.map((c) => c.textContent)).toEqual(['V Kohli', 'RG Sharma'])
  })

  it('shows "no clear leader" rather than guessing when leader is null', () => {
    const dimensions = [{ dimension: 'average', definition: 'average', leader: null, metric_values: { A: 40, B: null } }]
    render(<DimensionLeadershipTable dimensions={dimensions} />)
    expect(screen.getByText('no clear leader')).toBeInTheDocument()
  })

  it('shows an em dash for an undefined metric value, never a fabricated number', () => {
    const dimensions = [{ dimension: 'average', definition: 'average', leader: null, metric_values: { A: 40, B: null } }]
    render(<DimensionLeadershipTable dimensions={dimensions} />)
    expect(screen.getByText('—')).toBeInTheDocument()
  })
})
