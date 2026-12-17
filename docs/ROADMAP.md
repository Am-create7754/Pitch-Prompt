# Roadmap

Each phase below is scoped to be independently completable and testable. Do not begin a
phase's tasks until the previous phase's completion criteria are met. Do not expand a
phase's scope to include later-phase work "while you're in there" (`CLAUDE.md` rule 9).

> **Note**: This document's phase numbers/labels below (Phase 5, 6, 9, 10) reflect the
> ORIGINAL plan and were deliberately left unrenumbered as the project's actual phase
> sequence diverged from it — see `README.md`'s "Phase numbering note" and
> `docs/DECISIONS.md` "Phase 5: phase-numbering discrepancy vs. ROADMAP.md" for the
> mapping. In particular, the API + web application work described below as "Phase 9"
> was actually delivered as this repository's Phase 11, "Productization: FastAPI API +
> React Intelligence Dashboard" (FastAPI backend under `src/ipl_intelligence/api/`,
> React + Vite frontend under `frontend/`) — scoped more broadly than this section
> anticipated (evidence/proof UI, comparison lab, match/player explorers, session
> context, visualization adapters) and building on Phases 5-10's actual (renumbered)
> outputs rather than only Phase 6/7 as originally planned below. This repository's
> actual Phase 12, "Benchmarking, Optimization, Reliability, Security Hardening &
> Production Readiness — IPL Intelligence v1.0," has no equivalent section below at
> all — this document's plan ends at Phase 10's "replay, visualization, optimization
> and production hardening," which folded benchmarking/hardening into the same phase
> as new features; the actual project instead gave it a dedicated, hardening-only
> final phase after Phase 11's product was built, adding
> `src/ipl_intelligence/benchmarks/` (a reproducible correctness/grounding/routing/
> performance/load benchmark suite, `python -m ipl_intelligence.benchmarks`) and
> fixing two real bugs the suite found (see `docs/DECISIONS.md` "Phase 12").
> Phase 13, "Universal Cricket Search + Cricket Detective" (`src/ipl_intelligence/search/`,
> `/api/search`, `/api/detective`, the frontend Search page), also has no section below;
> see `docs/QUERY_ENGINE_SPEC.md` "Phase 13" and `docs/DECISIONS.md` "Phase 13".
> Phase 15, "Player DNA + Similarity Engine" (`src/ipl_intelligence/dna/`,
> `GET /api/players/{id}/dna`, `GET /api/players/{id}/dna/compare/{other}`, the
> Player DNA view), was numbered by its brief; there is no Phase 14 section. See
> `docs/ANALYTICS_SPEC.md` "Phase 15: Player DNA". Phase 16, "Player Archetypes + Weakness
> Hunter" (`dna/archetypes.py`, `dna/weakness.py`, `dna/crossquery.py`, `/api/archetypes`,
> `/api/players/{id}/weaknesses`, `/api/players/{id}/similar-stronger`, the Archetypes page):
> see `docs/ANALYTICS_SPEC.md` "Phase 16". Phase 17, "Autonomous Cricket Research Agent"
> (`src/ipl_intelligence/research/`, `POST /api/research`, research reports in Ask): see
> `docs/RESEARCH_AGENT.md`. Phase 18, "Match Centre / Daily Matches" (`src/ipl_intelligence/matchcentre/`,
> `/api/matchcentre/*`, the `/daily` section): see `docs/MATCH_CENTRE.md`.

---

## Phase 0 — Architecture & project contracts

- **Objective**: Establish repository structure, module boundaries, and written
  specifications that every later phase builds against. No analytics, ingestion, or AI
  logic implemented.
- **Inputs**: Product vision (this conversation).
- **Outputs**: `docs/*.md` (nine documents), `README.md`, `CLAUDE.md`, `.gitignore`,
  `pyproject.toml`, empty module skeleton under `src/ipl_intelligence/`, empty test
  tree under `tests/`.
