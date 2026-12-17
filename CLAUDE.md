# CLAUDE.md — Permanent Development Rules for IPL Intelligence Engine

This file is read by every future Claude Code session working in this repository. These
rules are not suggestions — they encode decisions already made about correctness, scope,
and architecture. If a request conflicts with a rule below, flag the conflict to the user
instead of silently choosing one side.

## 1. Deterministic statistics only

Every cricket statistic shown to a user must be computed by Python/SQL (DuckDB) against
the canonical dataset — never by an LLM. If you are ever tempted to have an AI "calculate"
or "estimate" a number (a strike rate, an average, a count of dismissals, a match score),
stop: that number must come from an analytics function in `src/ipl_intelligence/analytics/`
that returns a structured, testable result.

## 2. AI cannot invent cricket facts

The AI/narrative layer (`src/ipl_intelligence/ai/`) may explain, summarize, and add
color to results that were already computed deterministically. It may never assert a
fact — a score, a date, a dismissal type, a player name, a match outcome — that isn't
present in the structured data handed to it. See `docs/AI_BOUNDARIES.md` for the full
allow/forbid list. When implementing any AI-facing prompt or tool, re-read that document
first.

## 3. Inspect schemas, never assume them

Do not guess Cricsheet (or any dataset) field names, types, or encodings. Before writing
ingestion or parsing code, load a sample of the actual source file(s) and inspect the
real structure. `docs/DATA_MODEL.md` marks several raw-field mappings as "unconfirmed,
pending Phase 1 inspection" for exactly this reason — resolve them by inspection, not
by memory or convention, and update the doc with what you actually find.

## 4. Preserve cricket correctness

This domain has real rules that are easy to get subtly wrong: legal vs. illegal
deliveries, wides, no-balls, byes, leg-byes, who a ball counts against (batter faced?
bowler legal ball?), bowler-credited vs. non-bowler wickets, run-outs, retired hurt vs.
retired out, Super Overs, DLS-adjusted matches, and innings/match boundaries. Any change
touching scoring, extras handling, or dismissal attribution must be checked against
`docs/ANALYTICS_SPEC.md` and covered by a golden/reference test before being considered
done.

## 5. Structured analytics outputs

Every analytics function returns a structured object (a Pydantic model or equivalent),
never presentation-ready text. Formatting/narration is a separate, later concern (CLI
renderer, API response, AI narrative layer). This is what lets the same computation be
reused by CLI, API, frontend, charts, and AI without duplication.

## 6. Tests required for statistical logic

Any function that computes or aggregates a cricket statistic needs a test with a known
expected answer (unit test against synthetic data, or a golden test against a real,
manually-verified match/player result). Do not merge statistical logic without one.

## 7. Modular architecture, no premature infrastructure

This is a single deployable modular monolith. Do not introduce microservices, Redis,
PostgreSQL, Docker, message queues, vector databases, LangChain, or similar
infrastructure unless there is a demonstrated, current requirement — "might need it
later" is not sufficient justification. Prefer DuckDB + Parquet + Pydantic + pytest,
FastAPI (later, Phase 9), React + Vite (later, Phase 9).

## 8. Avoid unnecessary dependencies

Do not add a dependency to `pyproject.toml` because it "may be useful later." Add it in
the phase that actually uses it, and say why in `docs/DECISIONS.md` if it's a
non-obvious choice.

## 9. Additive changes unless refactoring is explicitly justified

Prefer additive changes over rewriting existing modules. If a refactor is genuinely
necessary (not just "cleaner"), explain why in the PR/commit description and in
`docs/DECISIONS.md` before doing it.

## 10. Run existing tests before and after every phase

Run `pytest` before starting work (to confirm the baseline is green) and again before
declaring a phase/task complete. A phase is not done if it broke previously-passing
tests, even in an area you didn't mean to touch.

## 11. Never silently change metric definitions

If you discover that an existing formula in `docs/ANALYTICS_SPEC.md` is wrong or
ambiguous, do not just change the code to a different definition. Update the spec
document explicitly, explain the change and its impact (which numbers move, and why the
old definition was wrong) in `docs/DECISIONS.md`, and update/add tests that pin the new
definition. Silent metric drift is the failure mode this whole architecture exists to
prevent.

## 12. Sample-size honesty

