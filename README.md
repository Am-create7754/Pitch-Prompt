# IPL Intelligence Engine

A production-quality AI-powered historical IPL analytics platform built on ball-by-ball
Cricsheet data.

## Core principle

**Python/SQL calculates. AI interprets and explains.** The system never lets a language
model invent or "remember" a cricket statistic — every number the user sees is computed
deterministically from the ball-by-ball dataset, validated, and only then handed to the
AI layer to explain in natural language. If the data can't prove something, the system
says so instead of guessing.

```
User Question
  -> Query Understanding
  -> Structured Intent
  -> Validation
  -> Analytics Tool Selection
  -> DuckDB/Python computation
  -> Structured Result
  -> AI/Narrative Layer
  -> Final Answer
```

## Project status

This repository has completed **Phase 12: Benchmarking, Optimization, Reliability,
Security Hardening & Production Readiness — IPL Intelligence v1.0**, hardening
(never rebuilding) everything Phases 0-11 already built: a reproducible benchmark
suite (`ipl_intelligence.benchmarks`, `python -m ipl_intelligence.benchmarks`) measures
correctness, grounding, deterministic-routing %, latency, and load against the real
dataset; see "Benchmarking & production readiness (Phase 12)" below for exact numbers,
commands, and the security review. Before that, Phase 11 delivered
**Productization — FastAPI API + React Intelligence Dashboard**. Phases 0-10 (below)
remain the source of truth: the
`ipl_intelligence.api` package (`python -m uvicorn ipl_intelligence.api.app:app`)
adapts the existing deterministic engine into a stable, typed HTTP API, and
`frontend/` (React + Vite) is a browser product built on top of it — the browser
never touches DuckDB or an API key directly; see "Running the product (Phase 11)"
below for exact commands.
The ingestion pipeline (`ipl_intelligence.ingestion`) turns raw Cricsheet IPL JSON into
a validated, canonical Parquet + DuckDB dataset; the rules engine
(`ipl_intelligence.rules`) derives deterministic cricket semantics on top of it; the
analytics layer (`ipl_intelligence.analytics`) answers structured batting, bowling,
team, venue, match/record, innings-phase, batter-vs-bowler matchup, comparison, and
threshold-search queries over all of that; the query engine
(`ipl_intelligence.query_engine`) resolves entity text to canonical ids, validates, and
routes a structured query to the right analytics function; the NLU layer
(`ipl_intelligence.nlu`) deterministically parses a free-text English or
basic-Hinglish question into that same structured query, an investigation request
("why"/"how"/"what changed"), or a story request ("compare X and Y deeply", "X's
career story"); the agent (`ipl_intelligence.ai`) routes each question
deterministic-first through Phase 6/8/9/10's parsers, falling back to a bounded AI
tool-orchestration loop — grounded entirely in deterministic tools, over either
Anthropic or OpenAI — only when the parser genuinely can't handle it; the match
intelligence engine (`ipl_intelligence.match_intelligence`) reconstructs what happened
inside one match — state, partnerships, collapses, scoring swings, chase pressure,
deterministic turning-point candidates — from the same rule-enriched delivery data; the
visualization engine (`ipl_intelligence.visualization`) turns any of that (plus
Phase 3/4 comparison/leaderboard/matchup results) into interactive Plotly charts and a
lightweight per-match HTML report, through a chart-library-neutral
`VisualizationSpec` contract; the investigation engine
(`ipl_intelligence.investigation`) answers "why did X lose?", "where did the chase go
wrong?", "what was the turning point?"-style questions by composing that same
match-intelligence evidence into cited findings and a non-causal, grounded conclusion;
and the story engine (`ipl_intelligence.story`) turns all of the above into
evidence-backed player comparisons, career stories, batter-vs-bowler matchup stories,
match stories, and qualified-leaderboard explanations — every claim citing the
deterministic evidence it rests on, contradictory evidence preserved rather than
cherry-picked, and never forcing a single "better" verdict unless the evidence (or an
explicit, fully transparent weighting) actually supports one (see "Using the agent",
"Investigating a match", and "Analytical stories & comparisons" below). The FastAPI
API and React frontend (Phase 11, see "Running the product" below) are the
user-facing product built on top of all of it.

> **Phase numbering note**: `docs/ROADMAP.md`'s original Phase 5/6/9/10 labels ("Match
> intelligence" / "Natural-language query engine" / "API + web application" /
> "Replay, visualization, optimization and production hardening") were superseded by
> an explicit re-scoping: this repository's actual Phase 5 was the deterministic query
> model/entity-resolution/validation/routing layer, Phase 6 was the deterministic NLU
> layer, Phase 9 was "Match Investigation & Evidence Reasoning," Phase 10 was
> "Evidence-Backed Analytical Storytelling, Comparative Intelligence & Visual
> Narratives," and this repository's actual Phase 11 was "Productization: FastAPI API
> + React Intelligence Dashboard" as described above (closest in spirit to
> `ROADMAP.md`'s original Phase 9, but scoped and ordered differently), and this
> repository's actual Phase 12 was "Benchmarking, Optimization, Reliability,
> Security Hardening & Production Readiness" (`ROADMAP.md` has no equivalent phase
> at all -- it ends at "replay, visualization, optimization and production
> hardening" as part of its original Phase 10, never broken out as its own
> benchmarking-first phase). `ROADMAP.md` itself was left unrenumbered — see
> `docs/DECISIONS.md` "Phase 5: phase-numbering discrepancy vs. ROADMAP.md".

See [docs/ROADMAP.md](docs/ROADMAP.md) for the full phase plan and
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the system design.

## Documentation

