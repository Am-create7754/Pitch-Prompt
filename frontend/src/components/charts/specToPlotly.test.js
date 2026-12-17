import { describe, expect, it } from 'vitest'
import { specToPlotly } from './specToPlotly'

describe('specToPlotly', () => {
  it('returns null for an unsupported spec (never fabricates a chart)', () => {
    expect(specToPlotly({ supported: false, unsupported_reason: 'no data' })).toBeNull()
  })

  it('returns null for a missing spec', () => {
    expect(specToPlotly(null)).toBeNull()
  })

  it('maps a line series into a Plotly scatter trace', () => {
    const spec = {
      supported: true, spec_type: 'season_trend', title: 'Runs by Season', x_label: 'Season', y_label: 'Runs',
      series: [{ kind: 'line', name: 'Runs', points: [{ x: '2016', y: 973 }, { x: '2017', y: 300 }] }],
    }
    const result = specToPlotly(spec)
    expect(result.data).toHaveLength(1)
    expect(result.data[0].type).toBe('scatter')
    expect(result.data[0].x).toEqual(['2016', '2017'])
    expect(result.data[0].y).toEqual([973, 300])
  })

  it('preserves the horizontal-bar x/y convention with no swap (regression: Phase 8 x/y swap bug)', () => {
    const spec = {
      supported: true, spec_type: 'leaderboard', title: 'Leaderboard', series: [
        { kind: 'bar', name: 'runs', orientation: 'h', points: [{ x: 9336, y: 'V Kohli' }, { x: 7329, y: 'RG Sharma' }] },
      ],
    }
    const result = specToPlotly(spec)
    expect(result.data[0].orientation).toBe('h')
    expect(result.data[0].x).toEqual([9336, 7329])
    expect(result.data[0].y).toEqual(['V Kohli', 'RG Sharma'])
  })

  it('adds a yaxis2 layout entry only when a series uses axis y2', () => {
    const withY2 = specToPlotly({
      supported: true, title: 't', series: [{ kind: 'bar', name: 'a', axis: 'y2', points: [{ x: 1, y: 2 }] }],
    })
    expect(withY2.layout.yaxis2).toBeDefined()

    const withoutY2 = specToPlotly({ supported: true, title: 't', series: [{ kind: 'bar', name: 'a', points: [{ x: 1, y: 2 }] }] })
    expect(withoutY2.layout.yaxis2).toBeUndefined()
  })

  it('applies category ordering from category_labels', () => {
    const spec = {
      supported: true, title: 't', category_labels: ['powerplay', 'middle', 'death'],
      series: [{ kind: 'bar', name: 'runs', points: [{ x: 'powerplay', y: 10 }] }],
    }
    const result = specToPlotly(spec)
    expect(result.layout.xaxis.categoryarray).toEqual(['powerplay', 'middle', 'death'])
  })

  it('renders a region annotation (collapse highlight) as a shape', () => {
    const spec = {
      supported: true, title: 't', series: [{ kind: 'line', name: 'a', points: [{ x: 1, y: 1 }] }],
      annotations: [{ x: 16, x_end: 19, text: 'Collapse', kind: 'collapse' }],
    }
    const result = specToPlotly(spec)
    expect(result.layout.shapes.some((s) => s.type === 'rect' && s.x0 === 16 && s.x1 === 19)).toBe(true)
  })
})

describe('ranking charts', () => {
  it('puts #1 at the top of a horizontal bar ranking', () => {
    const spec = {
      supported: true, title: 'Leaderboard', x_label: 'Strike rate', y_label: '', category_labels: ['A', 'B', 'C'],
      series: [{ kind: 'bar', name: 'SR', orientation: 'h', points: [{ x: 228.95, y: 'A' }, { x: 192.99, y: 'B' }, { x: 180.1, y: 'C' }] }],
    }
    const { layout } = specToPlotly(spec, { theme: 'dark' })
    expect(layout.yaxis.categoryarray).toEqual(['A', 'B', 'C'])
    expect(layout.yaxis.autorange).toBe('reversed')
    expect(layout.colorway[0]).toBe('#1d9bd1')
  })
})