- **Major tasks**: Write all nine spec docs; scaffold package structure; set up pytest.
- **Tests**: `tests/test_sanity.py` — package imports cleanly, pytest runs.
- **Completion criteria**: All nine docs exist and are internally consistent; repo
  structure matches `ARCHITECTURE.md`; `pytest` passes; no analytics/ingestion/AI code
  exists yet (scope discipline, not an oversight).
- **Dependencies**: None.

---

## Phase 1 — Data ingestion and canonical dataset

- **Objective**: Load real Cricsheet IPL data, resolve every "UNCONFIRMED" item in
  `DATA_MODEL.md` by actually inspecting the source files, and produce a canonical
  Parquet dataset.
- **Inputs**: Cricsheet IPL ball-by-ball data (raw files placed in `data/raw/`).
- **Outputs**: Updated `DATA_MODEL.md` with confirmed field mappings; `ingestion`
  module; canonical Parquet files in `data/processed/`; `data/external/` alias tables
  (team renames, venue aliases, player aliases) seeded from what's actually found.
- **Major tasks**:
  1. Inspect raw Cricsheet file(s) directly (schema, format, field names) before writing
     any parsing code.
  2. Update `DATA_MODEL.md` to replace every "UNCONFIRMED" marker with a confirmed
     mapping or an explicit recorded decision.
  3. Implement parsing into canonical `Match`/`Innings`/`Delivery`/etc. records.
  4. Implement cross-validation (delivery-level sums reconcile with any raw summary
     totals).
  5. Seed `data/external/` alias tables for known historical team-name changes and
     venue-name variants found in the actual data.
- **Tests**: Unit tests for the parser against real sample files; integration test
  verifying reconciliation between derived and raw totals; a test that fails loudly if
  a delivery record can't be classified (rather than silently dropping/guessing).
- **Completion criteria**: A full IPL ball-by-ball canonical dataset is generatable from
  raw data via a repeatable ingestion step; `DATA_MODEL.md` has zero remaining
  "UNCONFIRMED" markers; tests pass.
- **Dependencies**: Phase 0.

---

## Phase 2 — Cricket rules/correctness engine

- **Objective**: Implement the `rules` module: legal-delivery detection, extras
  classification, dismissal attribution (bowler-credited vs. not), over/innings
  boundary handling — the derived fields `DATA_MODEL.md` and `ANALYTICS_SPEC.md` specify
  but that raw data doesn't hand over directly.
- **Inputs**: Canonical dataset from Phase 1.
- **Outputs**: `rules` module producing the derived fields (`is_legal_delivery`,
  `bowler_credited`, phase assignment, etc.) as an enrichment pass over the canonical
  dataset.
- **Major tasks**: Implement each derived-field rule from `ANALYTICS_SPEC.md`
  ("Foundational rule: legal deliveries" and related sections); handle Super Over and
  DLS-adjusted match edge cases per whatever Phase 1 confirmed about their
  representation.
- **Tests**: Unit tests for every cricket-correctness rule listed in
  `TESTING_STRATEGY.md`'s "Unit tests" section — this is the phase where those tests
  are actually written, not just planned.
- **Completion criteria**: Every rule in `ANALYTICS_SPEC.md`'s foundational and
  per-metric sections has a corresponding implementation and passing unit test.
- **Dependencies**: Phase 1.

---

## Phase 3 — Core analytics

- **Objective**: Implement core batting/bowling statistics, player seasons, team,
  venue, match, and leaderboard analytics functions as specified in `ANALYTICS_SPEC.md`.
- **Inputs**: Rule-enriched canonical dataset from Phase 2.
- **Outputs**: `analytics` module functions for: batting statistics, bowling
  statistics, player-season aggregates, team aggregates, venue aggregates, match
  records, and leaderboards — each returning a structured (Pydantic) result.
  A minimal `cli` surface to invoke these for manual verification.
- **Major tasks**: Implement each formula in `ANALYTICS_SPEC.md`'s "Batting
  statistics" and "Bowling statistics" sections; implement the minimum-sample-size
  policy as a reusable mechanism rather than per-function copy-paste.
