import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import StructuredAnswer from './StructuredAnswer'

const baseMetadata = { route: 'deterministic', iterations: 0, duration_ms: 12, tool_count: 1, ai_enabled: false, ai_used: false }

describe('StructuredAnswer — branches on the contract the backend actually returned', () => {
  it('renders InvestigationView when investigation is present (never a generic text bubble)', () => {
    const response = {
      route: 'deterministic', answer: 'ignored', metadata: baseMetadata, warnings: [],
      investigation: {
        investigation_type: 'loss_analysis', match_id: '1082591', team_focus: 'RCB', conclusion: 'RCB lost by 23 runs.',
        findings: [], evidence: [], limitations: [], visualization_recommendations: [],
      },
      story: null, simple_result: null, visualizations: {},
    }
    render(<StructuredAnswer response={response} />)
    expect(screen.getByText('RCB lost by 23 runs.')).toBeInTheDocument()
    expect(screen.getByText(/loss analysis/)).toBeInTheDocument()
  })

  it('renders StoryView when story is present', () => {
    const response = {
      route: 'deterministic', answer: 'ignored', metadata: baseMetadata, warnings: [],
      investigation: null, simple_result: null, visualizations: {},
      story: {
        story_type: 'player_comparison', depth: 'analysis', conclusion: 'V Kohli leads in runs.',
        sections: [], claims: [], evidence: [], dimension_results: [], weighted_score: null, methodology: [], limitations: [],
      },
    }
    render(<StructuredAnswer response={response} />)
    expect(screen.getByText('V Kohli leads in runs.')).toBeInTheDocument()
  })

  it('renders a deterministic result as labelled data, never the raw key=value text', () => {
    const response = {
      route: 'deterministic', answer: 'runs=9336, balls_faced=6926', metadata: baseMetadata, warnings: [],
      investigation: null, story: null, simple_result: { result: { runs: 9336, balls_faced: 6926 } }, visualizations: {},
    }
    render(<StructuredAnswer response={response} />)
    expect(screen.queryByText(/runs=9336/)).toBeNull()
    expect(screen.getByText('9,336')).toBeInTheDocument()
    expect(screen.getByText('Balls Faced')).toBeInTheDocument()
  })

  it('keeps AI prose as an explanation card next to the data', () => {
    const response = {
      route: 'ai', answer: 'Kohli has been the more prolific scorer.', metadata: { ...baseMetadata, route: 'ai', ai_used: true }, warnings: [],
      investigation: null, story: null, simple_result: { result: { runs: 9336 } }, visualizations: {},
    }
    render(<StructuredAnswer response={response} />)
    expect(screen.getByText('Explanation')).toBeInTheDocument()
    expect(screen.getByText(/more prolific scorer/)).toBeInTheDocument()
    expect(screen.getByText('9,336')).toBeInTheDocument()
  })

  it('shows an unanswered question as a notice card', () => {
    const response = {
      route: 'blocked', answer: "This question isn't one the deterministic engine recognizes.", metadata: baseMetadata, warnings: [],
      investigation: null, story: null, simple_result: null, visualizations: {},
    }
    render(<StructuredAnswer response={response} />)
    expect(screen.getByRole('status')).toHaveTextContent('Not answered')
    expect(screen.getByRole('status')).toHaveTextContent(/deterministic engine recognizes/)
  })

  it('surfaces backend warnings (e.g. an ungrounded AI claim) rather than hiding them', () => {
    const response = {
      route: 'ai', answer: 'text', metadata: { ...baseMetadata, route: 'ai', ai_used: true },
      warnings: ["answer mentions number(s) ['99999'] not found in any tool result"],
      investigation: null, story: null, simple_result: null, visualizations: {},
    }
    render(<StructuredAnswer response={response} />)
    expect(screen.getByText(/99999/)).toBeInTheDocument()
  })

  it('shows deterministic follow-up suggestions for a player comparison, clickable', () => {
    const response = {
      route: 'deterministic', answer: 'ignored', metadata: baseMetadata, warnings: [],
      investigation: null, simple_result: null, visualizations: {},
      story: {
        story_type: 'player_comparison', depth: 'analysis', conclusion: 'x', sections: [], claims: [], evidence: [],
        dimension_results: [{ dimension: 'runs', definition: 'runs', leader: 'V Kohli', metric_values: { 'V Kohli': 9336, 'RG Sharma': 7329 } }],
        weighted_score: null, methodology: [], limitations: [],
      },
    }
    render(<StructuredAnswer response={response} onAsk={() => {}} />)
    expect(screen.getByText('Compare V Kohli and RG Sharma deeply')).toBeInTheDocument()
  })
})
