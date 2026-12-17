import { render, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import CareerStoryView from './CareerStoryView'
import { chronologicalSeasons, formatSeason, formatSeasonList, formatSeasonSpan, relabelSeasonAxis } from '../../utils/seasons'

// /api/meta season_labels exactly as the backend derives them from match dates.
const SEASON_LABELS = {
  '2007/08': '2008', 2009: '2009', '2009/10': '2010', 2011: '2011', 2012: '2012', 2013: '2013', 2014: '2014', 2015: '2015',
  2016: '2016', 2017: '2017', 2018: '2018', 2019: '2019', '2020/21': '2020', 2021: '2021', 2022: '2022', 2023: '2023',
  2024: '2024', 2025: '2025', 2026: '2026',
}
vi.mock('../../api/client', () => ({ api: { meta: () => Promise.resolve({ season_labels: SEASON_LABELS }) } }))

// Real /api/ask story payload for "Tell me V Kohli's IPL career story" (trimmed to the fields used).
const kohliStory = {
  story_type: 'player_career', headline: 'V Kohli — batting career story', subject_player_ids: ['ba607b88'],
  conclusion: "V Kohli's best season by runs was 2016 (973), while the best qualified strike_rate season was 2026 (165.84766584766584) ...",
  claims: [
    { claim_id: 'C1', evidence_ids: ['E2', 'E3'], strength: 'moderate' },
    { claim_id: 'C2', evidence_ids: ['E4'], strength: 'limited' },
  ],
  evidence: [
    { evidence_id: 'E1', evidence_type: 'SEASON_PROGRESSION', entities: ['V Kohli'], sample_size: 19, values: { metric: 'runs', by_season: {
      '2007/08': 165, 2009: 246, '2009/10': 307, 2011: 557, 2012: 364, 2013: 634, 2014: 359, 2015: 505, 2016: 973, 2017: 308, 2018: 530,
      2019: 464, '2020/21': 466, 2021: 405, 2022: 341, 2023: 639, 2024: 741, 2025: 657, 2026: 675 } } },
    { evidence_id: 'E2', evidence_type: 'PEAK_SEASON', entities: ['V Kohli'], values: { definition: 'best season by runs', season: '2016', value: 973, rate_qualification_threshold: 'balls_faced >= 60' } },
    { evidence_id: 'E3', evidence_type: 'PEAK_SEASON', entities: ['V Kohli'], values: { definition: 'best qualified season by strike_rate', season: '2026', value: 165.84766584766584, qualification: 'balls_faced >= 60' } },
    { evidence_id: 'E4', evidence_type: 'CAREER_TREND', entities: ['V Kohli'], sample_size: 19, values: {
      metric: 'strike_rate', early_seasons: ['2007/08', '2009', '2009/10', '2011', '2012', '2013'], late_seasons: ['2021', '2022', '2023', '2024', '2025', '2026'],
      early_mean: 122.28, late_mean: 140.09, delta: 17.8, n_seasons: 19 } },
  ],
  methodology: ['Season-by-season figures from analytics.comparisons.batting_by_season -- no career-level recomputation.'],
  limitations: [],
}

// Real bowling shape (build_career_story(..., 'bowling')) -- and its single-peak cousin.
const bumrahBowling = {
  story_type: 'player_career', headline: 'JJ Bumrah — bowling career story', subject_player_ids: ['462411b3'], claims: [], methodology: [], limitations: [],
  evidence: [
    { evidence_id: 'E1', evidence_type: 'SEASON_PROGRESSION', entities: ['JJ Bumrah'], sample_size: 13, values: { metric: 'wickets', by_season: { 2013: 3, '2020/21': 27, 2024: 20 } } },
    { evidence_id: 'E2', evidence_type: 'PEAK_SEASON', entities: ['JJ Bumrah'], values: { definition: 'best season by wickets', season: '2020/21', value: 27 } },
    { evidence_id: 'E3', evidence_type: 'PEAK_SEASON', entities: ['JJ Bumrah'], values: { definition: 'best qualified season by economy', season: '2024', value: 6.482315112540193, qualification: 'legal_balls_bowled >= 60' } },
    { evidence_id: 'E4', evidence_type: 'CAREER_TREND', entities: ['JJ Bumrah'], values: { metric: 'economy', early_seasons: ['2013', '2014'], late_seasons: ['2025', '2026'], early_mean: 9.42, late_mean: 7.18, delta: -2.24, n_seasons: 13 } },
  ],
}

describe('season labels', () => {
  it('uses the backend mapping and never guesses', () => {
    expect(formatSeasonList(['2007/08', '2009', '2009/10'], SEASON_LABELS)).toBe('2008, 2009, 2010')
    expect(formatSeason('2020/21', SEASON_LABELS)).toBe('2020') // NOT 2021 -- the naive rule is wrong here
    expect(formatSeason('1999/00', SEASON_LABELS)).toBe('1999/00') // unmapped: raw text, not a guess
    expect(formatSeasonSpan(['2007/08', '2016', '2026'], SEASON_LABELS)).toBe('2008 – 2026')
    expect(formatSeasonList([], SEASON_LABELS)).toBe('—')
  })

  it('restores chronological order that JS object key ordering breaks', () => {
    const parsed = JSON.parse('{"2007/08": 1, "2009": 2, "2009/10": 3, "2020/21": 4, "2021": 5}')
    expect(Object.keys(parsed)).toEqual(['2009', '2021', '2007/08', '2009/10', '2020/21']) // the trap
    expect(chronologicalSeasons(parsed, SEASON_LABELS)).toEqual(['2007/08', '2009', '2009/10', '2020/21', '2021'])
  })

  it('relabels only the axis, never the values', () => {
    const spec = { series: [{ points: [{ x: '2007/08', y: 165 }, { x: '2020/21', y: 466 }] }] }
    const out = relabelSeasonAxis(spec, SEASON_LABELS)
    expect(out.series[0].points).toEqual([{ x: '2008', y: 165 }, { x: '2020', y: 466 }])
    expect(spec.series[0].points[0].x).toBe('2007/08') // input untouched
  })
})

describe('CareerStoryView', () => {
  it('shows peaks and eras from structured evidence, with clean numbers and seasons', async () => {
    const { container } = render(<CareerStoryView story={kohliStory} visualizations={{}} />)
    await waitFor(() => expect(screen.getByText('2008 – 2026')).toBeInTheDocument())

    const runsPeak = screen.getByRole('article', { name: 'Best season by runs' })
    expect(runsPeak).toHaveTextContent('2016')
    expect(runsPeak).toHaveTextContent('973')
    const srPeak = screen.getByRole('article', { name: 'Best qualified season by strike rate' })
    expect(srPeak).toHaveTextContent('165.85')
    expect(srPeak).toHaveTextContent('Min. 60 balls faced in that season')

    const early = screen.getByRole('article', { name: 'Early career' })
    expect(early).toHaveTextContent('122.28')
    expect(early).toHaveTextContent('2008, 2009, 2010, 2011, 2012, 2013')
    expect(screen.getByRole('article', { name: 'Recent seasons' })).toHaveTextContent('140.09')
    expect(screen.getByLabelText('Change')).toHaveTextContent('+17.80')

    const timeline = screen.getByRole('region', { name: 'Season progression' })
    const years = within(timeline).getAllByRole('listitem').map((li) => li.querySelector('.season-year').textContent)
    expect(years).toHaveLength(19)
    expect(years[0]).toBe('2008')
    expect(years).toEqual([...years].sort()) // chronological
    expect(within(timeline).getAllByRole('listitem')[0]).toHaveTextContent('165')

    const text = container.textContent
    expect(text).not.toMatch(/\d\.\d{3,}/) // no raw long floats anywhere
    expect(text).not.toContain('2007/08') // no raw season keys
    expect(text).not.toContain("['") // no raw Python lists
    expect(text).not.toContain('strike_rate') // no raw field names
  })

  it('handles a bowling career, including economy and wickets labels', async () => {
    render(<CareerStoryView story={bumrahBowling} visualizations={{}} />)
    await waitFor(() => expect(screen.getByRole('article', { name: 'Best season by wickets' })).toHaveTextContent('2020'))
    expect(screen.getByText(/Bowling career story/)).toBeInTheDocument()
    expect(screen.getByRole('article', { name: 'Best qualified season by economy' })).toHaveTextContent('6.48')
    expect(screen.getByRole('article', { name: 'Best qualified season by economy' })).toHaveTextContent('Min. 60 balls bowled in that season')
    expect(screen.getByLabelText('Change')).toHaveTextContent('−2.24')
  })

  it('works with a single peak and no qualified rate season', async () => {
    const onePeak = { ...bumrahBowling, evidence: bumrahBowling.evidence.filter((e) => e.evidence_id !== 'E3') }
    render(<CareerStoryView story={onePeak} visualizations={{}} />)
    await waitFor(() => expect(screen.getAllByRole('article')).toHaveLength(3)) // 1 peak + 2 eras
    expect(screen.queryByText(/depends on which definition/)).toBeNull()
  })

  it('shows the photo mapped to the subject player id', () => {
    render(<CareerStoryView story={kohliStory} visualizations={{}} />)
    expect(screen.getByRole('img', { name: 'V Kohli' })).toHaveAttribute('src', '/players/ba607b88.jpg')
  })

  it('falls back to an initials avatar when no image is mapped', () => {
    render(<CareerStoryView story={{ ...kohliStory, subject_player_ids: ['00000000'] }} visualizations={{}} />)
    expect(screen.getByRole('img', { name: 'V Kohli (no photo)' })).toHaveTextContent('VK')
  })
})
