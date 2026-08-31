"""Per-delivery cricket-correctness rules: legal delivery, batter ball faced, and
bowler runs conceded.

These are the ONLY place these three rules are implemented (CLAUDE.md: analytics code
must never reimplement legal-ball logic). Every function here is written to work
identically on a plain Python scalar (for unit tests and single-delivery use) and on a
pandas Series (for vectorized, full-dataset enrichment in `rules.pipeline`) — there is
one definition of each rule, not a scalar version and a separately-maintained
vectorized version.

Exact real-data provenance for these formulas (docs/ANALYTICS_SPEC.md "Phase 2" section
has the full contract; summarized here):

- Confirmed by inspecting the real processed dataset: `wides` and `noballs` are each
  the FULL extra-run value attributable to that illegal delivery (e.g. a "5 wides"
  event has `wides = 5`, not `wides = 1` plus 4 runs elsewhere) — never assume the
  no-ball/wide penalty is always exactly 1.
- Confirmed `batter_runs` is always 0 on a wide (0/9876 counterexamples) — a batter
  cannot be credited with runs off a delivery that was never fairly bowled to them.
- Confirmed compound extras occur (noball+bye, noball+legbye, penalty+wide) — these
  functions correctly exclude byes/legbyes/penalty from the bowler's figures
  regardless of what else co-occurs on the same delivery.
"""

from __future__ import annotations

import math

import pandas as pd


def _is_missing_or_zero(value):
    """True where `value` is null/NaN/None or exactly 0. Works on a scalar or a
    pandas Series so callers get one rule implementation for both shapes."""
    if isinstance(value, pd.Series):
        return value.isna() | (value == 0)
    return value is None or (isinstance(value, float) and math.isnan(value)) or value == 0


def _zero_if_missing(value):
    """0 in place of null/NaN/None; the value itself otherwise. Works on a scalar or
    a pandas Series."""
    if isinstance(value, pd.Series):
        return value.fillna(0)
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return 0
    return value


def is_legal_delivery(wides, noballs):
    """A delivery is legal unless it was called a wide or a no-ball. Byes, leg-byes,
    and penalty runs occur on an otherwise-legal delivery and never affect legality —
    see docs/ANALYTICS_SPEC.md "Phase 2: legal delivery"."""
    return _is_missing_or_zero(wides) & _is_missing_or_zero(noballs)


def counts_as_batter_ball(wides):
    """A delivery counts toward the batter's balls faced unless it was a wide. A
    no-ball DOES count as a ball faced (the batter can play and score off it, even
    though it isn't a legal delivery for the bowler's over) — this asymmetry with
    `is_legal_delivery` is intentional; see docs/ANALYTICS_SPEC.md."""
    return _is_missing_or_zero(wides)


def bowler_runs_conceded(batter_runs, wides, noballs):
    """Runs charged to the bowler: runs off the bat, plus the full wide value, plus
    the full no-ball value (whatever that delivery's `wides`/`noballs` field actually
    records — see this module's docstring on why that's not always a flat +1).
    Byes, leg-byes, and penalty runs are never charged to the bowler, regardless of
    whether they occurred on an otherwise-legal ball or alongside a no-ball —
    see docs/ANALYTICS_SPEC.md "Phase 2: bowler runs conceded"."""
    return batter_runs + _zero_if_missing(wides) + _zero_if_missing(noballs)