Never present a "best"/"worst"/leaderboard-style claim without checking it against the
configured minimum sample size for that stat type (see `docs/ANALYTICS_SPEC.md` and
`docs/QUERY_ENGINE_SPEC.md`). If a result is below threshold, the structured output must
say so rather than a caller silently hiding the caveat.

## 13. Player identity: resolve by registry id, never by display name alone

Confirmed by direct inspection of the real Cricsheet IPL dataset in Phase 1: the same
raw player name string can refer to two different real players (e.g. "Harmeet Singh"
resolves to two different Cricsheet registry ids across different matches), and the
same real player can appear under multiple name spellings (e.g. "Navdeep Saini" / "NA
Saini"). Any code that needs to know "is this the same player" must resolve through
the per-match `PlayerRegistryEntry` mapping (`docs/DATA_MODEL.md`) to a `player_id`,
never by comparing raw name strings directly — a name-string join will silently merge
or split real players' statistics.

## 14. Cricket rules are centralized in `rules/` — never reimplement them

`src/ipl_intelligence/rules/` is the single, permanent source of truth for every
derived cricket-statistics rule. Analytics code (Phase 3+), the query engine, and the
AI layer must consume `ipl_intelligence.rules` functions or the `deliveries_enriched` /
`dismissals_enriched` / `innings_state` tables they produce — never recompute any of
the following independently:

- **Legal-ball logic** (`is_legal_delivery`, legal-ball counting): use
  `ipl_intelligence.rules.deliveries.is_legal_delivery` / the enriched tables' columns.
- **Bowler-credited wickets**: use `ipl_intelligence.rules.dismissals.classify_dismissal`
  / `dismissals_enriched.is_bowler_wicket`. Never derive this from
  `player_out is not None` — confirmed by Phase 2 inspection that this naive check is
  wrong for run-outs and other non-bowler dismissals present in the real dataset.
- **Bowler runs conceded**: use `ipl_intelligence.rules.deliveries.bowler_runs_conceded`
  / `deliveries_enriched.bowler_runs_conceded`. Never sum `total_runs` directly — it
  includes byes/leg-byes, which must be excluded, and the wide/no-ball penalty is not
  always a flat 1 run (confirmed real cases up to 5).
- **Cricket over notation**: use `ipl_intelligence.rules.overs.legal_balls_to_cricket_notation`
  for anything displayed to a user. Never compute `legal_balls / 6` and print the
  result as if it were the over — that produces a decimal fraction (e.g. `650.833`),
  not valid cricket notation (`650.5`). Use `legal_balls_to_numeric_overs` only for
  rate arithmetic (e.g. economy), never for display.

If a rule genuinely needs to change, update `docs/ANALYTICS_SPEC.md` and
`docs/DECISIONS.md` first per rule 11 — do not patch the definition only in a
downstream analytics module.

## 15. A batting innings can consist entirely of 0 balls faced — never assume "batter" rows alone define it

Confirmed by a real case found in Phase 3 development (RG Sharma, match `501269`
innings 2, in the real dataset): a batter can arrive at the crease, stand at the
non-striker's end for the rest of the innings, and be run out — a genuine, out,
recorded innings with 0 runs and 0 balls faced, and the player never once appears as
`batter` on any delivery in that innings. Any code that counts a player's
matches/innings batted must include innings where they appear as **either** `batter`
OR `non_striker` (see `ipl_intelligence.analytics.batting.list_batting_innings`) —
grouping only on `batter_id` rows will silently undercount. This exact bug was found
and fixed in `batting_leaderboard`'s first implementation; don't reintroduce it in a
new query. Use `ipl_intelligence.analytics.batting`/`bowling` functions rather than
writing a new aggregate query from scratch when possible.

## 16. Never fabricate a visualization dimension the dataset doesn't contain

Cricsheet's ball-by-ball data has no shot-direction, pitch-position, or
ball-trajectory coordinates. Do not build (or let an AI layer request) a wagon wheel,
shot-direction map, pitch map, ball-trajectory plot, or any other visualization that
would require estimating where a ball was bowled or a shot was hit — from runs
scored, commentary text, or any other proxy. If a requested visualization needs a
dimension the dataset doesn't reliably support, return an explicit
`VisualizationSpec(supported=False, unsupported_reason=...)` (see
`ipl_intelligence.visualization.spec.unsupported_spec`) rather than inventing
plausible-looking coordinates. This mirrors rule 2 ("AI cannot invent cricket facts")
one level up: a visualization is also a factual claim about the data, and an
estimated/invented spatial dimension is exactly the kind of fabrication this project
exists to prevent.

## 17. Chase-pressure/situational evidence must stay measurable, never a manufactured probability

`match_intelligence.pressure`/`turning_points` (Phase 8) report only directly
measurable quantities — required run rate, runs required, wickets remaining, recent
scoring rate, a detected collapse's wickets/runs/balls — never a "win probability,"
"momentum score," or other synthesized single number. If a future phase wants a
probability-shaped metric, that requires a genuinely new, documented statistical model
(with its own spec section and validation), not an ad hoc percentage attached to
existing evidence. This is the Phase 8 concretization of the same principle rule 16
states for visualizations: don't manufacture a number (or a picture) the data doesn't
actually support.

## 18. Never state an unsupported counterfactual

Any code or prompt that explains "why" something happened in a match — the
`investigation` module (Phase 9) today, and any future storytelling/commentary layer —
may describe what measurably happened after a real event, but must never assert what
*would have* happened under a different, hypothetical one. Bad: "If Kohli had stayed
for two more overs, RCB would have won." Allowed: "After Kohli's dismissal, the
required rate rose from X to Y while RCB lost N wickets in M balls." Cricket matches
have multiple contributing factors, and observational ball-by-ball data does not prove
strict causality — prefer "major factor," "coincided with," "contributed
significantly," "placed the chase under pressure" over an unqualified "the reason
was" or "caused." This is the reasoning-language counterpart to rules 16-17: those
rules forbid manufacturing a picture or a number the data doesn't support; this rule
forbids manufacturing a hypothetical the data can't support either.

## 19. No fake precision in comparative claims

A metric difference (e.g. "16.5 higher strike rate", "0.62 lower economy") is a
legitimate, directly-computed fact and may always be stated. A synthesized "better by
X%" or similarly precise-sounding relative-superiority number (e.g. "Player A is
17.3% better than Player B") must never be stated unless that quantity has a
genuinely defined mathematical meaning the caller has been given (e.g. an explicit,
caller-supplied weighted comparison score, itself never presented as an unqualified
"objectively better" verdict — see `docs/ANALYTICS_SPEC.md` "Phase 10: weighted
comparisons"). This is the numeric-precision counterpart to rules 16-18: those rules
forbid fabricating a picture, a probability, or a hypothetical the data doesn't
support; this one forbids fabricating a false sense of exactness about "how much
better" one thing is than another.

## 20. Every user-facing result ships with its presentation

A new feature, query intent, result type or backend output that a user can see is not
done until it has its UI: a view built from the shared answer components
(`frontend/src/components/dashboard/primitives.jsx` -- `PlayerLine`, `TeamPill`,
`StatTile`, `HeadlineBadge`, `MatchMeta`, `MatchLink`, `EmptyResult` -- plus the
existing comparison / profile / leaderboard / matchup / record views), rendered on the
shared answer surface (`.answer-surface` / `.dash` in `dashboard.css`, on the "Stadium night" tokens in `frontend/src/index.css`), and
a frontend test. Never leave it to fall through to raw text, a `key=value` dump, a
Python/dataclass repr, raw field names or ids (`kings_xi_punjab`, `strike_rate`), or
unrounded floats -- and don't "postpone presentation" to a later phase. Reader-facing
strings the backend composes (claims, methodology, interpretation lines) follow the
same rule: format numbers (whole numbers exact, rates to 2 decimals) and describe
filters in words where the sentence is built. Show players with `PlayerLine` (photo or
initials), teams/venues by their dataset names from `/api/meta` (`team_labels`,
`venue_labels`), and state capped or empty results honestly ("first 10 shown",
"a proven result, not missing data"). Anything without a dedicated view still renders
through the generic labelled `DataView` -- that is the floor, not the goal.

## Working conventions

- Python 3.11+, `src/` layout, package name `ipl_intelligence`.
- Formulas and rule definitions live in docs, not just in code comments — code should
  implement the spec, not be the only place the spec exists.
- Prefer DuckDB SQL for aggregation-heavy analytics; use pandas only where it's genuinely
  clearer for transformation steps, not as a default.
- When a phase's scope is ambiguous, re-read `docs/ROADMAP.md` for that phase's stated
  objective, inputs, outputs, and completion criteria before expanding scope.
