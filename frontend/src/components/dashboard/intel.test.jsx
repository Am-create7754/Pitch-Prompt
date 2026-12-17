import { fireEvent, render, screen, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import WeaknessView from './WeaknessView'
import StrongerSearchView from './StrongerSearchView'
import ArchetypeCatalogView from './ArchetypeCatalogView'
import PlayerDnaView from './PlayerDnaView'
import StructuredAnswer from '../structured/StructuredAnswer'
import intel from './__fixtures__/intel.json'
import dnaFixtures from './__fixtures__/dna.json'

vi.mock('../../api/client', () => ({ api: { meta: () => Promise.resolve({ season_labels: {}, team_labels: {}, venue_labels: {} }) } }))
vi.mock('../charts/ChartRenderer', () => ({ default: ({ spec }) => <div data-testid="chart">{spec?.title}</div> }))

// Real /api/players/{id}/weaknesses, /similar-stronger and /api/archetypes payloads.
const dhoni = intel.dhoni_weaknesses
const catalogs = intel.archetypes.map((a) => a.catalog)
const catalogCharts = Object.assign({}, ...intel.archetypes.map((a) => a.visualizations))

describe('WeaknessView', () => {
  it('shows the archetype, each weakness with its numbers and evidence strength, and the phase chart', () => {
    render(<WeaknessView report={dhoni.report} visualizations={dhoni.visualizations} />)
    expect(screen.getByRole('region', { name: /^Archetype: .*finisher/i })).toBeInTheDocument()
    const weak = screen.getByRole('region', { name: 'Weaknesses' })
    const first = within(weak).getAllByRole('listitem')[0]
    expect(first).toHaveTextContent('Middle-overs strike rate')
    expect(first).toHaveTextContent('100.47')
    expect(first).toHaveTextContent('Strong evidence')
    expect(first).toHaveTextContent(/Based on 1,903 balls faced/)
    expect(screen.getByTestId('chart')).toHaveTextContent('MS Dhoni by phase')
  })

  it('shows tested findings with their adjusted p-value', () => {
    render(<WeaknessView report={dhoni.report} visualizations={{}} />)
    expect(screen.getByText(/adjusted p 0\.0\d\d/)).toBeInTheDocument()
  })

  it('says "checked, none found" instead of an empty list', () => {
    render(<WeaknessView report={intel.kohli_weaknesses.report} visualizations={{}} />)
    expect(screen.getByText(/No area passed the evidence thresholds for a weakness/)).toBeInTheDocument()
    expect(screen.getByText(/Checked matchups against/)).toBeInTheDocument()
  })

  it('refuses to hunt weaknesses in a small sample', () => {
    render(<WeaknessView report={intel.bumrah_batting.report} visualizations={{}} />)
    expect(screen.getByText(/has 86/)).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Weaknesses' })).toBeNull()
  })

  it('offers a stronger-players search for a dimension weakness only', () => {
    const onFind = vi.fn()
    render(<WeaknessView report={dhoni.report} visualizations={{}} onFindStronger={onFind} />)
    const buttons = screen.getAllByRole('button', { name: 'Similar players stronger here' })
    expect(buttons).toHaveLength(dhoni.report.weaknesses.filter((w) => w.dimension_key).length)
    fireEvent.click(buttons[0])
    expect(onFind).toHaveBeenCalledWith(expect.objectContaining({ dimension_key: 'middle_strike_rate' }))
  })
})

describe('StrongerSearchView', () => {
  it('lists similar players stronger on the target, each with both numbers', () => {
    render(<StrongerSearchView search={intel.dhoni_stronger.search} />)
    const list = screen.getByRole('list', { name: 'Stronger similar players' })
    const first = within(list).getAllByRole('listitem')[0]
    expect(first).toHaveTextContent('DA Miller')
    expect(first).toHaveTextContent("vs MS Dhoni's 100.47")
  })

  it('says when it falls back to the lowest-ranked area', () => {
    render(<StrongerSearchView search={intel.kohli_stronger.search} />)
    expect(screen.getByText(/No area passes the weakness thresholds for V Kohli/)).toBeInTheDocument()
  })
})

describe('ArchetypeCatalogView', () => {
  it('shows every archetype with generated names, factor meters and exemplars, per role', () => {
    render(<ArchetypeCatalogView catalogs={catalogs} visualizations={catalogCharts} />)
    const batting = catalogs[0]
    for (const a of batting.archetypes) expect(screen.getByRole('region', { name: a.name })).toBeInTheDocument()
    expect(screen.getAllByRole('meter').length).toBe(batting.archetypes.length * batting.archetypes[0].factors.length)
    expect(screen.getByText(/not assigned by hand/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('tab', { name: 'Bowling archetypes' }))
    expect(screen.getByRole('region', { name: catalogs[1].archetypes[0].name })).toBeInTheDocument()
    expect(screen.getByTestId('chart')).toHaveTextContent('Bowling archetypes')
  })

  it('never shows raw keys or long floats', () => {
    const { container } = render(<ArchetypeCatalogView catalogs={catalogs} visualizations={catalogCharts} />)
    expect(container.textContent).not.toMatch(/\d\.\d{3,}/)
    expect(container.textContent).not.toContain('top_order')
  })
})

describe('integration', () => {
  it('the DNA view carries the player’s archetype card', () => {
    render(<PlayerDnaView report={dnaFixtures.bumrah.report} visualizations={dnaFixtures.bumrah.visualizations} />)
    expect(screen.getByRole('region', { name: /^Archetype: .*death/i })).toBeInTheDocument()
  })

  it('Ask renders a weakness answer and asks the cross-feature question in words', () => {
    const onAsk = vi.fn()
    const response = { route: 'deterministic', answer: 'plain text', warnings: [], metadata: { duration_ms: 20 }, visualizations: dhoni.visualizations, weakness_report: dhoni.report }
    render(<StructuredAnswer response={response} onAsk={onAsk} />)
    expect(screen.queryByText('plain text')).toBeNull()
    fireEvent.click(screen.getAllByRole('button', { name: 'Similar players stronger here' })[0])
    expect(onAsk).toHaveBeenCalledWith('players similar to MS Dhoni but stronger in the middle overs')
  })

  it('Ask renders the archetype catalog and a stronger-players answer', () => {
    const base = { route: 'deterministic', answer: 'x', warnings: [], metadata: { duration_ms: 20 } }
    const { unmount } = render(<StructuredAnswer response={{ ...base, archetype_catalogs: catalogs, visualizations: catalogCharts }} />)
    expect(screen.getByRole('tab', { name: 'Batting archetypes' })).toBeInTheDocument()
    unmount()
    render(<StructuredAnswer response={{ ...base, stronger_search: intel.dhoni_stronger.search, visualizations: {} }} />)
    expect(screen.getByRole('list', { name: 'Stronger similar players' })).toBeInTheDocument()
  })
})
