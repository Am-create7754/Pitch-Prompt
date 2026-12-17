"""Centralized metric-direction metadata (this phase's requirement 12) -- the ONE
place that knows whether a higher or lower value is better for a given metric, so a
comparison/weighting computation never accidentally rewards the wrong direction.

Direction is role-dependent for `dot_ball_percentage`: a batter wants to minimize it
(more scoring), a bowler wants to maximize it (more pressure) -- kept as two separate
dicts rather than one shared metric-name table for exactly this reason.
"""

from __future__ import annotations

HIGHER_BETTER = "higher_better"
LOWER_BETTER = "lower_better"

BATTING_METRIC_DIRECTIONS: dict[str, str] = {
    "runs": HIGHER_BETTER,
    "matches": HIGHER_BETTER,
    "innings": HIGHER_BETTER,
    "average": HIGHER_BETTER,
    "strike_rate": HIGHER_BETTER,
    "highest_score": HIGHER_BETTER,
    "fours": HIGHER_BETTER,
    "sixes": HIGHER_BETTER,
    "boundary_percentage": HIGHER_BETTER,
    "thirties_plus": HIGHER_BETTER,
    "fifties": HIGHER_BETTER,
    "hundreds": HIGHER_BETTER,
    "dot_ball_percentage": LOWER_BETTER,
    "not_outs": HIGHER_BETTER,
}

BOWLING_METRIC_DIRECTIONS: dict[str, str] = {
    "wickets": HIGHER_BETTER,
    "economy": LOWER_BETTER,
    "average": LOWER_BETTER,
    "strike_rate": LOWER_BETTER,
    "dot_ball_percentage": HIGHER_BETTER,
    "matches": HIGHER_BETTER,
    "innings_bowled": HIGHER_BETTER,
    "fours_conceded": LOWER_BETTER,
    "sixes_conceded": LOWER_BETTER,
}

MATCHUP_METRIC_DIRECTIONS: dict[str, str] = {
    "runs": HIGHER_BETTER,
    "strike_rate": HIGHER_BETTER,
    "dismissals": HIGHER_BETTER,
    "dot_ball_percentage": HIGHER_BETTER,
    "fours": HIGHER_BETTER,
    "sixes": HIGHER_BETTER,
}
"""Direction FOR THE BOWLER's benefit (dismissals/dot% up is good for the bowler,
runs/SR up is good for the batter) -- matchup stories must state whose perspective a
given direction favors rather than applying one universal direction; see
`story.matchup_story`."""


def batting_direction(metric: str) -> str:
    if metric not in BATTING_METRIC_DIRECTIONS:
        raise ValueError(f"No known direction for batting metric {metric!r}")
    return BATTING_METRIC_DIRECTIONS[metric]


def bowling_direction(metric: str) -> str:
    if metric not in BOWLING_METRIC_DIRECTIONS:
        raise ValueError(f"No known direction for bowling metric {metric!r}")
    return BOWLING_METRIC_DIRECTIONS[metric]


def better(direction: str, a: float, b: float) -> int:
    """Returns -1 if `a` is better than `b`, 1 if `b` is better, 0 if equal, under
    `direction`."""
    if a == b:
        return 0
    if direction == HIGHER_BETTER:
        return -1 if a > b else 1
    if direction == LOWER_BETTER:
        return -1 if a < b else 1
    raise ValueError(f"Unknown direction {direction!r}")
