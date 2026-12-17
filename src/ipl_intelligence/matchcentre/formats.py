"""Format-correct innings phases (docs/ANALYTICS_SPEC.md "Phase 18: format phases").

Overs here are 0-indexed like `over_number`. Limited-overs powerplays use the span the
source actually RECORDS for that innings (Cricsheet `innings.powerplays`, present on
ODIs and T20Is) and fall back to the regulation span only when none is recorded. Tests
have no powerplay; they are split by the age of the ball, because a new ball is
available after 80 overs (the source doesn't record when it was actually taken, so the
label says "due", not "taken")."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PhaseDef:
    key: str
    label: str
    first: int
    """0-indexed first over (inclusive)."""
    last: int | None
    """0-indexed last over (inclusive); None = open-ended."""

    def contains(self, over_number: int) -> bool:
        return over_number >= self.first and (self.last is None or over_number <= self.last)


def _recorded_powerplay_end(powerplays: list[dict] | None) -> int | None:
    """0-indexed last over of the first recorded powerplay ("to": 9.6 -> over 9)."""
    if not powerplays:
        return None
    first = min(powerplays, key=lambda p: float(p.get("from", 0)))
    try:
        return int(float(first["to"]))
    except (KeyError, TypeError, ValueError):
        return None


def phases_for(match_format: str, powerplays: list[dict] | None = None, is_super_over: bool = False) -> list[PhaseDef]:
    if is_super_over:
        return [PhaseDef("super_over", "Super Over", 0, None)]
    if match_format == "Test":
        return [
            PhaseDef("new_ball", "New ball (overs 1-20)", 0, 19),
            PhaseDef("old_ball", "Overs 21-80", 20, 79),
            PhaseDef("second_new_ball", "Overs 81+ (second new ball due)", 80, None),
        ]
    if match_format == "ODI":
        pp_end = _recorded_powerplay_end(powerplays)
        pp_end = 9 if pp_end is None or pp_end >= 39 else pp_end
        return [
            PhaseDef("powerplay", f"Powerplay (overs 1-{pp_end + 1})", 0, pp_end),
            PhaseDef("middle", f"Middle overs ({pp_end + 2}-40)", pp_end + 1, 39),
            PhaseDef("death", "Death overs (41-50)", 40, None),
        ]
    # T20
    pp_end = _recorded_powerplay_end(powerplays)
    pp_end = 5 if pp_end is None or pp_end >= 14 else pp_end
    return [
        PhaseDef("powerplay", f"Powerplay (overs 1-{pp_end + 1})", 0, pp_end),
        PhaseDef("middle", f"Middle overs ({pp_end + 2}-15)", pp_end + 1, 14),
        PhaseDef("death", "Death overs (16-20)", 15, None),
    ]


def phase_key(phases: list[PhaseDef], over_number: int) -> str:
    return next((p.key for p in phases if p.contains(over_number)), phases[-1].key)
