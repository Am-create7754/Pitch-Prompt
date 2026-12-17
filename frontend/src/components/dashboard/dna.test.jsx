import { fireEvent, render, screen, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import PlayerDnaView from './PlayerDnaView'
import DnaCompareView from './DnaCompareView'
import StructuredAnswer from '../structured/StructuredAnswer'
import fixtures from './__fixtures__/dna.json'

vi.mock('../../api/client', () => ({ api: { meta: () => Promise.resolve({ season_labels: {}, team_labels: {}, venue_labels: {} }) } }))
// Plotly doesn't run in jsdom; the chart's presence is asserted through the spec instead.
vi.mock('../charts/ChartRenderer', () => ({ default: ({ spec }) => <div data-testid="chart">{spec?.title}</div> }))

// Real /api/players/462411b3/dna and /api/players/ba607b88/dna/compare/740742ef payloads.
const { bumrah, kohli_vs_rohit: kohliVsRohit } = fixtures

describe('PlayerDnaView', () => {
  it("opens on the player's primary role with its traits, dimensions and chart", () => {
    render(<PlayerDnaView report={bumrah.report} visualizations={bumrah.visualizations} />)
    expect(screen.getByRole('tab', { name: 'Bowling DNA' })).toHaveAttribute('aria-selected', 'true')
    const traits = screen.getByRole('region', { name: 'What stands out' })
    expect(traits).toHaveTextContent('Death-over usage')
    expect(screen.getByRole('region', { name: 'Phase profile' })).toHaveTextContent('Death-over economy')
    expect(screen.getAllByRole('meter').length).toBeGreaterThan(5)
    expect(screen.getByTestId('chart')).toHaveTextContent('Bowling DNA — JJ Bumrah')
  })

  it('every similar player comes with its reasons, never a bare score', () => {
    render(<PlayerDnaView report={bumrah.report} visualizations={bumrah.visualizations} />)
    const list = screen.getByRole('region', { name: 'Most similar players' })
    const cards = within(list).getAllByRole('listitem')
    expect(cards).toHaveLength(3)
    const first = cards[0]
    expect(first).toHaveTextContent('SL Malinga')
    expect(first).toHaveTextContent('0.93')
    expect(first).toHaveTextContent('Both sit on the same side')
    expect(first).toHaveTextContent('cosine')
    fireEvent.click(within(first).getByRole('button', { name: 'Why similar?' }))
    expect(first).toHaveTextContent("Why they're similar")
    expect(first).toHaveTextContent('Death-over usage: JJ Bumrah')
  })

  it('shows why a role has no DNA instead of a thin profile', () => {
    render(<PlayerDnaView report={bumrah.report} visualizations={bumrah.visualizations} />)
    fireEvent.click(screen.getByRole('tab', { name: 'Batting DNA' }))
    expect(screen.getByText(/Needs at least 500 balls faced for a DNA profile; has 86/)).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Most similar players' })).toBeNull()
  })

  it('never shows raw field names, ids or long floats', () => {
    const { container } = render(<PlayerDnaView report={bumrah.report} visualizations={bumrah.visualizations} />)
    const text = container.textContent
    expect(text).not.toMatch(/\d\.\d{3,}/)
    expect(text).not.toContain('death_share')
    expect(text).not.toContain('462411b3')
  })

  it('hands the chosen player to onCompare', () => {
    const onCompare = vi.fn()
    render(<PlayerDnaView report={bumrah.report} visualizations={bumrah.visualizations} onCompare={onCompare} />)
    fireEvent.click(screen.getAllByRole('button', { name: 'Compare DNA' })[0])
    expect(onCompare).toHaveBeenCalledWith(expect.objectContaining({ display_name: 'SL Malinga' }), 'bowling')
  })
})

describe('DnaCompareView', () => {
  it('shows both players, the explained similarity and every dimension side by side', () => {
    render(<DnaCompareView comparison={kohliVsRohit.comparison} visualizations={kohliVsRohit.visualizations} />)
    expect(screen.getByRole('article', { name: 'V Kohli' })).toBeInTheDocument()
    expect(screen.getByRole('article', { name: 'RG Sharma' })).toBeInTheDocument()
    const panel = screen.getByRole('region', { name: 'Similarity' })
    expect(panel).toHaveTextContent(kohliVsRohit.comparison.similarity.similarity.toFixed(2))
    expect(panel).toHaveTextContent('Where they differ')
    const rows = within(screen.getByRole('table')).getAllByRole('row')
    expect(rows).toHaveLength(kohliVsRohit.comparison.a.dimensions.length + 1)
    expect(within(screen.getByRole('table')).getByText(/Batting average/)).toBeInTheDocument()
  })
})

describe('StructuredAnswer routes DNA answers', () => {
  const base = { route: 'deterministic', answer: 'JJ Bumrah — Player DNA', warnings: [], metadata: { duration_ms: 12 }, visualizations: bumrah.visualizations }

  it('renders the DNA view and asks the comparison question on "Compare DNA"', () => {
    const onAsk = vi.fn()
    render(<StructuredAnswer response={{ ...base, dna_report: bumrah.report }} onAsk={onAsk} />)
    expect(screen.queryByText('JJ Bumrah — Player DNA')).toBeNull() // plain text replaced by the view
    fireEvent.click(screen.getAllByRole('button', { name: 'Compare DNA' })[0])
    expect(onAsk).toHaveBeenCalledWith('compare JJ Bumrah and SL Malinga bowling dna')
  })

  it('renders a DNA comparison', () => {
    render(<StructuredAnswer response={{ ...base, dna_comparison: kohliVsRohit.comparison, visualizations: kohliVsRohit.visualizations }} />)
    expect(screen.getByRole('region', { name: 'Similarity' })).toBeInTheDocument()
  })
})