- **Tests**: Unit tests per formula; golden tests against real, manually-verified
  player statistics (first golden tests in the suite).
- **Completion criteria**: Every statistic listed under "Core" in the product vision is
  computable and tested; CLI can print a player's career stats end-to-end.
- **Dependencies**: Phase 2.

---

## Phase 4 — Advanced analytics and matchups

- **Objective**: Phase statistics (powerplay/middle/death), batter-vs-bowler and
  batter-vs-team/bowler-vs-team matchups, player comparisons, season comparisons, venue
  analysis, best innings/spells, match search.
- **Inputs**: Phase 3's core analytics functions and infrastructure.
- **Outputs**: `analytics` functions for each item above, each returning structured
  results per `ANALYTICS_SPEC.md`'s "Matchup statistics" section and its extensions.
- **Major tasks**: Implement phase-filtered variants of core stats; implement matchup
  aggregation; implement comparison (multi-entity) result shapes; implement match
  search by criteria (e.g. "150+ scores").
- **Tests**: Unit + golden tests for phase boundaries and known matchup histories
  (e.g. a specific batter-bowler pair with a manually verified record).
- **Completion criteria**: Every statistic listed under "Advanced" in the product
  vision is computable and tested.
- **Dependencies**: Phase 3.

---

## Phase 5 — Match intelligence

- **Objective**: Partnerships, collapses, biggest overs, momentum changes, turning
  points, chase pressure, clutch/situational performance, defending/chasing analysis.
- **Inputs**: Phase 3/4 analytics infrastructure.
- **Outputs**: `analytics` functions producing structured match-intelligence events and
  aggregates; explicit, documented detection thresholds for "collapse," "turning
  point," etc. (these are specified here, not invented ad hoc — extend
  `ANALYTICS_SPEC.md`'s match-intelligence section with the concrete thresholds chosen).
- **Major tasks**: Design and document momentum/turning-point detection methodology
  before implementing it; implement partnership tracking; implement
  situational/clutch performance filters (chasing, defending, must-win, close finish).
- **Tests**: Unit tests against constructed match sequences with known
  partnerships/collapses; golden tests against real matches with well-known turning
  points.
- **Completion criteria**: Every statistic listed under "Match intelligence" in the
  product vision is computable and tested, with detection methodology documented.
- **Dependencies**: Phase 3, Phase 4.

---

## Phase 6 — Natural-language query engine

- **Objective**: Implement `query_engine` per `QUERY_ENGINE_SPEC.md` — structured intent
  representation, entity resolution, validation, and dispatch to `analytics` functions.
  **No LLM integration in this phase.**
- **Inputs**: Full `analytics` function registry from Phases 3-5.
- **Outputs**: `query_engine` module: intent types, validation logic, entity resolver
  (using `data/external/` alias tables), dispatch registry.
- **Major tasks**: Implement the structured intent Pydantic models; implement entity
  resolution against canonical Player/Team/Venue tables plus alias tables; implement
  validation rules from `QUERY_ENGINE_SPEC.md`; implement the intent-to-function
  dispatch registry.
- **Tests**: Unit tests for validation (valid/invalid/ambiguous intents); integration
  tests confirming dispatch reaches the correct `analytics` function and returns its
  structured result unchanged.
- **Completion criteria**: A hand-constructed structured intent (no NL parsing yet) can
  be validated and dispatched end-to-end for every intent type named in
  `QUERY_ENGINE_SPEC.md`.
- **Dependencies**: Phase 3, Phase 4, Phase 5 (dispatch targets must exist).

---

## Phase 7 — AI tool/agent integration

- **Objective**: Implement the `ai` module's provider-independent abstraction and wire
  natural-language understanding (NL -> structured intent proposal) and result
  explanation, strictly within `AI_BOUNDARIES.md`.
- **Inputs**: `query_engine` from Phase 6.
- **Outputs**: `ai` module: provider-independent LLM client abstraction; NL-to-intent
  proposal function (output validated by `query_engine`, never trusted directly);
  result-explanation function.
