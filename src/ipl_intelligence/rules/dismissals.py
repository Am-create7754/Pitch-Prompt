"""Centralized dismissal-kind classification: bowler credit vs. team wicket.

This is the ONLY place that decides whether a dismissal kind counts toward a bowler's
wicket tally or toward the team's fall-of-wickets count (CLAUDE.md: bowler wickets must
come from centralized dismissal classification, never from a naive
`player_out is not None` check).

Classification below matches the ten dismissal kinds confirmed present in the real
Cricsheet IPL dataset (docs/DATA_MODEL.md), each backed by standard cricket scoring
convention (as used by official scorers / ESPNcricinfo-style scorecards):

- **Bowler-credited** (counts toward the bowler's wicket tally): bowled, caught,
  caught and bowled, lbw, stumped, hit wicket. All six require a delivery the bowler
  is directly responsible for dismissing the batter with (with or without fielding
  help), per Laws of Cricket.
- **Team wicket, not bowler-credited**: run out, obstructing the field, retired out.
  The innings loses a wicket (the fall-of-wickets count increments), but the bowler
  gets no credit — these are fielding/batter-conduct dismissals, not a delivery the
  bowler "got the batter out" with.
- **Neither team wicket nor bowler-credited**: retired hurt. A batter who retires
  hurt/ill is, by the Laws of Cricket, "retired — not out": the team does not lose a
  wicket for scorecard purposes (they may resume batting), and naturally no bowler is
  credited. This is the one dismissal-shaped event in the dataset that is NOT a wicket
  at all in the statistical sense — see docs/ANALYTICS_SPEC.md "Phase 2: team wicket".

Two further kinds are part of Cricsheet's documented format spec but were NOT observed
in this project's real IPL pull (docs/DATA_MODEL.md): "timed out" and "handled the
ball" (retired from the Laws of Cricket in 2017, folded into obstructing the field).
They are included here with their standard classification so a future data refresh
that introduces them doesn't hit the "unrecognized kind" path unnecessarily, but
because they're unobserved in this project's own data, any code path with real
significance should not rely on them until they're actually seen (`is_observed` below
records exactly that distinction).
"""

from __future__ import annotations

from typing import NamedTuple

BOWLER_CREDITED_KINDS: frozenset[str] = frozenset(
    {"bowled", "caught", "caught and bowled", "lbw", "stumped", "hit wicket"}
)

NON_TEAM_WICKET_KINDS: frozenset[str] = frozenset({"retired hurt", "retired not out"})
"""Dismissal-shaped events that do NOT reduce the team's wickets-in-hand count."""

TEAM_WICKET_NOT_BOWLER_CREDITED_KINDS: frozenset[str] = frozenset(
    {"run out", "obstructing the field", "retired out", "timed out", "handled the ball", "hit the ball twice"}
)

OBSERVED_DISMISSAL_KINDS: frozenset[str] = frozenset(
    {
        "bowled",
        "caught",
        "caught and bowled",
        "lbw",
        "run out",
        "stumped",
        "hit wicket",
        "retired hurt",
        "retired out",
        "obstructing the field",
    }
)
"""The exact ten kinds confirmed present in the real Cricsheet IPL dataset (Phase 1
inspection, docs/DATA_MODEL.md). 14,705/14,705 real dismissals fall in this set."""

RECOGNIZED_DISMISSAL_KINDS: frozenset[str] = (
    BOWLER_CREDITED_KINDS | NON_TEAM_WICKET_KINDS | TEAM_WICKET_NOT_BOWLER_CREDITED_KINDS
)
"""Every kind this project knows how to classify, including two (`timed out`,
`handled the ball` folded into `obstructing the field` per current Laws) that are part
of Cricsheet's format spec but not yet observed in this project's real data."""


class DismissalClassification(NamedTuple):
    kind: str
    is_bowler_wicket: bool
    is_team_wicket: bool
    is_recognized: bool
    is_observed_in_dataset: bool


def classify_dismissal(kind: str) -> DismissalClassification:
    """Classify a single dismissal kind string.

    An unrecognized kind is NOT an error: it returns a conservative classification
    (`is_recognized=False`, `is_bowler_wicket=False`, `is_team_wicket=True`) rather
    than crashing or silently guessing bowler credit. `is_team_wicket` defaults True
    for unrecognized kinds because the source unambiguously recorded a dismissal-shaped
    event (a `wickets[]` entry exists) — treating it as "not a wicket at all" would be
    the more misleading silent failure of the two; under-crediting a bowler is the
    safer default than over-crediting one. Callers (see `rules.pipeline`) must surface
    `is_recognized=False` rows as an audit warning, never drop them silently.
    """
    if kind not in RECOGNIZED_DISMISSAL_KINDS:
        return DismissalClassification(
            kind=kind,
            is_bowler_wicket=False,
            is_team_wicket=True,
            is_recognized=False,
            is_observed_in_dataset=False,
        )
    return DismissalClassification(
        kind=kind,
        is_bowler_wicket=kind in BOWLER_CREDITED_KINDS,
        is_team_wicket=kind not in NON_TEAM_WICKET_KINDS,
        is_recognized=True,
        is_observed_in_dataset=kind in OBSERVED_DISMISSAL_KINDS,
    )
