/** Presentation-only formatting for research reports (numbers arrive computed). */

export const VERDICT_LABEL = {
  supported: 'Supported',
  mixed: 'Mixed',
  not_supported: 'Not supported',
  inconclusive: 'Inconclusive',
}

/** Whole numbers exact (with separators), rates to 2 decimals. */
export function fmtNum(v) {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  return Number.isInteger(v) ? v.toLocaleString('en-US') : v.toFixed(2)
}
