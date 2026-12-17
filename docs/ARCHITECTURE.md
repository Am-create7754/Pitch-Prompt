# Architecture

## Guiding rule

**Python/SQL calculates. AI interprets and explains.** An LLM is never the source of a
cricket statistic. The pipeline for any user question is:

```
User Question
  -> Query Understanding        (NL -> structured intent)
  -> Structured Intent          (typed, validated representation)
  -> Validation                 (entities resolve? sample size ok? phase/season valid?)
  -> Analytics Tool Selection   (which registered analytics function(s) answer this?)
  -> DuckDB/Python computation  (deterministic, testable)
  -> Structured Result          (typed object, e.g. a "player_matchup" record)
  -> AI/Narrative Layer         (explains/narrates the structured result)
  -> Final Answer
```

If a stage cannot produce a confident result (unresolved entity, insufficient sample,
no matching data), the pipeline stops and returns an explicit "cannot answer" /
"insufficient data" result rather than letting a later stage paper over it.

## System shape: modular monolith

This is one deployable Python package (`ipl_intelligence`), organized into modules with
clear one-directional dependencies. No microservices, no message queues, no separate
databases per module — DuckDB over Parquet is the only persistence layer needed at this
scale. See `CLAUDE.md` rule 7 for the infrastructure-restraint rule.

```
ingestion  ->  rules  ->  models  ->  analytics  ->  query_engine  ->  nlu  ->  ai
                              |    \                                   ^      ^
                              v     \                                  |      |
                      match_intelligence  ---------------->  visualization    |
                        (Phase 8: state,          |            (Phase 8: specs,
                         partnerships,             |             Plotly renderer,
                         collapses, swings,         v            SVG diagrams,
                         chase pressure,       investigation      match report/CLI)
                         turning points)       (Phase 9: evidence     ^
                                                 composition,          |
                                                 investigation         |
                                                 templates,            |
                                                 planner)  ------+     |
                                                                 v     |
                                                              story ---+
                                                          (Phase 10: comparative
                                                           intelligence, claims,
                                                           weighting, career/
                                                           matchup/match/
                                                           leaderboard stories,
                                                           report)
```