| Doc | Purpose |
|---|---|
| [docs/PRODUCT_SPEC.md](docs/PRODUCT_SPEC.md) | What the product does, for whom, and example questions it must answer |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Module boundaries, data flow, and technology choices |
| [docs/DATA_MODEL.md](docs/DATA_MODEL.md) | Canonical entities (Match, Innings, Delivery, Player, Team, Venue, Dismissal) |
| [docs/ANALYTICS_SPEC.md](docs/ANALYTICS_SPEC.md) | Formulas and cricket-rule semantics for every statistic |
| [docs/QUERY_ENGINE_SPEC.md](docs/QUERY_ENGINE_SPEC.md) | Structured intent representation for natural-language questions |
| [docs/AI_BOUNDARIES.md](docs/AI_BOUNDARIES.md) | What the AI layer may and may not do |
| [docs/TESTING_STRATEGY.md](docs/TESTING_STRATEGY.md) | Unit, integration, and golden-stat testing approach |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Phase 0 through Phase 10 plan |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Architecture decision log |

**Read [CLAUDE.md](CLAUDE.md) before making any changes** — it contains the permanent
development rules for this repository.

## Repository layout

```
src/ipl_intelligence/
  ingestion/      # Phase 1: Cricsheet loading, parsing, normalization into canonical schema
  rules/           # Phase 2: cricket correctness engine (legal deliveries, extras, dismissals)
  models/          # Pydantic entities: Match, Innings, Delivery, Player, Team, Venue, Dismissal
  analytics/       # Phase 3-4: batting/bowling/team/venue/match/matchup/comparison/search stats
  query_engine/    # Phase 5: structured query model, entity resolution, validation, routing
  nlu/             # Phase 6: deterministic English/Hinglish -> structured query parser
  match_intelligence/  # Phase 8: match state/partnerships/collapses/swings/chase pressure/turning points
  visualization/   # Phase 8: VisualizationSpec contract, Plotly renderer, SVG diagrams, match report, CLI
  investigation/   # Phase 9: evidence composition, deterministic rankings, investigation templates, planner
  story/           # Phase 10: comparative intelligence, claims/evidence, weighting, career/matchup/match/leaderboard stories, report, CLI
  ai/              # Phase 7: provider abstraction, curated tools, bounded agent, CLI (Phase 8 adds match-intelligence tools, Phase 9 adds the investigate tool + OpenAI provider, Phase 10 adds the story tool)
  api/             # Phase 11: FastAPI product API -- app.py, dependencies.py, models.py, errors.py, sessions.py, search.py, routers/
  cli/             # Command-line entry points

frontend/          # Phase 11: React + Vite browser product (JavaScript/JSX)
  src/
    api/           # Centralized fetch client (client.js)
    components/    # layout/, common/, charts/, evidence/, structured/ -- reusable UI building blocks
    context/       # Session-local conversation context (SessionContext.jsx)
    pages/         # AskPage, PlayersPage/PlayerDetailPage, MatchesPage/MatchDetailPage, ComparePage, LeaderboardsPage
    utils/         # useAsync.js -- fetch/cancel/error hook shared by every page

tests/
  unit/            # Fast, isolated unit tests (includes Phase 11's tests/unit/test_api_*.py)
  integration/      # Cross-module tests against the canonical dataset
  golden/          # Reference-stat regression tests (known correct answers)

outputs/           # Phase 8/10: generated charts/reports (gitignored, fully regenerable)

data/
  raw/             # Unmodified source data (Cricsheet), gitignored
  external/        # Reference/lookup tables (venue_aliases.csv, team_name_history.csv), checked in
  processed/       # Generated canonical Parquet/DuckDB artifacts, gitignored

docs/              # Architecture and specification documents (see table above)
```

## Getting started (development)

```bash
python -m venv .venv
.venv\Scripts\activate       # Windows
pip install -e ".[dev]"
pytest
```

Add `pip install -e ".[dev,ai]"` instead if you want the AI-enabled CLI (`python -m
ipl_intelligence.ai --ai`) — the base install is deterministic-only and the test suite
never needs the `ai` extra (see "Using the agent" below). `plotly` (interactive
charts) is a core dependency; add `pip install -e ".[viz-static]"` only if you also
want static PNG/SVG/PDF chart export, which needs a local Chrome/Chromium install
(see "Match intelligence & visualization" below).

This installs the Python package and its deterministic dependencies only. The
sections below build the dataset, and every deterministic/CLI capability from Phases
1-10 works from Python directly at this point. **For the full browser product (Phase
11 — FastAPI + React), see "Running the product (Phase 11)" further down**, which
needs the dataset built first (see "Building the dataset" below).

## Building the dataset

The canonical dataset is never checked into git — it's rebuilt from raw Cricsheet data
with one documented command. To download the official Cricsheet IPL dataset and build
everything in one step:

```bash
python -m ipl_intelligence.ingestion --download
```

