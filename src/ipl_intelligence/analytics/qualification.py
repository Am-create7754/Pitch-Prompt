"""Qualification thresholds for rate-based leaderboards (batting/bowling average,
strike rate, economy) -- centralized so magic numbers aren't scattered through
analytics code, per docs/ANALYTICS_SPEC.md "Minimum sample size policy".

Pure count-based leaderboards (most runs, most wickets) do NOT get a default
threshold here -- they're inherently self-selecting for high-volume players and a
minimum would just be an arbitrary cutoff on an already-ordered list. Only leaderboard
kinds where a small sample can produce a misleadingly extreme *rate* get a default.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Qualification:
    min_innings: int | None = None
    min_balls_faced: int | None = None
    min_legal_balls_bowled: int | None = None
    min_wickets: int | None = None

    def describe_words(self) -> str:
        """The same thresholds as a reader-facing phrase ("at least 200 balls faced")
        -- for sentences a user sees (CLAUDE.md rule 20); `describe()` stays the
        compact form used in evidence and methodology."""
        parts = []
        if self.min_innings:
            parts.append(f"{self.min_innings} innings")
        if self.min_balls_faced:
            parts.append(f"{self.min_balls_faced} balls faced")
        if self.min_legal_balls_bowled:
            parts.append(f"{self.min_legal_balls_bowled} balls bowled")
        if self.min_wickets:
            parts.append(f"{self.min_wickets} wickets")
        return "at least " + " and ".join(parts) if parts else "no minimum sample"

    def describe(self) -> str:
        parts = []
        if self.min_innings:
            parts.append(f"innings >= {self.min_innings}")
        if self.min_balls_faced:
            parts.append(f"balls_faced >= {self.min_balls_faced}")
        if self.min_legal_balls_bowled:
            parts.append(f"legal_balls_bowled >= {self.min_legal_balls_bowled}")
        if self.min_wickets:
            parts.append(f"wickets >= {self.min_wickets}")
        return ", ".join(parts) if parts else "none"


NO_QUALIFICATION = Qualification()

DEFAULT_QUALIFICATIONS: dict[str, Qualification] = {
    "batting_average": Qualification(min_innings=10),
    "strike_rate": Qualification(min_balls_faced=200),
    "bowling_average": Qualification(min_wickets=10),
    "bowling_strike_rate": Qualification(min_wickets=10),
    "economy": Qualification(min_legal_balls_bowled=300),
}
"""Suggested defaults, matching docs/ANALYTICS_SPEC.md's existing "economy leaderboard
-> 300 legal balls" figure and extending it to the other rate stats Phase 3
introduces. Every leaderboard function accepts an explicit `qualification` override --
these are starting points, not hardcoded limits."""
