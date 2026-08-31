# Product Specification

## What this is

IPL Intelligence Engine is a historical analytics platform over ball-by-ball IPL data
(Cricsheet). It answers cricket questions with numbers computed from the actual dataset,
then uses AI only to phrase, compare, and narrate those numbers — never to invent them.

## Who it's for

Cricket fans, analysts, and content creators who want IPL insight deeper than a
scorecard — matchup history, situational performance, match stories — without needing to
write SQL themselves.

## Example questions the system must eventually answer

These are the target user-facing capabilities. They are illustrative of scope, not a
Phase 0 implementation list — see `ROADMAP.md` for when each becomes real.

**Matchups**
- Virat Kohli vs Kagiso Rabada
- Which bowler has dismissed Rohit Sharma most often?

**Situational / phase analysis**
- How does Dhoni perform in death overs?
- Who is the best death-over hitter with minimum 200 balls?
- Who performs best in difficult IPL chases?

**Records / search**
- Show Kohli's best IPL innings.
- Find matches where a player scored 100+.
- Which team is best at defending 180+?

**Match intelligence & storytelling**
- Tell me the story of a particular IPL match.
- What was the turning point?
- Replay a historical IPL match with commentary.

**Comparison**
- Compare Kohli and Rohit.

## Non-goals (for now)

- Live/in-progress match data — this is a historical analytics platform.
- Betting odds, fantasy scoring, or prediction of future matches.
- Any statistic sourced from outside the ball-by-ball dataset without being explicitly
  modeled and validated (e.g. no scraping player bios into the stats pipeline).
- Multi-format cricket (Tests, ODIs, other T20 leagues) — IPL only, unless a future
  decision explicitly extends scope (would be recorded in `DECISIONS.md`).

## Product-level correctness bar

- Every stat surfaced to a user must be traceable to a deterministic computation over
  the canonical dataset (see `ARCHITECTURE.md`, `ANALYTICS_SPEC.md`).
- Every "best"/"most"/leaderboard-style claim must show its sample size and respect a
  minimum-sample threshold (see `ANALYTICS_SPEC.md`, `QUERY_ENGINE_SPEC.md`).
- When the dataset cannot answer a question (ambiguous player name, no matching data,
  below-threshold sample), the system says so rather than approximating an answer.

## User-facing surfaces (planned, not yet built)

1. CLI — earliest interface for developing and validating analytics (Phase 3+).
2. API (FastAPI) — Phase 9.
3. Web frontend (React + Vite) — Phase 9.
4. Natural-language query interface — Phase 6 (structured intent) + Phase 7 (AI
   integration) on top of the same analytics functions used by the CLI/API.