If you already have the raw Cricsheet IPL JSON files (e.g. extracted from
`ipl_json.zip` from https://cricsheet.org/downloads/ipl_json.zip) under
`data/raw/ipl_json/`, just run:

```bash
python -m ipl_intelligence.ingestion
```

This discovers the raw match files, parses and validates them, and writes:

- `data/processed/{matches,innings,deliveries,dismissals,players,teams,venues,player_registry}.parquet`
- `data/processed/ipl.duckdb` — a DuckDB database with one table per Parquet file
  (Parquet is the source of truth; the DuckDB file is a regenerable convenience layer
  for SQL querying — see `docs/DECISIONS.md`)

and prints a dataset profile summary (match/innings/delivery counts, season range,
Super Over/D/L/no-result counts, validation warnings). The command fails loudly — with
no output written — if any raw file fails to parse or a fatal validation check fails;
see `--help` for `--raw-dir`/`--out-dir` overrides.

## Applying the cricket rules engine

Once the canonical dataset exists, apply Phase 2's deterministic cricket-rules engine
(legal deliveries, bowler-credited wickets, bowler runs conceded, running score/wicket
state — see `docs/ANALYTICS_SPEC.md` "Phase 2: cricket rules engine"):

```bash
python -m ipl_intelligence.rules
```

This reads the canonical Parquet files, applies the rules in
`ipl_intelligence.rules`, and writes three new enriched datasets alongside the Phase 1
ones (Phase 1's own files are never modified):

- `data/processed/deliveries_enriched.parquet`
- `data/processed/dismissals_enriched.parquet`
- `data/processed/innings_state.parquet`

...and adds them as new tables in the same `ipl.duckdb`. Prints a dataset-wide rules
audit (legal/illegal delivery counts, extras breakdown, team vs. bowler-credited
wicket counts, dismissal kinds discovered, Super Over delivery count, validation
warnings). Fails loudly with no output written if a rule invariant is violated; see
`--help` for the `--processed-dir` override.

## Running analytics

Once the rules-enriched dataset exists, build Phase 3's analytics fact tables
(resolves player/team identity onto every delivery — see `docs/DATA_MODEL.md` "Phase
3: analytics fact tables"):

```bash
python -m ipl_intelligence.analytics build
```

Then query from Python, e.g.:

```python
from ipl_intelligence.analytics.filters import AnalyticsFilters
from ipl_intelligence.analytics.batting import get_batting_stats, batting_leaderboard

stats = get_batting_stats(AnalyticsFilters(player_id="ba607b88", season="2016"))
top_run_scorers = batting_leaderboard("runs", limit=10)

# Phase 4: innings-phase splits compose with every existing filter for free
death_overs_sr = get_batting_stats(AnalyticsFilters(player_id="ba607b88", phase="death"))

# Phase 4: batter-vs-bowler matchups and discovery
from ipl_intelligence.analytics.matchups import get_matchup, batter_vs_bowlers
matchup = get_matchup(batter_id="ba607b88", bowler_id="495d42a5")
toughest_bowlers = batter_vs_bowlers("ba607b88", metric="dismissals", limit=5)

# Phase 4: deterministic record search -- an empty list is a proof, not a gap
from ipl_intelligence.analytics.search import search_batting_innings
double_centuries = search_batting_innings(min_runs=200)  # [] -- none exist (yet)
```

or print a player's career stats directly from the CLI:

```bash
python -m ipl_intelligence.analytics player "V Kohli"
```

See `docs/ANALYTICS_SPEC.md` ("Phase 3: core analytics" and "Phase 4: ...") for the
exact formulas and `src/ipl_intelligence/analytics/` (`batting.py`, `bowling.py`,
`teams.py`, `venues.py`, `matches.py`, `phases.py`, `matchups.py`, `comparisons.py`,
`search.py`) for every available function — all accept a composable `AnalyticsFilters`
(player/team/opponent/venue/season/phase/date-range/Super-Over-inclusion) rather than
one function per filter combination.

## Asking natural-language questions

Phase 6 adds one public entry point, `ask()`, that turns a free-text question directly
into a structured result — no LLM involved, everything still traces back to the same
`analytics` functions above:

```python
from ipl_intelligence.nlu.ask import ask

result = ask("How has Virat Kohli performed against Rabada in death overs?")
result.parse.status   # ParseStatus.PARSED
result.parse.query    # the StructuredQuery it built (batter, bowler, phase="death")
result.result.status  # QueryStatus.SUCCESS
result.result.data    # the same Matchup model analytics.matchups.get_matchup returns

# Ambiguity is never silently guessed -- distinguishing three separate outcomes:
ask("Kohli vs Rabada")                    # parsed OK; Phase 5 reports AMBIGUOUS_PLAYER
                                           # ("Kohli" -> two real players in this dataset)
ask("MS Dhoni vs Zzznotarealname")        # ParseStatus.AMBIGUOUS_INTENT -- can't tell
                                           # matchup from player-vs-team
ask("Who is the most clutch IPL player?")  # ParseStatus.UNSUPPORTED -- "clutch" has no
                                           # deterministic definition, never invented
```

Also supports controlled basic Hinglish (`"Kohli ne 2016 me kitne runs banaye?"`) and a
`result.parse` debug view (`matched_rule`, `extracted`) for inspecting exactly how a
question was interpreted — see `docs/QUERY_ENGINE_SPEC.md` "Phase 6" and
`src/ipl_intelligence/nlu/` (`rules.py` for the parser, `ask.py` for the entry point).

## Using the agent

Phase 7 adds an interactive CLI, `python -m ipl_intelligence.ai`, and a small
deterministic-first agent underneath it: Phase 6 handles a question directly when it
can; a bounded AI tool-orchestration loop (grounded entirely in the same `analytics`
functions, via a curated tool set — see `docs/QUERY_ENGINE_SPEC.md` "Phase 7") only
kicks in for genuinely complex/interpretive questions, and only when configured.

**1. Deterministic CLI** (no API key needed — this is the default):

```bash
python -m ipl_intelligence.ai
```

```
IPL Intelligence Agent
Dataset: IPL 2007-2026
(deterministic mode -- pass --ai to enable AI-assisted reasoning for complex questions)
Type 'exit' to quit

You > Kohli vs Rabada in death overs
Agent > batter_display_name=V Kohli, bowler_display_name=K Rabada, runs=0, balls=1, ...
```

**2. AI-enabled CLI** (requires `ANTHROPIC_API_KEY` **or** `OPENAI_API_KEY` — only one
is needed, whichever provider you actually have access to; copy `.env.example` to
`.env` or export it directly — see `.env.example` for every optional variable):

```bash
pip install -e ".[ai]"          # installs both provider SDKs (only one key is needed)
export OPENAI_API_KEY=sk-...    # or: export ANTHROPIC_API_KEY=sk-...
python -m ipl_intelligence.ai --ai
```

No OpenAI access? Just set `ANTHROPIC_API_KEY` instead — the agent auto-detects which
provider to use (`ai.config.resolve_provider_choice`; this project's Phase 9 default
prefers OpenAI when both keys happen to be set — force Anthropic explicitly with
`IPL_AI_PROVIDER=anthropic` in that case). Without any key configured, `--ai` still
runs — deterministic questions AND deterministic investigations (see "Investigating a
match" below) work exactly as above, and a question that genuinely needs AI reasoning
(or a failed provider call — a bad key, no credits, a network error) gets a clear
explanation instead of a crash (see `docs/AI_BOUNDARIES.md` "Phase 7", "Phase 9",
`docs/DECISIONS.md` "Phase 7.1: OpenAI as a second provider", "Phase 9: OpenAI as the
default provider").

**3. Debug mode** (route/tools/resolved-entities/timing after each answer, no
chain-of-thought exposed):

```bash
python -m ipl_intelligence.ai --ai --debug
```

Either mode also accepts a single question as arguments instead of starting an
interactive session, e.g. `python -m ipl_intelligence.ai --debug Virat Kohli career stats`.

**4. Running tests** — the full Phase 0-10 suite never calls a real AI provider (a
scripted `FakeProvider` stands in — see `docs/TESTING_STRATEGY.md` "Phase 7 tests",
"Phase 9 tests") and never depends on internet access (Phase 8/9's real-match golden
tests read the local dataset only):

```bash
pytest
```

You can also ask the agent about a specific match directly — Phase 8's questions route
deterministically, with no AI call needed:

```bash
python -m ipl_intelligence.ai "What happened in match 1082591?"
python -m ipl_intelligence.ai "Show the biggest partnership in match 1082591"
python -m ipl_intelligence.ai "Where did the chase go wrong in match 1082591?"
```

See `src/ipl_intelligence/ai/` (`agent.py` for routing/orchestration, `tools.py`/
`match_tools.py` for the curated tool set, `provider.py`/`anthropic_provider.py`/
`fake_provider.py` for the provider abstraction, `session.py` for conversation
context, `__main__.py` for the CLI) and `docs/AI_BOUNDARIES.md` for the hard boundary
this all enforces: the AI layer explains and interprets, but every number always
comes from a deterministic tool call.

## Match intelligence & visualization

Phase 8 reconstructs what happened inside one match and turns it into interactive
charts, entirely deterministically — no AI call is needed for any of the commands
below.

**Inspect a match** (structured evidence, printed as JSON — the same object the CLI's
`match` command charts and the agent's `inspect_match` tool returns):

```bash
python -c "import duckdb, json; from ipl_intelligence.match_intelligence.match import build_match_intelligence; \
  con = duckdb.connect('data/processed/ipl.duckdb', read_only=True); \
  print(build_match_intelligence('1082591', connection=con).model_dump_json(indent=2))"
```

**Generate one interactive chart** (`score-progression` | `chase-pressure` |
`over-by-over-runs` | `partnerships` | `collapse` | `phase`), optionally opening it in
your default browser:

```bash
python -m ipl_intelligence.visualization chart 1082591 score-progression --open
```

**Generate/open the mini match HTML report** (`outputs/matches/<match_id>/
match_report.html` — score progression, chase pressure, over-by-over runs,
partnerships, an innings partnership-flow SVG, turning-point candidates, and the raw
match facts, all in one file):

```bash
python -m ipl_intelligence.visualization match 1082591 --open
```

Static PNG/SVG/PDF export (`fig.write_image`, via the optional `kaleido` extra — `pip
install -e ".[viz-static]"`) is available programmatically
(`visualization.plotly_renderer.write_static_image`) but not wired into the CLI, since
interactive HTML is the primary Phase 8 output and static export must never block it
(see `docs/DECISIONS.md` "Phase 8: Plotly chosen for interactive charts").

See `src/ipl_intelligence/match_intelligence/` (`state.py`/`partnerships.py`/
`collapses.py`/`swings.py`/`pressure.py`/`turning_points.py`/`match.py`) and
`src/ipl_intelligence/visualization/` (`spec.py` for the chart-library-neutral
contract, `builders.py`, `plotly_renderer.py`, `recommender.py`, `svg.py`, `report.py`,
`__main__.py`) plus `docs/ANALYTICS_SPEC.md` "Phase 8" for the exact formulas/
thresholds and `docs/QUERY_ENGINE_SPEC.md` "Phase 8" for how match questions route
through the agent.

## Investigating a match

Phase 9 answers "why"/"how"/"what changed" questions about one match — "Why did RCB
lose this match?", "Where did the chase go wrong?", "What was the turning point of the
match?" — by composing Phase 8's match-intelligence evidence into cited findings and a
grounded, non-causal conclusion (never a fabricated "if only" counterfactual or a fake
win probability — see `docs/AI_BOUNDARIES.md` "Phase 9"). Same agent, same CLI as
above; investigation questions are simply a third recognized question family
alongside Phase 6's structured queries and Phase 8's match-intelligence questions.

**1. Deterministic investigation** (no API key needed):

```bash
python -m ipl_intelligence.ai "Why did Royal Challengers Bangalore lose match 1082591?"
python -m ipl_intelligence.ai "What was the turning point of the match in match 1082591?"
python -m ipl_intelligence.ai "Where did the chase go wrong in match 1082591?"
```

Follow-up questions reuse the match (and, where relevant, team) from the previous
turn — session-local only, never persisted:

```bash
python -m ipl_intelligence.ai
You > Explain this match like a cricket analyst in match 1082591.
You > Where did Royal Challengers Bangalore lose control?
```

**2. OpenAI-assisted investigation** (for a question too open-ended for the
deterministic patterns above — needs `OPENAI_API_KEY` or `ANTHROPIC_API_KEY`, see
"Using the agent"):

```bash
export OPENAI_API_KEY=sk-...
python -m ipl_intelligence.ai --ai "Give me a full analyst breakdown of how RCB's chase fell apart in match 1082591, with supporting evidence."
```

The model gets exactly one high-level tool, `investigate` (never raw deliveries or the
full `MatchIntelligence` object — see `docs/DECISIONS.md` "Phase 9: evidence is
compact by construction"), and reasons only over the compact `InvestigationResult` it
returns.

**3. Debug mode** (investigation type, match/team resolved, evidence/finding counts,
recommended visualizations, plus the usual route/tools/timing — never chain-of-thought):

```bash
python -m ipl_intelligence.ai --debug "Why did Royal Challengers Bangalore lose match 1082591?"
```

**4. Generating/opening the investigation report** (extends Phase 8's mini match HTML
report with an Investigation section — conclusion, evidence-cited findings,
limitations):

```bash
python -m ipl_intelligence.ai --report "Why did Royal Challengers Bangalore lose match 1082591?"
python -m ipl_intelligence.ai --open "What was the turning point of the match in match 1082591?"   # also opens it in your browser
```

**5. Running tests** (same command as above — Phase 9's unit and golden tests are part
of the same suite, and equally never call a real AI provider):

```bash
pytest
```

See `src/ipl_intelligence/investigation/` (`models.py` for the
`InvestigationType`/`EvidenceItem`/`Finding`/`InvestigationResult` contract,
`evidence.py` for compact evidence composition, `rankings.py` for the deterministic
rankings, `templates.py` for one template function per investigation type,
`planner.py` for the single `investigate()` entry point both the deterministic route
and the AI tool call) plus `docs/ANALYTICS_SPEC.md` "Phase 9" for the exact
evidence/finding contract and `docs/QUERY_ENGINE_SPEC.md` "Phase 9" for how
investigation questions route through the agent.

## Analytical stories & comparisons

Phase 10 answers questions a plain stats website can't — "Compare Kohli and Rohit
deeply and prove your conclusions," "Tell me Kohli's IPL career story," "Matchup
story Kohli vs Bumrah," "Tell me the story of this match," "Explain the strike rate
leaderboard" — by composing the SAME deterministic `analytics`/`match_intelligence`/
`investigation` results into evidence-cited claims, dimension-by-dimension
comparisons, and a conclusion that never forces a single winner unless the evidence
(or an explicit weighting) actually supports one. Every claim traces to real
evidence; a comparison with split leadership says so plainly rather than picking a
side (see `docs/AI_BOUNDARIES.md` "Phase 10").

**1. Deterministic CLI** (no API key needed — `python -m ipl_intelligence.story`):

```bash
python -m ipl_intelligence.story compare "Virat Kohli" "RG Sharma" --depth deep_dive --report
python -m ipl_intelligence.story player "Virat Kohli" --depth analysis
python -m ipl_intelligence.story matchup "Virat Kohli" "JJ Bumrah"
python -m ipl_intelligence.story match 1082591 --depth deep_dive --open
python -m ipl_intelligence.story leaderboard strike_rate
python -m ipl_intelligence.story leaderboard economy --bowling
```

`--depth quick|analysis|deep_dive` controls how many analytical dimensions are
included (never just "more words" — see `docs/ANALYTICS_SPEC.md` "Phase 10"). Add
`--report`/`--open` to write/open the HTML story report
(`outputs/stories/<story_type>/<slug>/report.html`). An optional, fully transparent
weighted overall score (never applied unless you ask for it — requirement 7's
"no forced winner" rule):

```bash
python -m ipl_intelligence.story compare "Virat Kohli" "RG Sharma" --weights "runs=0.3,strike_rate=0.7"
```

**2. Natural-language agent access** (same CLI as "Using the agent" above — Phase
10's `nlu` extension recognizes story-flavored comparison/career/matchup/match/
leaderboard phrasings and routes them deterministically; a plain "compare X and Y"
with no story-flavored keyword still goes through Phase 6's ordinary side-by-side
comparison, unchanged):

```bash
python -m ipl_intelligence.ai "Compare Virat Kohli and RG Sharma deeply and prove your conclusions."
python -m ipl_intelligence.ai "Tell me Kohli's IPL career story"
python -m ipl_intelligence.ai --ai "Give me a full breakdown comparing Kohli and Bumrah's death-over battles with evidence"
```

**3. Debug mode** (dimension results, evidence/claim counts, weighting, plus the
usual route/tools/timing — never chain-of-thought):

```bash
python -m ipl_intelligence.ai --debug "Compare Virat Kohli and RG Sharma deeply"
```

**4. Running tests** (same command — Phase 10's unit and golden tests, including
adversarial validation, are part of the same suite):

```bash
pytest
```

See `src/ipl_intelligence/story/` (`models.py` for the
`StoryType`/`AnswerDepth`/`Evidence`/`Claim`/`DimensionResult`/`WeightProfile`/
`StoryResult` contract, `directions.py`/`normalization.py`/`weighting.py` for
metric-direction/normalization/weighting, `claims.py` for claim construction and the
claim validator, `comparison.py`/`career.py`/`matchup_story.py`/`match_story.py`/
`leaderboard_story.py` for the five story types, `visual_narrative.py` for chart
selection, `report.py` for the HTML report, `planner.py` for the single
`answer_story_request()` entry point both the deterministic route and the AI tool
call) plus `docs/ANALYTICS_SPEC.md` "Phase 10" for the exact comparison-dimension/
weighting/qualification contract and `docs/QUERY_ENGINE_SPEC.md` "Phase 10" for how
story questions route through the agent.

## Running the product (Phase 11)

Phase 11 wraps every capability above in a FastAPI product API
(`ipl_intelligence.api`) and a React + Vite browser product (`frontend/`). The
browser NEVER talks to DuckDB or holds an API key — every request goes through the
FastAPI backend, which adapts Phase 0-10's existing Python contracts into stable
JSON responses (see `docs/ARCHITECTURE.md` "Phase 11").

### Prerequisites

- Python 3.11+ and the dataset already built (see "Building the dataset" above —
  `python -m ipl_intelligence.ingestion --download`, `rules`, then `analytics build`)
- Node.js 20+ and npm (for the frontend)
- Optional: `OPENAI_API_KEY` (or `ANTHROPIC_API_KEY`) for AI-assisted questions —
  everything else, including the entire browser product, works fully without one

### Backend installation

```bash
pip install -e ".[dev,api,ai]"
```

`api` adds FastAPI/Uvicorn; `ai` adds the OpenAI/Anthropic SDKs (optional — omit it
for a deterministic-only backend, which still runs the full product minus
AI-assisted answers).

### OpenAI configuration (optional)

```bash
export OPENAI_API_KEY=sk-...        # PowerShell: $env:OPENAI_API_KEY = "sk-..."
```

The key is read server-side only (`ipl_intelligence.ai.config`) and is never sent to
or readable by the browser — `GET /api/meta` exposes only `ai_configured: true/false`
and which provider, never the key itself. With no key configured, `/api/ask` still
answers every deterministic/investigation/story question fully; AI-assisted answers
explain the limitation instead of crashing (see `docs/AI_BOUNDARIES.md` "Phase 11").

### Run the backend

```bash
python -m uvicorn ipl_intelligence.api.app:app --reload --port 8000
```

Interactive OpenAPI docs: http://localhost:8000/docs (schema: `/openapi.json`).
`--reload` is a development convenience; omit it for a longer-running local session
(its file-watcher reload was found unreliable mid-session in this project's own dev
environment — see `docs/DECISIONS.md` "Phase 11" — if the backend seems to be serving
stale behavior after an edit, stop it and restart the command above rather than
relying on `--reload` alone).

### Frontend installation

```bash
cd frontend
npm install
```

### Run the frontend

```bash
npm run dev
```

Opens on http://localhost:5173 by default, with `/api/*` requests proxied to the
backend on port 8000 (`frontend/vite.config.js`) — start the backend first.

### Open the browser

Navigate to http://localhost:5173. Primary navigation: **Ask AI**, **Players**,
**Matches**, **Compare**, **Leaderboards**. Every route is bookmarkable/refresh-safe
(e.g. `/players/ba607b88`, `/matches/1082591`, `/compare`).

### Run backend tests

```bash
pytest
```

Same command as every other phase — Phase 11's API tests
(`tests/unit/test_api_*.py`) run against the real local dataset (skip-if-absent, same
convention as every golden test) and never require a live AI provider (`FakeProvider`
covers the AI route; see `tests/unit/conftest.py`).

### Run frontend tests

```bash
cd frontend
npm test
```

Vitest + React Testing Library — focused tests on structured-answer rendering,
evidence expansion ("Why this conclusion?"), the visualization adapter, loading/error/
ambiguous/empty states — not hundreds of shallow snapshot tests.

### Build the frontend (production bundle)

```bash
cd frontend
npm run build
```

Outputs static files to `frontend/dist/` (served by any static file host in front of
the FastAPI backend — Phase 11 does not include a production deployment setup, see
"Scope boundary" in `docs/DECISIONS.md`). `npm run preview` serves that build
locally for a final check.

### Player DNA (Phase 15)

Each player page has a **Playing DNA** section: batting and/or bowling style
dimensions (scoring tempo, boundary profile, consistency, phase profile, usage;
economy, control, wicket-taking, phase economy, usage), each with its percentile
among qualified players, the player's most distinctive traits, a percentile chart, and
the most similar qualified players of the same role -- every similarity shown with
why (shared traits and differences, with both players' actual numbers). Ask supports
"players similar to V Kohli", "JJ Bumrah's bowling DNA" and "how similar are V Kohli
and RG Sharma". API: `GET /api/players/{id}/dna` and
`GET /api/players/{id}/dna/compare/{other_id}?role=batting|bowling`. Definitions and
safeguards: `docs/ANALYTICS_SPEC.md` "Phase 15: Player DNA".

Phase 16 adds **archetypes** (data-discovered player types, `/archetypes` page and
`GET /api/archetypes?role=`), a **Strengths and weaknesses** section per player
(`GET /api/players/{id}/weaknesses`: tested, sample-guarded findings with their evidence)
and **"similar but stronger"** (`GET /api/players/{id}/similar-stronger?dimension=`). Ask:
"MS Dhoni's strengths and weaknesses", "what type of player is AB de Villiers", "batting
archetypes", "players similar to V Kohli but stronger in his weakest area".

### Player photos

Avatars come from a local photo archive (one folder per player, 10-19 photos each).
Exactly **one** photo per player is copied to `frontend/public/players/<player_id>.jpg`
and mapped in the generated `frontend/src/assets/playerImages.js`:

```bash
.venv/Scripts/python.exe scripts/import_player_images.py "<archive>/images"
```

Folders are mapped to Cricsheet registry ids explicitly (CLAUDE.md rule 13); players
outside that mapping, or whose photo fails to load, show an initials avatar.

### Common troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| Frontend shows "Could not reach the IPL Intelligence API" | Backend isn't running on port 8000, or you're not going through the Vite dev server's proxy (open `:5173`, not `:8000/` directly, for the React app). |
| `/api/meta` / any endpoint returns 503 `data_not_ready` | The dataset hasn't been built yet — run the ingestion → rules → analytics build sequence (see "Building the dataset"). |
| AI-assisted questions say a provider isn't configured | Set `OPENAI_API_KEY` or `ANTHROPIC_API_KEY` in the shell that runs the backend, then restart it. |
| Backend seems to ignore a code change | `--reload`'s watcher was found unreliable in this project's dev environment (see `docs/DECISIONS.md` "Phase 11") — stop and restart `uvicorn` manually. |
| CORS error in the browser console | You're loading the frontend from an origin other than `http://localhost:5173`/`http://127.0.0.1:5173` — set `IPL_API_CORS_ORIGINS` (comma-separated) on the backend to match, or use the default dev origin. |
| `npx vitest run` hangs or times out | This project's dev environment needs Vitest's `threads` pool, not the default `forks` pool — already configured in `frontend/vite.config.js`; use `npm test`, not a bare `vitest` invocation with a different config. |
| `npm test` reports "Timeout waiting for worker to respond" / 0 tests run | Transient: the Vitest worker pool is sensitive to heavy concurrent CPU load in this dev environment (e.g. a benchmark run happening at the same time) — not a code regression. Re-run `npm test` once the other process finishes; see `docs/TESTING_STRATEGY.md` "Phase 12 tests". |

See `src/ipl_intelligence/api/` (`app.py` for the FastAPI app/middleware/lifespan,
`models.py` for the request/response contracts, `dependencies.py`/`errors.py` for
shared plumbing, `sessions.py` for session-local conversation context,
`search.py` for entity autocomplete, `routers/` for the endpoint families,
`visualization_helpers.py` for resolving charts on the `/api/ask` path) and
`frontend/src/` plus `docs/ARCHITECTURE.md`/`docs/AI_BOUNDARIES.md`/
`docs/DECISIONS.md` "Phase 11" for the full design rationale.

## Benchmarking & production readiness (Phase 12)

`ipl_intelligence.benchmarks` (`src/ipl_intelligence/benchmarks/`) is a reproducible
benchmark/hardening suite over the real local dataset -- it measures the existing
engine, it never reimplements it. See `docs/DECISIONS.md` "Phase 12" for the two real
bugs it found and fixed (a leaderboard qualification-filter wiring bug, and an NLU
filler-word bug that broke players whose Cricsheet initial is "A") and one significant
profiled-but-deliberately-not-rewritten performance finding (an N+1 per-season query
pattern making `GET /api/players/{id}` take ~4.4s).

### Run the benchmark suite

```bash
python -m ipl_intelligence.benchmarks --quick
```

Fast subset (~90 cases, skips the load test) for iteration. For the full suite used to
generate `reports/benchmark_report.md`:

```bash
python -m ipl_intelligence.benchmarks --full
```

Runs the complete ~270-case correctness/routing benchmark, grounding/adversarial
checks, deterministic-operation timings, real-server API latency, payload-size
checks, and a concurrency/load test -- writing `reports/benchmark_report.md` (and a
machine-readable `reports/benchmark_report.json`) when it finishes. Add `--ai` to
also attempt a small, optional live AI-efficiency sample (never required; degrades to
"NOT MEASURED" cleanly if no provider is configured or a live call fails -- see
`docs/DECISIONS.md` "Phase 12: token-usage plumbing"). Add `--no-load` to skip the
real-server section (correctness/grounding/deterministic-performance only, faster).

### What it measures

- **Correctness / routing**: ~270 systematically-generated benchmark questions
  (real entities pulled from the dataset, phrasings proven in
  `tests/unit/test_nlu_*.py`) run through the real `ai.agent.Agent`, cross-checked
  field-by-field against `query_engine.pipeline.execute_query` called directly --
  reports overall accuracy, per-category accuracy, and the deterministic-routing
  percentage (how many questions needed no LLM call at all).
- **Grounding / hallucination**: runs `story.claims.validate_story_claims` against
  real deterministic `StoryResult`s (expected clean -- and confirmed clean) AND
  against hand-built adversarial claims/AI answers designed to be caught (a
  fabricated number, a wrong player attribution, a bare superlative, an unknown
  evidence id, a tool call for a tool that doesn't exist, a SQL-injection-style
  argument, a simulated provider failure, a runaway tool-call loop) -- proving the
  grounding/safety machinery actually works, not just that it's never been triggered.
- **Performance**: p50/p95/p99 timings (after warm-up, over multiple iterations) for
  representative deterministic operations and, in `--full` mode, real HTTP endpoints
  against an actual running `uvicorn` server (never `TestClient` -- see
  `docs/DECISIONS.md` "Phase 11" for why that distinction matters for this codebase).
- **Load**: a lightweight concurrency test (1/4/8/16 concurrent clients) against the
  real server, reporting throughput and latency at each level -- the practical safe
  operating range for this single-machine v1 architecture, not a claim of scale.

No live OpenAI/Anthropic call is ever required for the suite to run; every
correctness/grounding/adversarial measurement uses `provider=None` or a scripted
`FakeProvider`, matching every other automated test in this project.

## Running without AI credits

No AI provider or paid credits are needed for the product's normal use: player stats,
leaderboards, comparisons, matchups, match investigations, stories and Universal
Search/Detective are all answered deterministically, and never call the AI provider.
AI is only tried for a question none of those recognize. If the provider is missing,
out of credits (HTTP 429 `insufficient_quota`), or unreachable, that question gets a
plain explanation plus working examples. A short circuit breaker stops repeated calls
to a failing provider (see `docs/DECISIONS.md` "Ask works without AI credits").

## Daily Matches (Phase 18)

`/daily` -- "The Match Wire": every international Test, ODI and T20I (men's and women's,
9,992 matches from Cricsheet), analysed after it ends. Each match opens a broadcast-style
replay: a strip of every delivery you can scrub or play, the scoreboard and batters at the
crease as of that ball, player cards when a new batter or bowler arrives (career as of the
day before), synced charts, "what history says" (how earlier matches in the same situation
finished -- backtested), full scorecards, partnerships and the ground's record.

```bash
python -m ipl_intelligence.matchcentre build --download   # ~10 min, all three formats
python -m ipl_intelligence.matchcentre sync               # daily: new matches + stored analyses
```

To run the sync automatically every day, register `scripts\daily_sync.cmd` with Windows
Task Scheduler (exact command in `docs/MATCH_CENTRE.md` §3).

Post-match only (Cricsheet publishes after a match ends). Details: `docs/MATCH_CENTRE.md`.

## Research agent (Phase 17)

Ask a multi-part question and get a research report instead of a single number:

- "Why did CSK struggle in away chases after 2020?"
- "Which teams recovered most often after losing 3 wickets inside the powerplay?"
- "Was Kohli's improvement in the death overs actually significant compared with his earlier seasons?"
- "Find teams that looked strong initially but frequently collapsed late in successful-looking chases."
- "Which players could have solved Mumbai Indians' middle-over weakness based on Player DNA and similarity?"

The agent plans a study (hypotheses, the evidence each needs, tool steps, a budget),
runs existing deterministic tools, tests each hypothesis (with counter-evidence and
multiple-comparison correction), and returns: executive finding, plan, findings by
hypothesis, supporting metrics, counter-evidence, charts, examples, limitations and a
synthesis tagged OBSERVED / INTERPRETATION / LIMITATION. It works fully without an AI
provider. In the browser it appears in Ask; the API is `POST /api/research`
(`{"question": ..., "ai_enabled": true, "max_tool_calls": 16}`). Details:
`docs/RESEARCH_AGENT.md`.

## Universal Search & Cricket Detective (Phase 13)

Search every innings, chase, spell, partnership and matchup by condition, or find
matches that fit a named, deterministic pattern. Every result says **why** it matched
(the rule plus the measured values), and Detective results add a score **timeline**
(e.g. `7/0 → 7/4 → 145/6`), the batting side's **result**, and a chart with the evidence
interval highlighted. See `docs/QUERY_ENGINE_SPEC.md` "Phase 13" and
`docs/ANALYTICS_SPEC.md` "Phase 13: Cricket Detective patterns".

**In the app**: the **Search** page (`/search`) has Universal Search and Detective tabs
(pattern picker with editable, documented thresholds), removable condition chips, and a
**Refine** box ("Only after 2020", "Only RCB", "Where 3 wickets fell before 50"). The
same searches work in **Ask AI** (start with "find/show/list/which ..."), where
follow-ups refine the previous search.

```text
Find successful 180+ chases
Find successful chases where 3 wickets fell before 50
Find death bowlers with economy below 8
Find Virat Kohli innings where he was below 100 strike rate after 20 balls but finished above 150
Find bowlers who dismissed Virat Kohli 5 or more times
Find matches where a team collapsed but recovered and won
Find chases with a partnership rescue
Find close finishes after 2020
```

**Honesty rules**: every search goes through one deterministic parser and one
validator. Anything the grammar can't fully explain is declined, never guessed.
Concepts the data doesn't contain (bowling style, handedness, shot/pitch location, win
probability, "clutch") are refused with the reason. An ambiguous name ("Kohli", "DC")
is an error listing the candidates. Zero results is reported as a real, verified empty
answer. The optional AI parser (OpenAI by default) is used only when deterministic
parsing fails; it can only produce the same structured query (never SQL), which gets
the same validation.

**API**: `POST /api/search`, `POST /api/detective` (`{"question": ...}` or
`{"query": {...}}`, optional `"use_ai": false`), `POST /api/search/refine`
(`{"query": ..., "text": "Only after 2020"}`), `GET /api/search/capabilities`,
`GET /api/detective/patterns`.

**Performance**: Detective facts for every match are built once per process with
batched queries and cached. The API warms this cache at startup in small chunks that
never block other requests for long (`IPL_SEARCH_WARMUP=0` disables it). Measured
before/after numbers are in `docs/DECISIONS.md` "Phase 13: batched Detective scan".

**Benchmark**:

```bash
python -m ipl_intelligence.benchmarks.search
```

This writes `reports/search_benchmark_report.md`/`.json`: parse success, AST validity,
execution success, accuracy against independent SQL over the raw tables, false positives
(every returned Detective item re-checked against raw deliveries), p50/p95 latency, and
the deterministic vs AI-required share. Add `--ai` for a small live AI-parser sample; it
is reported as NOT MEASURED if the provider call fails.