- **Major tasks**: Design the provider-independent interface (must not hardcode a
  single vendor's SDK/response shape into the rest of the system); implement
  intent-proposal prompting with `query_engine`'s validation as a hard gate; implement
  explanation prompting that only receives structured results as its factual context.
- **Tests**: Tests verifying a proposed intent that fails validation is rejected, not
  silently coerced; tests verifying explanation output doesn't introduce facts absent
  from the structured input (as feasible to test — see `TESTING_STRATEGY.md`).
- **Completion criteria**: A natural-language question from the product vision's
  example list can be answered end-to-end through the full pipeline in
  `ARCHITECTURE.md`, with every number traceable to `analytics`.
- **Dependencies**: Phase 6.

---

## Phase 8 — Storytelling and commentary

- **Objective**: Match summaries/stories, analytical explanations, commentary event
  generation and styles, using Phase 5's match-intelligence events as the factual
  backbone.
- **Inputs**: Phase 5 match-intelligence outputs, Phase 7 AI abstraction.
- **Outputs**: `ai` module extensions for narrative generation from a structured event
  sequence; a defined "commentary event" structured type.
- **Major tasks**: Define the structured event sequence a match story is built from;
  implement narrative generation strictly from that sequence (`AI_BOUNDARIES.md`:
  "Generate narratives from verified events").
- **Tests**: Tests verifying a generated story's factual claims (scores, dismissals,
  turning points mentioned) match the structured event sequence it was given.
- **Completion criteria**: A specific historical match can be narrated end-to-end with
  no fabricated events.
- **Dependencies**: Phase 5, Phase 7.

---

## Phase 9 — API + web application

- **Objective**: Expose the system via FastAPI and a React + Vite frontend as thin
  surfaces over `query_engine`/`analytics`/`ai`.
- **Inputs**: Full pipeline from Phases 1-8.
- **Outputs**: FastAPI app (introduced here, not before — per `CLAUDE.md` rule 7);
  React + Vite frontend.
- **Major tasks**: Define API endpoints mapping to `query_engine` intents and direct
  `analytics` calls (e.g. for a simple stats browser that doesn't need NL); build
  frontend views for the product vision's example interactions.
- **Tests**: API integration tests; frontend component/interaction tests as
  appropriate.
- **Completion criteria**: A user can ask a question through the web UI and get a
  narrated, data-backed answer.
- **Dependencies**: Phase 6, Phase 7 (Phase 8 for storytelling views).

---

## Phase 10 — Replay, visualization, optimization and production hardening

- **Objective**: Historical match replay, visual analytics/charts, performance
  optimization, and production-readiness (error handling at system boundaries, logging,
  deployment concerns).
- **Inputs**: Full system from Phases 1-9.
- **Outputs**: Replay feature (ball-by-ball playback with commentary from Phase 8);
  chart/visualization components; performance profiling and optimization where
  demonstrated necessary (not speculative); production hardening.
- **Major tasks**: Implement replay as a sequenced consumption of Phase 8's commentary
  events; implement visualizations over `analytics` structured results; profile and
  optimize genuinely slow paths (measured, not guessed); add production-grade error
  handling at true system boundaries (API input, external data).
- **Tests**: End-to-end tests of the replay feature; performance regression tests for
  any optimization work.
- **Completion criteria**: The full product vision's example question list is
  answerable and demoable end-to-end, including replay.
- **Dependencies**: All previous phases.

---

## Cross-phase rules

- Every phase starts and ends with `pytest` passing (`CLAUDE.md` rule 10).
- Every phase that changes a metric's meaning updates `ANALYTICS_SPEC.md` and
  `DECISIONS.md` (`CLAUDE.md` rule 11).
- No phase introduces infrastructure (databases beyond DuckDB, queues, containers, etc.)
  without a demonstrated requirement recorded in `DECISIONS.md` (`CLAUDE.md` rule 7).
