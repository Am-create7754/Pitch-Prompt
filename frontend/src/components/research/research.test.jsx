import { fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import ResearchReportView from './ResearchReportView'
import { fmtNum } from './researchFormat'
import StructuredAnswer from '../structured/StructuredAnswer'
import fx from './__fixtures__/research.json'

vi.mock('../../api/client', () => ({ api: { meta: () => Promise.resolve({ season_labels: {}, team_labels: {}, venue_labels: {} }) } }))
vi.mock('../charts/ChartRenderer', () => ({ default: ({ spec }) => <div data-testid="chart">{spec?.title}</div> }))

// Real /api/ask and /api/research payloads (captured from the running API).
const csk = fx.csk_chases
const kohli = fx.kohli_death

const renderIn = (ui) => render(<MemoryRouter>{ui}</MemoryRouter>)

describe('ResearchReportView', () => {
  it('lays the report out in the fixed order', () => {
    renderIn(<ResearchReportView report={csk.research} visualizations={csk.visualizations} />)
    const order = ['Research question', 'Plan', 'Findings', 'Supporting metrics', 'Counter-evidence', 'Charts', 'Examples', 'Limitations', 'Synthesis']
    const regions = order.map((name) => screen.getByRole('region', { name }))
    for (let i = 1; i < regions.length; i++) {
      expect(regions[i - 1].compareDocumentPosition(regions[i]) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    }
  })

  it('shows the question, executive finding and run badges', () => {
    renderIn(<ResearchReportView report={csk.research} visualizations={csk.visualizations} />)
    const hero = screen.getByRole('region', { name: 'Research question' })
    expect(hero).toHaveTextContent(csk.research.question)
    expect(hero).toHaveTextContent(csk.research.executive_finding)
    expect(hero).toHaveTextContent('Complete')
    expect(hero).toHaveTextContent(`${csk.research.metrics.tool_calls} tool calls`)
    expect(hero).toHaveTextContent('No AI used')
  })

  it('shows the plan: scope, hypotheses and every step with its tool and status', () => {
    renderIn(<ResearchReportView report={csk.research} visualizations={{}} />)
    const plan = screen.getByRole('region', { name: 'Plan' })
    expect(within(plan).getByLabelText('Scope')).toHaveTextContent('Chennai Super Kings')
    expect(within(plan).getByLabelText('Scope')).toHaveTextContent('After 2020')
    expect(plan).toHaveTextContent(/home grounds aren't recorded/)
    const steps = within(within(plan).getByLabelText('Steps')).getAllByRole('listitem')
    expect(steps).toHaveLength(csk.research.plan.steps.length)
    expect(steps[0]).toHaveTextContent('Innings scan (Universal Search)')
    expect(steps[0]).toHaveTextContent('Done')
    expect(plan).not.toHaveTextContent('innings_scan')
  })

  it('shows one card per hypothesis with its verdict and evidence references', () => {
    renderIn(<ResearchReportView report={csk.research} visualizations={{}} />)
    const cards = within(screen.getByRole('region', { name: 'Findings' })).getAllByRole('listitem')
    expect(cards).toHaveLength(csk.research.findings.length)
    const h0 = csk.research.findings[0]
    expect(cards[0]).toHaveTextContent(h0.statement)
    expect(cards[0]).toHaveTextContent('Not supported')
    expect(cards[0]).toHaveTextContent(`Counter: ${h0.counter.join(', ')}`)
    expect(screen.getAllByText('Mixed').length).toBeGreaterThan(0) // mixed results are shown as mixed
  })

  it('splits evidence into supporting metrics and counter-evidence, with provenance and formatted numbers', () => {
    renderIn(<ResearchReportView report={csk.research} visualizations={{}} />)
    const counter = screen.getByRole('region', { name: 'Counter-evidence' })
    const e2 = csk.research.evidence.find((e) => e.id === 'E2')
    const item = within(counter).getByText(e2.statement).closest('li')
    expect(item).toHaveTextContent(fmtNum(e2.value))
    expect(item).toHaveTextContent(/Source: Phase profiles \(Match Intelligence\), steps S2, S3/)
    expect(item).toHaveTextContent(/adjusted/)
    expect(item).not.toHaveTextContent(String(e2.test.p_value)) // never an unrounded float
    const nContra = csk.research.evidence.filter((e) => e.direction === 'contradicts').length
    expect(within(counter).getAllByRole('listitem')).toHaveLength(nContra)
  })

  it('renders the referenced charts, and examples with match links and player lines', () => {
    renderIn(<ResearchReportView report={csk.research} visualizations={csk.visualizations} />)
    expect(within(screen.getByRole('region', { name: 'Charts' })).getAllByTestId('chart')).toHaveLength(csk.research.chart_refs.length)
    const examples = screen.getByRole('region', { name: 'Examples' })
    expect(within(examples).getAllByRole('link', { name: /Match/ }).length).toBeGreaterThan(0)
    expect(examples).toHaveTextContent('RD Gaikwad')
    expect(examples).not.toHaveTextContent(/match \d{6,}/)
  })

  it('tags synthesis statements as observed / interpretation / limitation', () => {
    renderIn(<ResearchReportView report={kohli.report} visualizations={kohli.visualizations} />)
    const syn = screen.getByRole('region', { name: 'Synthesis' })
    expect(within(syn).getAllByText('Observed').length).toBeGreaterThan(0)
    expect(within(syn).getAllByText('Limitation').length).toBeGreaterThan(0)
  })

  it('shows skipped steps and a partial status honestly', () => {
    renderIn(<ResearchReportView report={fx.partial.report} visualizations={fx.partial.visualizations} />)
    expect(screen.getByRole('region', { name: 'Research question' })).toHaveTextContent('Partial')
    expect(screen.getByText('Budget reached')).toBeInTheDocument()
    expect(screen.getAllByText('Skipped (budget)').length).toBe(3)
    expect(screen.getAllByText('Inconclusive').length).toBeGreaterThan(0)
  })

  it('offers suggestions when the question is not a research question', () => {
    const onAsk = vi.fn()
    renderIn(<ResearchReportView report={fx.unsupported.report} visualizations={{}} onAsk={onAsk} />)
    expect(screen.queryByRole('region', { name: 'Plan' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: fx.unsupported.report.suggestions[0] }))
    expect(onAsk).toHaveBeenCalledWith(fx.unsupported.report.suggestions[0])
  })
})

describe('StructuredAnswer with a research report', () => {
  it('routes /api/ask research answers to the report instead of the plain-text answer', () => {
    renderIn(<StructuredAnswer response={csk} />)
    expect(screen.getByRole('region', { name: 'Plan' })).toBeInTheDocument()
    expect(screen.queryByText('Explanation')).toBeNull()
  })

  it('shows the weakness-candidates report with players from outside the squad', () => {
    renderIn(<StructuredAnswer response={fx.mi_weakness} />)
    const examples = screen.getByRole('region', { name: 'Examples' })
    expect(examples).toHaveTextContent('DA Warner')
    expect(screen.getByRole('region', { name: 'Findings' })).toHaveTextContent(/can't be established/)
  })
})

describe('fmtNum', () => {
  it('keeps whole numbers exact and rounds rates to 2 decimals', () => {
    expect(fmtNum(1234)).toBe('1,234')
    expect(fmtNum(8.857)).toBe('8.86')
    expect(fmtNum(null)).toBe('—')
  })
})