`match_intelligence` depends only on `rules`/`analytics` (never reimplements their
legal-ball/wicket/runs-conceded logic — CLAUDE.md rule 14); `visualization` depends on
`match_intelligence` (and directly on `analytics`'s Phase 3/4 result models, for
player/matchup/leaderboard charts) but never the reverse, and never computes a
statistic itself. `ai.match_tools` (Phase 7's tool architecture, extended in Phase 8)
is the one place `ai` reaches into `match_intelligence` directly.

`investigation` (Phase 9) depends only on `match_intelligence` (for evidence) and
`query_engine.resolution` (to resolve a team-focus phrase the same way every other
module does — never a second resolver). Both `nlu` and `ai` depend on `investigation`
(one-directional: `nlu` recognizes an investigation question and hands it an
`InvestigationRequest`; `ai.agent` and the AI-facing `investigate` tool both call the
same `investigation.planner.investigate` — there is exactly one investigation engine,
not a deterministic one and a separately-implemented AI one). `investigation` never
depends on `ai` or `nlu`, so there is no cycle. It also produces
`visualization_recommendations` referencing `visualization.spec` chart types (a
compact reference, not a chart object) — `investigation` never imports
`plotly_renderer` or renders anything itself; `visualization.report` is what turns an
`InvestigationResult` plus a `MatchIntelligence` into the extended HTML report.

`ai.agent.Agent` depends on BOTH `query_engine` (to execute a `StructuredQuery`
directly) and `nlu` (to try the deterministic parser first) — it does not replace
either, it orchestrates between them and a bounded AI tool loop when neither
suffices. Its tools (`ai/tools.py`) are a thin, validated adapter directly onto
`query_engine.registry.OPERATIONS` — no new capability is added at this layer.

`story` (Phase 10) depends on `analytics` (comparisons/batting/bowling/matchups/
qualification — every comparison dimension is a direct field or simple arithmetic
over an already-computed `analytics` result, never a new statistic), `match_intelligence`
(indirectly, via `investigation`), `investigation` (`story.match_story` wraps an
`InvestigationResult` as-is rather than re-deriving match evidence), `visualization`
(`story.visual_narrative` reuses Phase 8's builders/renderer — `build_player_comparison_spec`,
`build_season_trend_spec`, `build_matchup_spec`, `build_leaderboard_spec`, and every
match-intelligence chart builder — plus exactly one new multi-entity spec shape,
`build_multi_entity_phase_comparison_spec`/`build_multi_entity_season_trend_spec`,
where the existing single-entity builders don't fit a comparison), and
`query_engine.resolution` (to resolve player-name text, never a second resolver). Both
`nlu` and `ai` depend on `story` the same one-directional way they depend on
`investigation`: `nlu` recognizes a story-flavored question and hands it a
`StoryRequest`; `ai.agent` and the AI-facing `story` tool both call the same
`story.planner.answer_story_request` — one engine, two entry points, matching Phase
9's design exactly. `story` never depends on `ai` or `nlu`, so there is no cycle.

- **`ingestion`** (Phase 1, implemented): reads raw Cricsheet files, parses them, and
  produces canonical records. Nothing downstream ever reads raw Cricsheet files
  directly. Cohesive submodules: `source.py` (download + discover raw files),
  `parse.py` (raw JSON -> canonical Pydantic entities, plus cross-match aggregation
  for `Team`/`Venue`/`Player`), `validate.py` (fatal-vs-warning validation checks),
  `build.py` (Parquet + DuckDB writing, dataset profiling), `pipeline.py`
  (orchestration), `__main__.py` (the `python -m ipl_intelligence.ingestion` CLI).
- **`rules`** (Phase 2): the cricket-correctness engine — legal delivery detection,
  extras classification, dismissal attribution (bowler-credited vs. not), innings/over
  boundary handling. Ingestion produces raw-but-structured records; `rules` is what
  turns those into analytics-ready facts (e.g. "was this delivery legal for strike
  rate purposes").
- **`models`**: the canonical entity definitions (Pydantic) shared by every other
  module — `Match`, `Innings`, `Delivery`, `Player`, `Team`, `Venue`, `Dismissal`. See
  `DATA_MODEL.md`.
- **`analytics`** (Phase 3-4 implemented: core stats, phase splits, matchups,
  comparisons, search; match intelligence in Phase 5): deterministic statistics,
  matchups, and record search, built as DuckDB SQL over
  `deliveries_resolved`/`dismissals_resolved` (a Phase 3 fact-table layer resolving
  player/team identity onto Phase 2's rule-enriched deliveries — see `DATA_MODEL.md`).
  Every public function returns a structured (Pydantic) result — see
  `ANALYTICS_SPEC.md`. Composable `AnalyticsFilters` + `Qualification` objects (not a
  function per filter combination) keep the query surface from exploding — Phase 4
  added a single `phase` dimension to `AnalyticsFilters` and every existing Phase 3
  function became phase-aware for free, rather than growing a parallel set of
  phase-scoped functions (see `DECISIONS.md`).
- **`query_engine`** (Phase 5 implemented: structured query model, entity resolution,
  controlled-value normalization, validation, operation registry, deterministic
  execution pipeline; NLP translation into this structured form is a later phase — see
  `QUERY_ENGINE_SPEC.md` for the phase-numbering note vs. `ROADMAP.md`): accepts a
  `StructuredQuery` (raw-text entity references), resolves `player`/`team`/`venue` text
  against Phase 1's identity tables (`resolution.py` — `RESOLVED`/`AMBIGUOUS`/
  `NOT_FOUND`, never a silent guess), normalizes `season`/`phase`/`metric`
  (`normalize.py`), validates the result (`pipeline.py`), and routes it through a
  small explicit registry (`registry.py`) to the one existing `analytics` function that
  answers it. Contains no LLM calls and cannot execute anything outside its fixed
  `QueryIntent` registry — see `QUERY_ENGINE_SPEC.md`.
- **`nlu`** (Phase 6 implemented): deterministic natural-language understanding —
  turns a free-text English or basic-Hinglish question into a `query_engine.
  StructuredQuery` using only normalization, regex/phrase matching, and controlled
  vocabulary (no LLM, no NLP library). One public entry point, `nlu.ask.ask`, which
  parses then calls `query_engine.pipeline.execute_query` unchanged. See
  `QUERY_ENGINE_SPEC.md` "Phase 6" for the parser architecture and
  `AI_BOUNDARIES.md` for how this differs from Phase 7's LLM-based NLU (both produce a
  `StructuredQuery` for `query_engine` to validate; only one calls a model).
- **`match_intelligence`** (Phase 8 implemented): reconstructs what happened inside
  one match, entirely from Phase 1/2's rule-enriched delivery data (never
  recomputing legal-ball/wicket/runs-conceded logic). `state.py` builds per-delivery
  and per-over running state; `partnerships.py`, `collapses.py`, `swings.py`,
  `pressure.py` derive evidenced events (see `ANALYTICS_SPEC.md` "Phase 8" for the
  exact contracts); `turning_points.py` composes those into candidates; `match.py`'s
  `build_match_intelligence` orchestrates all of it once into the top-level
  `MatchIntelligence` evidence object (one reconstruction, many consumers — this
  phase's performance requirement).
- **`visualization`** (Phase 8 implemented): `Analytics / Match Intelligence ->
  Visualization Specification -> Renderer -> Plotly/SVG/static output`. `spec.py`
  defines the provider-independent `VisualizationSpec` contract; `builders.py`
  produces one from an already-computed `analytics`/`match_intelligence` result
  (never computes a statistic itself); `plotly_renderer.py` is the only module that
  imports Plotly; `recommender.py` suggests chart types for a given result type;
  `svg.py` holds the one structural (non-statistical) diagram; `report.py` builds the
  Phase 8 mini match HTML report (`outputs/matches/<match_id>/`); `__main__.py` is the
  `python -m ipl_intelligence.visualization` CLI. Never fabricates a visualization
  dimension the dataset doesn't support (CLAUDE.md rule 16) — such a request returns
  `VisualizationSpec(supported=False, ...)`.
- **`investigation`** (Phase 9 implemented): answers "why"/"how"/"what changed"
  questions about ONE match by composing already-computed Phase 8
  `match_intelligence` evidence — never recomputing a statistic (CLAUDE.md rule 14)
  and never inventing an event Phase 8 didn't detect. `models.py` defines the
  contract (`InvestigationType`, `EvidenceItem`, `Finding`, `InvestigationResult`);
  `evidence.py`'s `EvidenceCollector` composes compact evidence from
  `MatchIntelligence` fields; `rankings.py` computes deterministic rankings
  (biggest partnership, largest collapse, largest required-rate increase, ...) plus
  `effective_winner`/`effective_loser` (Phase 3's Super-Over-tie policy, applied
  here — see `DECISIONS.md`); `templates.py` holds one deterministic template
  function per `InvestigationType`, each producing evidence-cited findings and a
  non-causal conclusion (see `AI_BOUNDARIES.md` "Phase 9"); `planner.py`'s
  `investigate()` is the single entry point both the deterministic `nlu`/`ai` route
  and the AI-facing `investigate` tool call — there is one investigation engine, not
  two. See `ANALYTICS_SPEC.md`/`QUERY_ENGINE_SPEC.md` "Phase 9" for the full
  evidence/finding contract and routing diagram.
- **`story`** (Phase 10 implemented): evidence-backed analytical storytelling and
  comparative intelligence — "compare X and Y", "tell me X's career story",
  "matchup story X vs Y", "tell me the story of this match", "explain the leaderboard".
  `models.py` defines the contract (`StoryType`, `AnswerDepth`, `Evidence`, `Claim`,
  `DimensionResult`, `WeightProfile`/`WeightedScore`, `MetricCard`, `StorySection`,
  `StoryResult`); `directions.py` centralizes which direction ("higher_better"/
  "lower_better") is good for every supported metric, role-aware (a bowler's
  dot-ball percentage and a batter's point the opposite way); `normalization.py` is
  the ONE documented min-max transformation any weighted comparison goes through;
  `weighting.py` validates and applies an OPTIONAL, fully transparent
  `WeightProfile` — never applied unless the caller explicitly supplies one, so a
  plain comparison never implies a forced winner (CLAUDE.md rule 19); `evidence.py`
  is the Phase 10 counterpart of `investigation.evidence.EvidenceCollector`;
  `claims.py` builds `Claim`s (evidence-count-based strength, via
  `investigation.rankings.classify_strength`, reused not reimplemented) and
  `validate_story_claims` is the claim validator (structural, heuristic — same
  philosophy as `ai.agent._grounding_warnings`); `comparison.py` is the Comparative
  Intelligence Engine (composes `analytics.comparisons`, never recomputes a
  statistic); `career.py`, `matchup_story.py`, `match_story.py`,
  `leaderboard_story.py` are the other four story types; `visual_narrative.py`
  selects/builds the `VisualizationSpec`s a story's sections reference; `report.py`
  is the one HTML report composition architecture every story type shares;
  `planner.py`'s `answer_story_request()` is the single entry point both the
  deterministic `nlu`/`ai` route and the AI-facing `story` tool call — one engine,
  not two. See `ANALYTICS_SPEC.md`/`AI_BOUNDARIES.md`/`QUERY_ENGINE_SPEC.md` "Phase
  10" for the full contract, reasoning-language rules, and routing diagram.
- **`ai`** (Phase 7 implemented: agent + bounded tool orchestration; Phase 8 extends
  it with match-intelligence tools; Phase 9 extends it with the `investigate` tool
  and adds an OpenAI provider alongside Anthropic; Phase 10 extends it with the
  `story` tool; a later phase adds storytelling/commentary): a provider-independent
  abstraction over an LLM API
  (`provider.py`'s `AIProvider` protocol; `anthropic_provider.py` and
  `openai_provider.py` are the two real implementations — `config.
  resolve_provider_choice()` prefers OpenAI when both are configured, per this
  project's Phase 9 default (see `DECISIONS.md`) — `fake_provider.py` a scripted one
  for tests) plus the agent (`agent.py`) that routes each question
  deterministic-first: Phase 6's parser when it confidently handles the question
  (including Phase 8's `nlu` extension for match-id questions, Phase 9's `nlu`
  extension for investigation questions, and Phase 10's `nlu` extension for
  story-flavored questions -- see `QUERY_ENGINE_SPEC.md` "Phase 8"/"Phase 9"/"Phase
  10"), a small deterministic context-merge for slot-only follow-ups
  (`agent._try_followup`), otherwise a bounded (default 4 iterations) AI
  tool-calling loop over a curated tool set (`tools.py` for Phase 5's `QueryIntent`
  registry, `match_tools.py` for Phase 8's `inspect_match`/
  `get_match_turning_points`/`get_match_partnerships`/`get_chase_analysis`,
  `investigation_tools.py` for Phase 9's single `investigate` tool,
  `story_tools.py` for Phase 10's single `story` tool) — every tool
  call still goes through Phase 5's real entity resolution/validation/execution,
  Phase 8's `build_match_intelligence`, Phase 9's `investigation.planner.
  investigate`, or Phase 10's `story.planner.answer_story_request`, so the LLM
  never becomes a source of a cricket statistic. See
  `AI_BOUNDARIES.md` for the hard boundary this enforces and
  `QUERY_ENGINE_SPEC.md` "Phase 7"/"Phase 8"/"Phase 9"/"Phase 10" for the full
  routing diagram and evidence/provenance contract (`model.AgentResponse`).
- **`cli`**: unused placeholder — the analytics CLI lives at
  `analytics/__main__.py` (`python -m ipl_intelligence.analytics`) and the Phase 7
  agent CLI at `ai/__main__.py` (`python -m ipl_intelligence.ai`), following the same
  "one `__main__.py` per module that needs a command-line surface" pattern rather than
  centralizing unrelated commands under one `cli` package.
- **`api`** (Phase 11 implemented): the FastAPI product API
  (`uvicorn ipl_intelligence.api.app:app`) -- a THIN adapter layer, never a second
  place a statistic is computed (CLAUDE.md rule 14 applied at the HTTP boundary).
  `app.py` builds the app (CORS, exception handlers, a `lifespan` that opens ONE
  process-lifetime read-only DuckDB connection and constructs the shared `Agent`
  against it, plus an `asyncio.Lock`-based middleware serializing every `/api/*`
  request -- see "Concurrency" below and `DECISIONS.md` "Phase 11: shared DuckDB
  connection needs a request lock"); `models.py` defines request/response contracts,
  reusing existing Phase 3-10 Pydantic models directly wherever they're already the
  right shape (`BattingStats`, `MatchIntelligence`, `InvestigationResult`,
  `StoryResult`, `VisualizationSpec`, ...) rather than re-modeling them; `errors.py`
  maps every existing exception type (`PlayerNotFoundError`, `MatchNotFoundError`,
  `StoryError`, `InvestigationError`, `WeightProfileError`,
  `AnalyticsDataNotReadyError`) to a stable `ApiError` JSON shape; `sessions.py` is
  an in-memory, session-local `session_id -> ConversationSession` map (no
  persistence -- this phase's requirement 9); `search.py` is the one genuinely NEW
  capability (ranked multi-candidate autocomplete over `players`/`teams`/`venues`,
  distinct from `query_engine.resolution`'s single-answer resolution);
  `visualization_helpers.py` resolves chart specs for `/api/ask` responses (Phase
  9/10 results don't carry chart data themselves, only spec-TYPE recommendations);
  `routers/` is one module per endpoint FAMILY (`ask`, `players`, `matches`,
  `compare`, `leaderboards`, `health`), never one file per internal Python function.
  Every router calls straight into `story.planner.answer_story_request`,
  `investigation.planner.investigate`, `ai.agent.Agent.ask`, or a direct `analytics`/
  `match_intelligence` function -- there is no parallel "web" implementation of any
  capability.

**`frontend/`** (Phase 11 implemented, outside `src/ipl_intelligence/` since it's a
separate JavaScript/JSX project, not a Python package): a React + Vite single-page
app consuming ONLY `api/*` JSON -- it never imports DuckDB, never receives an API
key, and never recomputes a cricket statistic or builds chart data itself. `src/
api/client.js` centralizes every HTTP call; `src/components/charts/specToPlotly.js`
is the ONE place `VisualizationSpec` JSON is adapted into Plotly.js props (a
faithful port of `visualization/plotly_renderer.py`'s own mapping -- same
annotation colors, same horizontal-bar x/y convention); `src/components/
structured/` renders whichever of `investigation`/`story`/`simple_result` an
`/api/ask` response actually carries, driven by the response's own section/claim
structure rather than a hardcoded layout (this phase's requirement 12); `src/
components/evidence/ClaimCard.jsx`'s "Why this conclusion?" expansion is this
phase's signature interaction (requirement 13), rendering exactly the evidence/
counter-evidence/limitations a `Claim`/`Finding` already carries -- it never asks
the AI provider to re-explain evidence that already exists. `src/pages/` holds one
component per top-level route (Ask, Players, Matches, Compare, Leaderboards).

**`ipl_intelligence.benchmarks`** (Phase 12): a benchmark/hardening suite, not a new
capability layer -- every module calls straight into `query_engine`/`ai`/`analytics`/
`match_intelligence`/`investigation`/`story`/`api` and measures the result. `cases.py`
generates ~270 benchmark questions from real dataset entities; `runner.py` executes
them through the real `ai.agent.Agent` and cross-checks results against
`query_engine.pipeline.execute_query` called directly; `grounding.py` validates real
`StoryResult`s and runs adversarial probes through `story.claims.validate_story_claims`
and `ai.agent._grounding_warnings`; `performance.py`/`load.py`/`server.py` time
representative deterministic operations and real HTTP endpoints (via an actual running
`uvicorn` server, reusing Phase 11's proven real-server-concurrency-test pattern, never
`TestClient`); `report.py` assembles everything into `reports/benchmark_report.md`/
`.json`. See `docs/DECISIONS.md` "Phase 12" for what it found.

### Request flow

```
Browser (React + Vite, :5173)
    |  HTTP/JSON only (never DuckDB, never an API key)
    v
FastAPI (ipl_intelligence.api, :8000)
    |
    +--> ai.agent.Agent            (Phase 7 -- deterministic-first routing)
    +--> investigation.planner     (Phase 9 -- match investigations)
    +--> story.planner             (Phase 10 -- comparisons/careers/stories)
    +--> analytics / match_intelligence / visualization  (direct, for simple lookups
                                                            and chart-spec building)
    v
DuckDB + Parquet (data/processed/) <- real Cricsheet-derived data
```

React never bypasses FastAPI to reach any layer below it; FastAPI never reimplements
a capability those layers already provide -- it only adapts.

### Concurrency

The shared DuckDB connection and `Agent` (opened/built once at startup, not per
request -- reconstructing the `Agent` costs ~400ms, mostly AI provider client setup)
are NOT safe for truly concurrent access from multiple threads. FastAPI dispatches
sync route handlers to a thread pool, so `api.app`'s HTTP middleware
(`_serialize_database_access`) wraps every `/api/*` request (except `/api/health`)
in a single `asyncio.Lock`, serializing them end to end. This was found necessary by
real browser testing, not designed in speculatively -- see `DECISIONS.md` "Phase 11:
shared DuckDB connection needs a request lock" for the exact failure mode (React
StrictMode's dev-mode double-effect) and why a per-request-connection alternative
wasn't sufficient on its own.

**`ipl_intelligence.search`** (Phase 13): Universal Search + Cricket Detective. A typed
query AST (`model.py`), a condition registry (`registry.py`), a deterministic
compositional parser + follow-up refinement (`parser.py`), an optional AI parser that
can only emit that AST (`ai_parser.py`), ONE validator for both (`validator.py`), and an
executor (`executor.py`) that reads existing `analytics` functions, `innings_state` /
`deliveries_resolved` running state via bound-parameter SQL, and `patterns.py`'s cached
per-match Detective facts (built by `match_intelligence.match.build_match_intelligence_batch`,
which shares `_assemble` with the per-match builder). `service.run_search` is the single
entry point for `/api/search`, `/api/detective` and `/api/ask`. See
`docs/QUERY_ENGINE_SPEC.md` "Phase 13" and `docs/ANALYTICS_SPEC.md` "Phase 13: Cricket
Detective patterns".

**`ipl_intelligence.dna`** (Phase 15): Player DNA + Similarity Engine. `features.py`
defines each style dimension as a ratio of existing `BattingStats` / `BowlingStats`
leaderboard rows (overall + per phase) and standardizes them per role across qualified
players (cached per connection, warmed at API startup); `similarity.py` computes the
cosine + typical gap between two same-role profiles and the per-dimension evidence that
explains it; `service.py` assembles `DnaReport` / `DnaComparison` for
`GET /api/players/{id}/dna[/compare/{other}]`, the Ask route ("players similar to X")
and the AI `player_dna` tool (`ai/dna_tools.py`). The chart is
`visualization.builders.build_dna_profile_spec` (percentiles on one scale). See
`docs/ANALYTICS_SPEC.md` "Phase 15: Player DNA". Phase 16 adds `archetypes.py` (k-means over
the standardized DNA, names generated from cluster factor scores), `weakness.py` (tested /
thresholded strengths and weaknesses), `crossquery.py` ("similar but stronger") and
`intel.py` (one dispatcher for the agent route and the AI tool); `analytics.dismissal_patterns`
counts dismissal types.

**`ipl_intelligence.matchcentre`** (Phase 18): international Tests / ODIs / T20Is. `build`
runs the Phase 1-3 pipelines per format and combines them (own database, `CURRENT`
pointer); `analysis` builds the per-match scorecards and ball-by-ball timeline from the
rules-derived columns; `context` adds player cards (via `analytics.batting/bowling` with a
format + date filter) and the venue profile; `comparables` the backtested historical
projections; `service` stores analyses and serves the daily feed; `sync` adds recently
published matches. It never touches the IPL database. See `docs/MATCH_CENTRE.md`.

**`ipl_intelligence.research`** (Phase 17): the research agent. `planner.py` turns a
question into a `ResearchPlan` (one of five fixed designs: hypotheses, evidence required,
steps, budget, stopping conditions); `tools.py` is a Pydantic-validated allowlist of thin
adapters over `search` (innings scan, Detective patterns, fact-cache phase profiles),
`analytics.batting`/`comparisons`, `dna.crossquery` and `investigation`; `executor.py`
runs steps under the budget; `studies.py` turns tool outputs into tested `Evidence`,
verdicts and a tagged synthesis; `service.run_research` is the one entry point, used by
`POST /api/research` and by `ai.agent.Agent.ask` (research questions are routed before
the Phase 6 parser). It computes no cricket statistic itself -- only comparisons and
tests over numbers the existing modules return. See `docs/RESEARCH_AGENT.md`.

**`ipl_intelligence.understanding`**: query understanding and clarification for
questions the fixed-phrase parser doesn't confidently recognize. A cricket lexicon
(`lexicon.py`), entity mentions found with the Phase 5 resolvers plus a cached
per-player involvement aggregate used only for routing (`entities.py`), and
`interpret.understand` -> grounded readings of existing `StructuredQuery` /
`StoryRequest` shapes with a HIGH / MEDIUM / LOW / UNCLEAR confidence
(`model.Interpretation`). `ai.agent` executes HIGH/MEDIUM readings through the normal
pipeline, returns route `clarify` for LOW, and hands genuinely unexplained wording to
the AI route with the retrieved context. No SQL from the question, no vector store.
See `docs/QUERY_ENGINE_SPEC.md` "Query understanding and clarification".

## Data flow / storage

- **Raw data** (`data/raw/`): unmodified Cricsheet source files. Not checked into git
  (see `.gitignore`); fetched/documented by an ingestion script in Phase 1.
- **External/reference data** (`data/external/`): small, hand-maintained lookup tables
  this project owns — e.g. team-name-change mappings, venue alias mappings. These *are*
  checked into git because they're project-authored corrections, not bulk source data.
- **Processed/canonical data** (`data/processed/`): Parquet files produced by
  `ingestion`, queried by `analytics` (from Phase 2 onward, via `rules`-enriched
  views). **Parquet is the source of truth**; `data/processed/ipl.duckdb` is a derived,
  regenerable convenience artifact built by loading those same Parquet files as DuckDB
  tables — see `DECISIONS.md` "Parquet is the source of truth; DuckDB is a derived
  artifact." Neither is checked into git — both are regenerable from `data/raw/` via
  `python -m ipl_intelligence.ingestion`.

## Technology choices (and why)

| Choice | Rationale |
|---|---|
| DuckDB | Fast columnar SQL over Parquet with zero server/infra; ideal for ball-by-ball aggregation queries. |
| Parquet | Efficient columnar storage for the canonical dataset; plays natively with DuckDB and pandas. |
| Pandas | Used where it's genuinely clearer for row-wise transformation during ingestion, not as the default aggregation tool (prefer DuckDB SQL for aggregation). |
| Pydantic | Typed, validated canonical entities and structured analytics results. |
| pytest | Unit, integration, and golden/reference-stat tests (see `TESTING_STRATEGY.md`). |
| FastAPI + Uvicorn (Phase 11) | Thin, typed HTTP surface over `query_engine`/`analytics`/`investigation`/`story`/`ai` -- Pydantic request/response models reuse existing Phase 3-10 contracts directly; free OpenAPI docs. |
| React + Vite (Phase 11) | The browser product. Plain JS/JSX (no TypeScript conversion for this phase); `react-router-dom` for routes; no Redux -- plain hooks/context are enough at this product's state complexity. |
| Plotly.js + react-plotly.js (Phase 11) | Renders the SAME `VisualizationSpec` contract Phase 8's Python `plotly_renderer.py` already defines, via a JS port of its exact spec-to-trace mapping (`frontend/src/components/charts/specToPlotly.js`) -- never a second, JS-native charting decision. |
| Provider-independent AI abstraction | Keeps `ai` module swappable across LLM providers; enforces the boundary in `AI_BOUNDARIES.md` at the interface level, not just by convention. |

Explicitly **not** used unless a real requirement emerges: microservices, Redis,
PostgreSQL, Docker, message queues, vector databases, LangChain. See `CLAUDE.md` rule 7.

## Why this shape supports the product vision without building it yet

Every advanced feature in the product vision (matchups, situational analytics, match
intelligence, storytelling, commentary, replay) is a consumer of the same
`analytics` -> structured result contract. Phase 0 doesn't implement any of them, but the
module boundaries above mean each later phase adds functions/modules along an existing
seam rather than requiring a redesign.
