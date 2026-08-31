import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { AiNotConfiguredNotice, EmptyState, ErrorState, LoadingState } from './States'

describe('LoadingState', () => {
  it('shows a status role for screen readers', () => {
    render(<LoadingState label="Analyzing…" />)
    expect(screen.getByRole('status')).toHaveTextContent('Analyzing…')
  })
})

describe('EmptyState', () => {
  it('renders an honest empty message, never fabricated content', () => {
    render(<EmptyState label="No player meets the qualification." hint="Try a lower threshold." />)
    expect(screen.getByText('No player meets the qualification.')).toBeInTheDocument()
    expect(screen.getByText('Try a lower threshold.')).toBeInTheDocument()
  })
})

describe('ErrorState', () => {
  it('shows candidates and calls onPickCandidate for an ambiguous entity', () => {
    const onPick = vi.fn()
    render(
      <ErrorState
        error={{ code: 'ambiguous', message: "'Kohli' is ambiguous", candidates: [{ id: 'a', display_name: 'T Kohli' }, { id: 'b', display_name: 'V Kohli' }] }}
        onPickCandidate={onPick}
      />
    )
    expect(screen.getByText(/That reference is ambiguous/)).toBeInTheDocument()
    fireEvent.click(screen.getByText('V Kohli'))
    expect(onPick).toHaveBeenCalledWith({ id: 'b', display_name: 'V Kohli' })
  })

  it('does not show a retry button for an ambiguous error (the user must pick a candidate, not retry)', () => {
    render(<ErrorState error={{ code: 'ambiguous', message: 'x', candidates: [{ id: 'a', display_name: 'A' }] }} onRetry={vi.fn()} />)
    expect(screen.queryByText('Try again')).not.toBeInTheDocument()
  })

  it('shows a retry button for a non-ambiguous error', () => {
    const onRetry = vi.fn()
    render(<ErrorState error={{ code: 'not_found', message: 'no match' }} onRetry={onRetry} />)
    fireEvent.click(screen.getByText('Try again'))
    expect(onRetry).toHaveBeenCalled()
  })

  it('falls back to a generic message for an unknown error code', () => {
    render(<ErrorState error={{ code: 'something_new', message: 'detail' }} />)
    expect(screen.getByText('Something went wrong.')).toBeInTheDocument()
  })
})

describe('AiNotConfiguredNotice', () => {
  it('explains the deterministic fallback rather than crashing', () => {
    render(<AiNotConfiguredNotice />)
    expect(screen.getByText(/deterministic questions still work fully/)).toBeInTheDocument()
  })
})
