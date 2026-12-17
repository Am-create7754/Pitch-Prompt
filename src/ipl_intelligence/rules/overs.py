"""Legal-ball <-> cricket over-notation conversion utilities.

Cricket overs are NOT decimal fractions: "650.5" means 650 completed (legal-ball)
overs plus 5 balls into the next over, not 650 + 5/10 of an over. CLAUDE.md: over
notation must never be calculated by dividing balls and printing decimal overs.

There are two distinct, deliberately separate outputs:

- `legal_balls_to_cricket_notation` — the display string ("650.5"), for anything a
  human reads.
- `legal_balls_to_numeric_overs` — a true decimal (650 + 5/6 = 650.8333...), for rate
  arithmetic only (e.g. economy = runs_conceded / numeric_overs). Never used for
  display; a caller reaching for this to print something is almost certainly a bug.
"""

from __future__ import annotations

BALLS_PER_LEGAL_OVER = 6


def legal_balls_to_over_ball(legal_balls: int) -> tuple[int, int]:
    """(completed overs, balls into the current over) from a legal-ball count."""
    if legal_balls < 0:
        raise ValueError(f"legal_balls must be >= 0, got {legal_balls}")
    return divmod(legal_balls, BALLS_PER_LEGAL_OVER)


def legal_balls_to_cricket_notation(legal_balls: int) -> str:
    """"650.5" for 3905 legal balls (650 completed overs + 5 balls). The digit after
    the decimal point is a ball count (0-5), never a decimal fraction."""
    overs, balls = legal_balls_to_over_ball(legal_balls)
    return f"{overs}.{balls}"


def legal_balls_to_numeric_overs(legal_balls: int) -> float:
    """True decimal overs (overs + balls/6) for rate math ONLY -- e.g.
    `economy = runs_conceded / legal_balls_to_numeric_overs(legal_balls)`, which is
    equivalent to and preferred over the `runs_conceded * 6 / legal_balls` form when a
    numeric-overs value is already in hand. Do not use this for display."""
    overs, balls = legal_balls_to_over_ball(legal_balls)
    return overs + balls / BALLS_PER_LEGAL_OVER


def cricket_notation_value_to_legal_balls(value: float) -> int:
    """Inverse of `legal_balls_to_cricket_notation`, for a value ALREADY STORED in
    cricket over-notation as a float rather than as legal balls -- confirmed the case
    for `Innings.target_overs`/`innings_state.target_overs` (Cricsheet's own D/L-aware
    revised target, docs/DATA_MODEL.md: "9.2" means 9 completed overs + 2 balls, not
    9.2 decimal overs). Added in Phase 8 for chase-pressure reconstruction
    (`match_intelligence`), which needs "legal balls remaining in the revised chase" --
    see docs/DECISIONS.md "Phase 8: cricket-notation-to-legal-balls conversion."
    Rounds the fractional digit to the nearest tenth first to absorb ordinary float
    storage imprecision (e.g. 9.2 arriving as 9.199999999999999)."""
    if value < 0:
        raise ValueError(f"value must be >= 0, got {value}")
    overs = int(value)
    balls = round((value - overs) * 10)
    if balls > 5:
        raise ValueError(f"Invalid cricket over-notation value {value!r}: ball digit {balls} > 5")
    return overs * BALLS_PER_LEGAL_OVER + balls


def is_maiden_over(legal_balls: int, bowler_runs: int, balls_per_over: int = 6, single_bowler: bool = True) -> bool:
    """Phase 18: a maiden = a complete over (all `balls_per_over` legal balls) bowled by
    one bowler who conceded no runs charged to him. Byes and leg-byes don't spoil a
    maiden (they aren't bowler runs -- `bowler_runs_conceded`); wides and no-balls do
    (their penalty is charged to the bowler). An over shared between two bowlers (an
    injury mid-over) is a maiden for neither."""
    return single_bowler and legal_balls >= balls_per_over and bowler_runs == 0
