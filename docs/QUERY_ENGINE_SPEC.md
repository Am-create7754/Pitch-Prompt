# Query Engine Specification

## Scope of this document

This describes the **deterministic query engine** implemented in Phase 5:
`src/ipl_intelligence/query_engine/`. It defines the structured query model, entity
resolution, controlled-value normalization, validation, the operation registry, and the
execution pipeline. **No LLM integration is implemented here.** Translating free-form
natural language into the `StructuredQuery` this module accepts is a later phase's
concern (the `ai` module calls into `query_engine`, never the reverse — see
`AI_BOUNDARIES.md`).

> **Note on phase numbering**: `ROADMAP.md` originally labeled this module's structured
> intent/dispatch layer "Phase 6" and reserved "Phase 5" for match-intelligence
> features. This phase was executed under an explicit instruction that renumbers it:
> Phase 5 = query model & entity resolution (this document), with NLP translation
> deferred to a later phase. `ROADMAP.md` itself was intentionally left unrenumbered
> (out of scope for this phase) — see `DECISIONS.md` "Phase 5: phase-numbering
> discrepancy" for the full note.

## Pipeline

```
StructuredQuery (raw text entities)
  -> normalize controlled values      (phase, season, metric -- normalize.py)
  -> resolve entities                 (player, team, venue -- resolution.py)
  -> validate                         (required fields, qualification, search
                                        threshold compatibility -- pipeline.py)
  -> CanonicalQuery (resolved ids)
  -> route to registered operation    (registry.py)
  -> existing Phase 3/4 analytics function
  -> QueryResult (SUCCESS + data, or ERROR + structured QueryError)
```

`pipeline.build_canonical_query` performs everything up to and including validation and
returns `(CanonicalQuery | None, QueryError | None)` without executing anything —
useful for a future caller that wants to resolve+validate before committing to run a
query (e.g. to ask a clarifying question first). `pipeline.execute_query` calls it, then
routes the result to `registry.get_operation(...).handler` and returns a `QueryResult`.

## `StructuredQuery` / `CanonicalQuery`

Two Pydantic models, same shape, at two different resolution stages
(`ipl_intelligence.query_engine.model`):

- **`StructuredQuery`** — what was asked. Entity fields (`player`, `players`, `batter`,
  `bowler`, `team`, `opponent_team`, `venue`) are raw text. This is the shape a future
  NLP layer produces, or that a CLI/API caller builds directly today.
- **`CanonicalQuery`** — what it resolved to. The same shape with every entity field
  replaced by a canonical `*_id`. Only ever constructed by `build_canonical_query`
  after every entity resolved cleanly and validation passed.

Fields on both: `intent` (`QueryIntent`), `stat_type` (`StatType.BATTING`/`BOWLING`),
`season`, `phase` (`"powerplay"`/`"middle"`/`"death"`), `date_from`/`date_to`,
`include_super_overs`, `metric`, `ranking` (`Ranking`: metric, direction, limit),
`min_sample_size`, `search_target` (`SearchTarget`), `search_thresholds`
(`SearchThresholds`).

Deliberately **not** included anywhere in this module: a free-form SQL/expression
field, or any way to name an arbitrary Python callable. The only executable surface is
the fixed `QueryIntent` enum dispatched through `registry.py` — see "Safety boundary"
below.

## `QueryIntent` (8 operations)

| Intent | Required fields | Routes to |
|---|---|---|
| `player_stats` | `player`, `stat_type` | `batting.get_batting_stats` / `bowling.get_bowling_stats` |
| `player_vs_team` | `player`, `opponent_team`, `stat_type` | same, with `opponent_team_id` set |
| `player_at_venue` | `player`, `venue`, `stat_type` | same, with `venue_id` set |
| `matchup` | `batter`, `bowler` | `matchups.get_matchup` |
| `matchup_discovery` | `player`, `discovery_role`, `metric` | `matchups.batter_vs_bowlers` / `bowler_vs_batters` (added Phase 6) |
| `leaderboard` | `stat_type`, `metric` | `batting.batting_leaderboard` / `bowling.bowling_leaderboard` |
| `compare_players` | `players` (>=2), `stat_type` | `comparisons.compare_batting` / `compare_bowling` |
| `record_search` | `search_target`, `search_thresholds` | `analytics.search.search_*` (selected by `search_target`) |

`record_search` additionally accepts an optional `player` when `search_target` is
`batting_innings`/`bowling_innings` (e.g. "Kohli innings above 100") -- the resolved
`player_id` is threaded into the search's `AnalyticsFilters` only for those two
per-innings targets, since `team_totals`/`successful_chases`/`match_aggregate_runs`
have no player dimension to filter by (see `registry._SEARCH_TARGETS_WITH_PLAYER_SCOPE`
and `docs/DECISIONS.md` "Phase 6: player-scoped record search").

`player_vs_team`/`player_at_venue` share `player_stats`'s handler — they're kept as
distinct intents (rather than inferring the operation from which optional field is set)
so a caller's *intent* is explicit and a missing `opponent_team`/`venue` fails
validation with a specific, addressable field name instead of silently degrading to a
plain career-stats query.

## Entity resolution (`resolution.py`)

Operates only against Phase 1's small identity tables (`players`, `teams`, `venues` —
a few hundred to a few thousand rows each), **never** scanning `deliveries_resolved`
(295k+ rows) — resolution stays fast regardless of dataset size.

Every resolver returns an `EntityResolution` with a first-class `status`:
`RESOLVED` (exactly one match, `resolved` set), `AMBIGUOUS` (more than one plausible
match, `candidates` lists every one), or `NOT_FOUND` (zero matches). Nothing here ever
guesses a "closest" match.

- **Player** (`resolve_player`): (1) exact match on `display_name` or any
  `known_aliases` entry, normalized for whitespace/case. (2) surname match — the last
  whitespace-separated token of the input against the last token of a candidate name.
  (3) if the surname match is itself ambiguous *and* the input has more than one token,
  narrow by first-initial (e.g. "Virat Kohli" narrows to "V Kohli" over "T Kohli", both
  real players sharing the surname "Kohli" in this dataset — confirmed by direct
  inspection). A bare surname alone (e.g. "Kohli", or "Sharma" — "R Sharma" and
  "RG Sharma" share both surname *and* first initial) correctly stays `AMBIGUOUS`
  rather than guessing. No fuzzy/edit-distance matching is implemented — see
  `DECISIONS.md` "Phase 5: no fuzzy matching dependency added".
- **Team** (`resolve_team`): (1) exact match on `teams.raw_name`. (2) a centralized,
  hand-curated abbreviation map (`TEAM_ABBREVIATIONS`) covering common short forms
  (`CSK`, `MI`, `KKR`, ...). Abbreviations that map to more than one historically
  distinct `team_id` under the "never merge renamed franchises" identity policy (`RCB`
  → Bangalore-era or Bengaluru-era; `DC` → Delhi Capitals or Deccan Chargers) resolve
  `AMBIGUOUS`, never picking one silently — see `DECISIONS.md` "Phase 5: team
  abbreviation policy".
- **Venue** (`resolve_venue`): (1) exact match on `display_name` or any `raw_names`
  entry. (2) an unambiguous substring match against `display_name` (e.g.
  "Chinnaswamy" → "M Chinnaswamy Stadium"). Does not apply the real-world venue-rename
  aliases in `data/external/venue_aliases.csv` — those remain distinct `venue_id`s per
  existing Phase 1/3 policy.

## Controlled-value normalization (`normalize.py`)

- **`normalize_phase`**: reuses `analytics.phases.VALID_PHASES` — no boundary is
  redefined here. Case/whitespace-insensitive; raises `ValueError` for anything else.
- **`normalize_season`**: accepts either an exact `season_raw` match (e.g. `"2007/08"`)
  or a bare 4-digit year matched against `season_start_year` (e.g. `"2016"` →
  `"2016"`). Never accepts a season absent from the dataset and never guesses a nearby
  one.
- **`normalize_metric`**: resolves a small alias table (`METRIC_ALIASES` — `"SR"` →
  `"strike_rate"`, `"eco"`/`"econ"` → `"economy"`, `"wkts"` → `"wickets"`, etc.) and
  then validates the canonical name against the real supported-metric constant for the
  query's `stat_type` — `BATTING_LEADERBOARD_METRICS`, `BOWLING_LEADERBOARD_METRICS`
  (both now public constants on `analytics.batting`/`analytics.bowling`, promoted from
  private locals during this phase — see `DECISIONS.md`), or `MATCHUP_METRICS` for
  matchup-discovery ranking. This means `normalize_metric` can never advertise a metric
  the target analytics function doesn't actually support — the two can't drift.

## Validation (`pipeline.build_canonical_query`)

After normalization and resolution, in order:

1. Every `OperationSpec.required_fields` entry (see registry, below) must be present
   post-resolution — a missing one returns `QueryErrorCode.MISSING_REQUIRED_FIELD` with
   the specific field name.
2. `compare_players` requires at least 2 resolved players.
3. `min_sample_size`, if set, must be `>= 0` (`INVALID_QUALIFICATION` otherwise).
4. `record_search`'s `search_thresholds` must be compatible with its `search_target` —
   a bowling threshold (`min_wickets`) on a `batting_innings` search, or a batting
   threshold (`min_runs`/`min_strike_rate`) on a `bowling_innings` search, returns
   `INCOMPATIBLE_FIELDS`.

Every failure returns a structured `QueryError` (`code`, `message`, `field`, and
`candidates` when the code is one of the `AMBIGUOUS_*` codes) — never a raw Python
exception. See `QueryErrorCode` for the complete list of 13 codes.

## Operation registry (`registry.py`)

A single, explicit, typed dict — `OPERATIONS: dict[QueryIntent, OperationSpec]` —
mapping each `QueryIntent` to a thin adapter handler that builds `AnalyticsFilters` /
`Qualification` from a `CanonicalQuery` and calls the one existing Phase 3/4 analytics
function that answers it. Deliberately **not** a plugin framework: no dynamic
discovery, no decorators, no runtime registration — adding an operation means adding one
dict entry, by hand, in this file. No cricket statistic or SQL is computed in this
module (CLAUDE.md rule 14's "don't reimplement" extended to the query layer).

### Safety boundary

Only a registered `QueryIntent`'s handler in `OPERATIONS` can ever execute. There is no
code path from a `StructuredQuery`/`CanonicalQuery` to an arbitrary function, SQL
string, or Python expression — the query model has no such field (see above), and
`pipeline.execute_query` only ever calls `get_operation(canonical.intent).handler`.

## Two justified Phase 3/4 extensions

Implementing this phase surfaced two real gaps in the existing analytics API, both
fixed as the smallest justified extension rather than duplicating logic in
`query_engine`:

1. `batting_leaderboard`/`bowling_leaderboard` had no way to override sort direction —
   added an `ascending: bool | None = None` parameter to both, defaulting to prior
   behavior when unset (fully backward compatible).
2. The valid-metric sets for batting/bowling leaderboards and matchup discovery were
   private local variables — promoted to public module-level constants
   (`BATTING_LEADERBOARD_METRICS`, `BOWLING_LEADERBOARD_METRICS`, `MATCHUP_METRICS`) so
   `normalize_metric` has one real source of truth instead of a second, driftable copy.

See `DECISIONS.md` for the full rationale and backward-compatibility verification.

## `QueryResult`

The uniform envelope every `execute_query` call returns: `status`
(`SUCCESS`/`ERROR`), `data` (whatever structured analytics model the routed operation
produced — `BattingStats`, `list[Matchup]`, `list[PlayerInningsBatting]`, ... — left
untyped rather than modeled as a discriminated union, since every concrete type already
exists in `analytics.models`; see `DECISIONS.md`), `error` (`QueryError`, set only on
`ERROR`), and `canonical_query` (the resolved query that actually ran, set only on
`SUCCESS`, so a caller can see exactly which ids/filters produced `data`).

An empty `data` list (e.g. a `record_search` with no matching innings) is a `SUCCESS`
with `data=[]` — proof of absence within the dataset, never an error. See
`ANALYTICS_SPEC.md`'s search-function contract, which this preserves unchanged.

## What this module explicitly does NOT do

- It does not call an LLM and does not parse arbitrary English.
- It does not compute statistics — it only normalizes, resolves, validates, and routes
  structured queries to `analytics` functions that do.
- It does not fuzzy-match or guess an entity when resolution is ambiguous — ambiguity
  is always returned as a first-class, structured result.
- It does not expose any way to execute unregistered code (no free-form SQL/expression
  field anywhere in the query model).

## Phase 6: natural-language understanding layer (`ipl_intelligence.nlu`)

A separate module, `nlu`, sits in front of everything above: `nlu.ask.ask(question)`
turns free text into a `StructuredQuery` and then calls `query_engine.pipeline.
execute_query` on it unchanged. **No LLM, no arbitrary code execution, no new way to
compute a statistic** — `nlu` only ever produces a `StructuredQuery`, which flows
through the exact same resolution/validation/routing/execution path described above.

### Pipeline

```
raw text
  -> normalize (lowercase, strip punctuation)
  -> extract generic slots (top-N limit, qualification minimum, record-search
     threshold, season)                                          (nlu.slots)
  -> try the leaderboard-phrase family                            (nlu.rules)
     (checked before phase-word stripping -- see below)
  -> [if no match] extract phase, then try each question-family
     rule in a fixed order (Hinglish, record search, compare,
     matchup discovery, vs-clause, venue, player-stats fallback)  (nlu.rules)
  -> ParsedQuery (PARSED / AMBIGUOUS_INTENT / UNSUPPORTED / MALFORMED)
  -> [if PARSED] query_engine.pipeline.execute_query(query)       (query_engine)
  -> AskResult (parse info + Phase 5's QueryResult)
```

### Technique: deterministic pattern matching, not a framework

Per this phase's explicit constraint, `nlu` uses only normalization, regex/phrase
matching, and a small set of controlled-vocabulary tables (`nlu/vocab.py`) — no NLP
library, no embeddings, no LLM call. Architecturally this is an ORDERED LIST of
small, independently-testable "family" functions (`nlu/rules.py`), each of which
either returns a candidate `StructuredQuery` or declines so the next family gets a
turn — not one large if/elif chain, and not a dynamic plugin/registration framework
(consistent with `registry.py`'s "deliberately not a plugin framework" precedent).

### Entity extraction stays shallow, resolution stays Phase 5's

A family function captures a raw text SPAN (e.g. `"kohli"`, `"rabada"`) and puts it,
unresolved, on the `StructuredQuery` it builds — exactly the same raw-text contract
`StructuredQuery.player`/`.batter`/`.venue`/etc. already had. `nlu` never assigns an
id itself. The one exception, and the only place `nlu` touches a database connection,
is `_try_vs_clause`: to tell a `"X vs Y"` matchup apart from a `"X vs Y"`
player-vs-team question, it calls Phase 5's real `resolve_team`/`resolve_player`
against `Y` (small identity tables only, never the delivery table) and picks whichever
operation `Y` actually resolves as. If `Y` resolves as neither, that's reported as
`ParseStatus.AMBIGUOUS_INTENT` — not a guess.

### Four distinct "it didn't produce a clean answer" outcomes

This phase requires these to never collapse into one generic error:

| Layer | Outcome | Example |
|---|---|---|
| `nlu` (`ParseStatus`) | `AMBIGUOUS_INTENT` | wording could mean matchup OR player-vs-team, and neither side resolves to tell them apart |
| `nlu` (`ParseStatus`) | `UNSUPPORTED` | a real cricket concept with no deterministic definition ("clutch", "why did X lose") |
| `nlu` (`ParseStatus`) | `MALFORMED` | no recognizable question shape at all |
| `query_engine` (`QueryStatus.ERROR`) | entity ambiguity/not-found, invalid season/metric, etc. | `"Kohli"` parses fine (Phase 6's job); Phase 5 then reports `AMBIGUOUS_PLAYER` because two real players share that surname |

A fifth, easily confused with an error but not one: a syntactically valid, fully
resolved query whose search genuinely matches nothing (`QueryStatus.SUCCESS`,
`data=[]`) — unchanged from Phase 5's "empty list is proof of absence" contract.

### Controlled vocabulary, not invented formulas

`nlu/vocab.py` centralizes every phrase mapping: phase synonyms (`"death overs"` ->
`"death"`, reusing `analytics.phases.VALID_PHASES` unchanged, never a new boundary),
metric phrases, a small set of explicit leaderboard phrases (`"best death over
hitters"` -> batting/`strike_rate`/`death` — a deliberately named, documented mapping,
not a generic "best X" -> arbitrary-formula translator), a handful of city-name ->
team-abbreviation words (feeding Phase 5's real `resolve_team`, not a second
resolver), and a fixed list of named unsupported concepts (`"clutch"`, `"turning
point"`, ...). Adding a new supported phrasing means adding an entry here or a rule in
`rules.py` — never teaching the parser to guess.

### Basic Hinglish support

A fixed, small set of literal-token regex patterns in `nlu/rules.py`, only tried when
at least one Hinglish marker word is present in the question. This is controlled
phrase recognition, not Hindi grammar/word-order handling — see
`docs/DECISIONS.md` "Phase 6: Hinglish support scope."

### Explainability

Every `ask()` call returns a `ParsedQuery` regardless of outcome: `matched_rule` (which
family fired), `extracted` (every raw field the built `StructuredQuery` carries, before
Phase 5 resolution), `normalized_text`, and (for non-PARSED outcomes) a human-readable
`reason`. No internal SQL is ever exposed.

## Phase 7: the agent (`ipl_intelligence.ai.agent.Agent`)

Phase 7 adds one more layer in front of everything above: a bounded AI
tool-orchestration agent, used only when Phase 6's deterministic parser can't
confidently handle a question. It does not replace `query_engine` or `nlu` — it
routes between them and, when necessary, an AI provider whose only access to the
system is the same fixed tool set `query_engine.registry.OPERATIONS` already defines.

### Routing (deterministic-first)

```
question
  -> _try_followup(question, session)   -- a slot-only ("what about at the death?")
     matched?                              follow-up merged with the session's last
       -> execute, route=CONTEXT            resolved StructuredQuery (still no AI call)
     no match ->
  -> nlu.rules.parse(question)
     PARSED             -> execute via query_engine, route=DETERMINISTIC
     UNSUPPORTED        -> relay the named limitation, route=BLOCKED (never asks the AI)
     AMBIGUOUS_INTENT   -> relay the candidate operations, route=BLOCKED (never asks the AI)
     MALFORMED          -> provider configured? run the bounded AI tool loop, route=AI
                           no provider?          explain the limitation, route=BLOCKED
```

`UNSUPPORTED` and `AMBIGUOUS_INTENT` are deliberately terminal *before* reaching the AI
provider — an LLM asked "what should I do with an ambiguous/unsupported question" might
plausibly "help" by guessing, which is exactly the behavior Phase 5/6's ambiguity
contract exists to prevent (see `AI_BOUNDARIES.md` "Phase 7").

### The AI tool loop

Bounded by `IPL_AI_MAX_TOOL_ITERATIONS` (default 4, `ai/config.py`): each round sends
the system prompt + tool schemas + conversation so far to the provider
(`AIProvider.complete`); a response with no tool calls is the final answer; a response
with tool calls executes each one (`ai/execution.py`'s `execute_tool` — validates
arguments, builds a `StructuredQuery`, calls `query_engine.pipeline.execute_query`) and
feeds the results back for another round. Hitting the cap without a final answer
returns whatever evidence was gathered plus an explicit warning, never a fabricated
answer invented to close the loop.

### Tools = the Phase 5 registry, one-to-one

`ai/tools.py` defines exactly one tool per registered `QueryIntent` (`player_stats`,
`player_vs_team`, `player_at_venue`, `matchup`, `matchup_discovery`, `compare_players`,
`leaderboard`, `record_search`), each with a typed Pydantic argument model (the JSON
Schema a provider sees) and a `build_query` function producing the same
`StructuredQuery` shape Phase 6 already builds. No tool exposes SQL, a filesystem
path, or an arbitrary callable — see `AI_BOUNDARIES.md`.

### Conversation context

`ai/session.py`'s `ConversationSession` is session-local only (no database, no vector
memory): it remembers the last successfully resolved `StructuredQuery`/`QueryResult`
and a short capped turn history. `_try_followup` is the deterministic mechanism that
reuses it — extracting just a phase/season/top-N phrase from the new question and
patching it onto the previous query — so a slot-only follow-up never needs an AI call.
The AI route also receives a compact one-line context note (the previous turn's
resolved fields), never a growing raw transcript.

### Evidence/provenance contract

`ai/model.AgentResponse` is the uniform envelope: `route` (`deterministic` / `context`
/ `ai` / `blocked`), `answer`, `tools_executed` (one `ToolResult` per call — arguments,
resolved entities, and the real Phase 5 `QueryResult`, success or error), `warnings`,
`iterations`, and `duration_seconds`. A future frontend can render "answer based on 37
matchup balls across 11 matches" directly from `tools_executed` rather than trusting
`answer`'s prose.

## Phase 8: match-intelligence questions

A small, deliberately narrow `nlu` extension routes match-id questions ("What
happened in match X?", "Show the biggest partnership in match X", "Where did the
chase go wrong in match X?", "Show the match progression for match X", "Were there
any collapses in match X?") straight to Phase 8's `match_intelligence` engine,
entirely deterministically — no AI call, exactly like a normal Phase 6 `PARSED`
question. This is NOT a `StructuredQuery`: a match-id lookup has no player/team/venue
entity for `query_engine` to resolve, so `nlu.rules._try_match_intelligence`
(tried first in `parse()`, before any generic slot extraction, since a match_id is an
opaque -- often numeric -- token that must never be partially consumed by
season/phase/limit extraction) produces a `nlu.model.MatchIntelligenceRequest`
(`match_id`, `capability`) instead, carried on `ParsedQuery.match_intelligence_request`
alongside (never simultaneously with) `ParsedQuery.query`.

`ai.agent.Agent.ask` checks `match_intelligence_request` right after the normal
`PARSED` check and routes it straight to `ai.match_tools.execute_match_tool` — still
`Route.DETERMINISTIC`, still zero AI calls. A bare question with no match_id ("Where
did the chase go wrong?") deliberately does not match this family (never guesses which
match) and falls through to the normal pipeline -- typically `MALFORMED`, which then
either uses the AI route (if a provider is configured) or asks for clarification.

`ai/match_tools.py` is the Phase 8 tool set: `inspect_match` (full
`MatchIntelligence`), `get_match_turning_points`, `get_match_partnerships` (optionally
one innings), `get_chase_analysis` (chase-pressure evidence). Each is a typed Pydantic
argument model exactly like Phase 5's tools (`ai/tools.py`), but executes against
`match_intelligence.build_match_intelligence` rather than `query_engine.pipeline.
execute_query` (`ToolResult.match_intelligence_result`, added this phase alongside the
existing `query_result` field) -- see `ARCHITECTURE.md` "Phase 8" for why this is a
parallel execution path rather than forcing match lookups into `query_engine`'s
entity-resolution-shaped `StructuredQuery` model.

Visualization recommendations/specs are never constructed by the AI layer -- an agent
response may include `visualization.recommender.recommend(...)` output (a spec TYPE
suggestion) but the actual chart data always comes from `visualization.builders`,
fed only already-computed `analytics`/`match_intelligence` results (this phase's
"the LLM may select/recommend an existing visualization type; it may never construct
chart data" requirement).

## Phase 9: investigation questions

A second `nlu` extension, tried immediately BEFORE the Phase 8 match-intelligence
family (same reasoning: an opaque match_id token must never be touched by generic
slot extraction), recognizes "why"/"how"/"what changed" questions ("Why did RCB lose
this match?", "Where did the chase go wrong?", "What was the turning point of the
match?", plus four fixed Hinglish phrasings — see `nlu.rules._INVESTIGATION_PATTERNS`)
and produces an `nlu.model.InvestigationRequest` (`match_id: str | None`,
`investigation_type: investigation.models.InvestigationType`, `team_focus: str |
None`), carried on `ParsedQuery.investigation_request`.

Unlike `MatchIntelligenceRequest`, `match_id` here is deliberately OPTIONAL: a
follow-up question ("Where did RCB lose control?" after "Explain match 12345.")
legitimately omits it. `nlu` itself never touches session state (that stays owned by
`ai.session.ConversationSession`, per this project's "keep memory session-local"
principle) — it is `ai.agent.Agent._run_investigation` that fills `match_id` in from
`session.last_match_id` when the parsed request left it `None`, and that asks for
clarification (`Route.BLOCKED`) rather than guessing when there is no match context
either. A captured `team_focus` phrase like "they"/"it"/"the team" (a pronoun, not a
real team reference) is filtered out (`nlu.rules._PSEUDO_TEAM_WORDS`) and treated the
same as if none were captured.

`ai.agent.Agent.ask` checks `investigation_request` right before the Phase 8
`match_intelligence_request` check (both are tried before the generic `PARSED`
`StructuredQuery` path) and routes it to `investigation.planner.investigate` — still
`Route.DETERMINISTIC`, still zero AI calls. The AI-assisted route exposes the exact
same function through one tool, `investigate` (`ai/investigation_tools.py`) — there is
one investigation engine behind both routes, never a duplicated one. See
`ANALYTICS_SPEC.md` "Phase 9" for the evidence/finding contract this produces and
`AI_BOUNDARIES.md` "Phase 9" for the causal-language/counterfactual/no-probability
rules both routes are bound by.

`team_focus` (from either route) is resolved through the same `query_engine.
resolution.resolve_team` every other module uses — never a second resolver. If it
resolves ambiguously (e.g. "RCB" matching two differently-named historical
franchises), `investigation.planner.investigate` narrows the candidates using the
match's OWN participant list (`MatchIntelligence.teams`) before giving up — a
legitimate use of real match data, not a guess; if that still doesn't resolve it
uniquely, `InvestigationError` is raised with the real candidate list, surfaced to the
user exactly like a Phase 5 `AMBIGUOUS_*` error.

## Phase 10: analytical-story questions

A third `nlu` extension, `rules._try_story`, is tried immediately BEFORE the Phase 9
investigation family. It recognizes story-flavored comparison/career/matchup/match/
leaderboard questions ("compare X and Y deeply", "tell me X's career story",
"matchup story X vs Y", "tell me the story of this match", "explain the strike rate
leaderboard") and produces an `nlu.model.StoryRequest` (`story_type:
story.models.StoryType`, `depth: story.models.AnswerDepth`, `players`, `role`,
`batter`, `bowler`, `match_id`, `metric`), carried on `ParsedQuery.story_request`.

The critical design point: this family deliberately does NOT intercept a PLAIN
"compare X and Y" (no story-flavored keyword like "deeply"/"in detail"/"prove your
conclusions") — that phrasing still falls through unchanged to Phase 6's existing
`_try_compare` family, which returns a bare side-by-side `compare_players` result via
the normal `StructuredQuery` path. Only a question that explicitly asks for narrative
depth, proof, or an explicit verdict ("who is better") routes to the richer,
multi-dimensional Phase 10 engine instead — see `tests/unit/test_nlu_story.
py::test_plain_compare_is_not_intercepted_by_the_story_family` for the regression
test pinning this. `match_id` is optional the same way Phase 9's `InvestigationRequest.
match_id` is (a MATCH_STORY follow-up relies on `session.last_match_id`, filled in by
`ai.agent._run_story`, never by `nlu` itself).

`ai.agent.Agent.ask` checks `story_request` right before the Phase 9
`investigation_request` check (both are tried before the generic `PARSED`
`StructuredQuery` path) and routes it to `story.planner.answer_story_request` —
`Route.DETERMINISTIC`, zero AI calls. The AI-assisted route exposes the exact same
function through one tool, `story` (`ai/story_tools.py`) — one engine behind both
routes, matching Phase 9's "investigate" tool design exactly. See `ANALYTICS_SPEC.md`
"Phase 10" for the evidence/claim/dimension contract this produces and
`AI_BOUNDARIES.md` "Phase 10" for the no-forced-winner/transparent-weighting/
no-fake-precision rules both routes are bound by.

Player-name text (from either route) is resolved through the same `query_engine.
resolution.resolve_player` every other module uses — never a second resolver.
Ambiguity (ambiguous or unresolvable player) raises `story.planner.StoryError` with
the real candidate list where applicable, surfaced to the user exactly like a Phase 5
`AMBIGUOUS_*`/Phase 9 `InvestigationError`.


## Phase 13: Universal Search + Cricket Detective (`ipl_intelligence.search`)

```
question --> parser.detect_unsupported / parser.parse (deterministic) --+
         \-> ai_parser (optional, OpenAI by default) ------------------+--> validator.validate_query --> executor --> SearchResponse
follow-up -> parser.parse_refinement(previous CricketQuery) ------------+       (the SAME gate for both)
```

**The AST** (`search/model.py`, `CricketQuery`): `target` (match, innings,
team_innings, player_innings, batter, bowler, matchup, partnership), `role`
(batting/bowling), `conditions` (each `field` / `op` (= != > >= < <= between in) /
`value` / optional `checkpoint`), one `logic` (and/or), scope filters (`player`,
`batter`, `bowler`, `team`, `opponent_team`, `venue`, `season`, `phase`, `date_from`,
`date_to`, `innings`), Detective fields (`pattern`, `pattern_thresholds`,
`min_pattern_strength`), `sort` and `limit` (<= 100). A `Checkpoint` sets exactly one
of `after_balls` (a batter's balls faced), `after_over` / `at_over` (0-indexed), or
`before_score` (wickets only).

**Supported conditions**: `search/registry.py` is the single source of truth (served at
`GET /api/search/capabilities`): target_runs, runs, wickets, result, chase_successful,
required_run_rate, runs_required (checkpoint required), balls_faced, strike_rate,
economy, legal_balls, runs_conceded, average, fours, sixes, hundreds, fifties, innings,
matches, dismissals, balls -- each with its allowed targets, operators, value type and
role. Which scope filters each target honors is `validator.FILTER_SUPPORT`; anything
else is rejected, never silently ignored.

**Deterministic parser** (`search/parser.py`): a small compositional grammar, not a
sentence list. It strips a leading command, extracts slots anywhere in the question
(Detective phrase; dates -- "after 2020" = from 2021-01-01, "since 2020" = from
2020-01-01, "in 2020" = that season; phase; chasing / batting first; "against X"; team
vocabulary; "at <venue>"; "innings by <player>"; "top N"; "sorted by X"), finds the
target noun (which can imply conditions: "successful 180+ chases", "centuries",
"five-wicket hauls", "century partnerships"), then parses every remaining clause with
one comparison grammar ("economy below 8", "at least 100 runs", "took 5+ wickets", "4
wickets fell before 50", "needed 50+ off the last 4 overs", "was below 100 strike rate
after 20 balls ... finished above 150", "and won"). A bare count means "at least"
("took 5 wickets"); "40 off 15 balls" means at most 15 balls. **If any meaningful word
is unexplained, it declines** rather than guessing. Named-but-unsupported concepts
(bowling style, handedness, shot/pitch location, delivery types, win probability,
subjective judgments, player roles, fielding, toss/weather) are rejected with the
reason and never sent to the AI.

**Follow-ups** (`parse_refinement`): "Only after 2020", "Only RCB", "Where 3 wickets
fell before 50", "in 2019", "top 5", "sorted by target", "remove the team filter", "all
seasons" modify the previous structured query. A date replaces a season and vice versa;
a condition on an already-constrained field + checkpoint replaces it; others are added.
`/api/ask` keeps the last search per session and clears it as soon as any other kind of
question is answered.

**AI-assisted parser** (`search/ai_parser.py`): consulted ONLY when deterministic
parsing fails, a provider is configured (OpenAI by default), and the caller allows it
(`use_ai`). ONE tool call whose schema IS the `CricketQuery` JSON schema -- the model
can't return SQL, and its output goes through the same validator. A provider failure is
a structured `ai_parser_unavailable` error naming a secret-free reason (e.g.
"RateLimitError (insufficient_quota)"). `/api/ask`'s search routing never uses the AI
parser.

**Safety model**: no SQL is ever built from a field or a value. Fields are registry
names read through hardcoded getters; the only SQL is fixed text with bound parameters
(season, dates, venue, team-id lists). Entity text is resolved through the Phase 5
resolvers (ambiguous is an error, never a guess). Bounded work: <= 8 conditions, <= 4
checkpoints, limit <= 100, a `required_run_rate` condition rebuilds at most 400
candidate matches (`executor.MAX_RRR_SCAN`), entity text <= 100 chars, questions <= 500
chars.

**Scope semantics**: a match-level search evaluates all conditions on ONE innings; a
match qualifies if any innings passes them all. `team` scopes to that team's batting
innings (for Detective: the side the pattern happened to; close finishes: "played in").
"RCB"-style abbreviations covering one documented franchise rename match both names
for row-level searches only.

**API** (`api/routers/search.py`): `POST /api/search` and `POST /api/detective` take
`{"question": ...}` or `{"query": CricketQuery}` (+ `use_ai`); `/api/detective` reports
a non-pattern question as an error. `GET /api/search/capabilities` (conditions, patterns
with thresholds, example searches) and `GET /api/detective/patterns`. `SearchResponse`:
`query` (normalized AST), `interpretation` (one human line per condition/filter,
resolved entities, applied minimum sample, `source` = deterministic | ai_assisted),
`result_count`, `total_count` (before `limit`; a `truncated` warning when they differ),
`items` (label, `summary`, `why_matched`, `timeline`, `result`, metrics,
`navigation_target`, `pattern_strength`), `evidence` (`investigation.models.EvidenceItem`),
`visualizations` (keyed `"<evidence_id>:<spec_type>"`, referenced by each evidence
item's `visualization_ref`), `warnings`, `errors`.

**Visualizations prove results**: Detective items get the chart named by the pattern
(score progression for collapses/recovery/acceleration/low-scoring wins, chase pressure
for comeback/spike/close finish, partnerships for a rescue) for the top 3 results, with
the evidence interval drawn as a band in that chart's own x-units (legal balls on the
score chart, overs on the chase chart) -- the same numbers as `highlight_range`. Match
searches chart the top result (checkpoint markers on the score chart; chase pressure for
chase conditions), batter checkpoint searches get a batter-progression chart, aggregate
searches a threshold bar chart.

**Limitations**: one logic operator per query (no nested and/or); "off the last N
overs" assumes a 20-over chase; checkpoints are over-end or ball-count granular;
fielding, roles, bowling style and ball/shot location aren't searchable (not in the
data); the cold whole-dataset Detective build takes 6-14 s once per process (the API
warms it at startup); phrasings outside the grammar need the AI parser.

## Query understanding and clarification (`ipl_intelligence.understanding`)

```
question -> Phase 6 parse -- confident? ------------------------------> execute (unchanged)
                          \- not confident -> Universal Search claims it? -> search (unchanged)
                                           \-> understanding.understand:
                                                 analyze   (lexicon terms, seasons, player/team/venue
                                                            mentions via the Phase 5 resolvers,
                                                            pronoun -> previous player)
                                                 frames    (grounded readings: a StructuredQuery /
                                                            StoryRequest of an existing shape +
                                                            a canonical question)
                                                 confidence
               HIGH   -> execute the frame (nothing extra shown)
               MEDIUM -> execute the frame + interpretation ("I interpreted your question as ...",
                         assumptions, Yes / Not quite -> alternatives)
               LOW    -> route "clarify": 2-3 "Did you mean" options, nothing executed
               UNCLEAR-> explain what's missing / not in the data; with a usable AI provider and
                         nothing hard-unavailable, the AI route gets the question + retrieved context
```

**Only where the fixed-phrase parser isn't confident.** Every question it recognizes
with a real rule keeps its exact behavior; understanding runs after Universal Search
has had its turn. Two additions touch confident parses: an ambiguous player name (see
below) and a confident parse whose entity text doesn't exist ("rohit fare" from "how
does rohit fare against narine") -- that one is handed to understanding instead of
ending in "not found".

**Retrieval, not a vector store.** The context layer is the dataset's own identity
tables (through `resolve_player` / `resolve_team` / `resolve_venue` -- never a second
resolver, CLAUDE.md rule 13), the `analytics.phases` boundaries, the leaderboard
metric sets, and a hand-authored lexicon (`understanding/lexicon.py`): phase wording
("end overs", "last few overs", "first six overs"), metric wording ("maximums",
"tons", "scalps", "run getters", "runs per over", "most expensive"), role nouns,
ranking words, comparison / matchup / dismissal / career-story / peak cues, and data
the dataset can't provide (ball speed, line and length, shot direction, bowling
style, batting hand, auction, biography, weather, captaincy) or doesn't compute yet
(fielding, toss, player of the match). Unit tests pin that every lexicon metric and
phase is one the engine computes. No SQL is built from the question.

**Grounded readings.** One player -> stats (or matchup discovery for "dismissed /
troubled / got out to", career story for "career / journey / peak / prime"); two
players -> comparison or head-to-head (by cue); player + team / venue -> player vs
team / at venue; no entity + a ranking word -> leaderboard. The ranking direction
follows the wording per metric ("best economy" ascending, "most expensive" economy
descending, "fewest" / "most" literal) and is left unset when it equals the metric's
default. A named player's stat type is: an explicit role word, else the metric's
discipline, else the player's **primary role** (below), else batting.

**Confidence.**
- HIGH: every content word explained by an exact mapping, no default or choice made.
- MEDIUM: one reading, but it needed an approximation (a non-exact lexicon term), a
  data-based choice (primary role, which "Kohli"), a pronoun, or it left out exactly
  one unexplained word -- each stated in `assumptions`.
- LOW: two or more readings fit equally (a role with no metric: "best batters"; an
  ambiguous metric word: "boundaries"; two players with no cue; a name no candidate
  dominates; a second name that couldn't be matched; two or more unexplained words).
- UNCLEAR: no grounded reading -- `needed` says what to add; `unavailable` says why the
  data can't answer (an unknown season, team results, a missing dimension).
A question hinging on missing data is never executed as some other question and never
handed to an AI provider; the nearest grounded readings are offered instead.

**Canonical questions round-trip.** Every executed reading and every option carries a
canonical question that the pipeline itself understands with HIGH confidence and the
same query (tests/golden/test_understanding_reference.py), so choosing an option just
asks that question again through parse -> AST -> validation -> execution.

**Routing signals from the data (never shown as statistics).** `entities.player_facts`
(one cached aggregate over the rules-derived `deliveries_resolved` columns, Super Overs
excluded): matches in which a player batted (striker or non-striker) or bowled, balls
faced, legal balls bowled.
- *Primary role*: bowling if legal balls bowled >= 2x balls faced, batting if the
  reverse, otherwise none (both disciplines).
- *Dominant candidate* for an ambiguous name: >= 20 matches and >= 3x every other
  candidate's; otherwise the user chooses. Candidates sharing a display name (the
  "Harmeet Singh" case) are never told apart by name -- the pipeline's own ambiguity
  answer stands.

**AI route.** When a provider is usable, a question with words the lexicon couldn't
place (or with no grounded reading at all) goes to the AI route with the retrieved
context appended (dataset names for the mentioned entities, mapped terms, candidate
readings, unavailable dimensions -- names and definitions only). The AI can still only
call the validated tools. Never for missing data, an invalid season, team results, or
an intent the parser flagged ambiguous.

**Response contract.** `AgentResponse.interpretation` / `AskResponse.interpretation`:
`confidence`, `interpreted_as`, `canonical_question`, `assumptions`, `options`
(`question` + `label`), `unavailable`, `needed`. New route `clarify` (nothing
executed). The Ask page renders MEDIUM as a note under the answer with Yes / Not quite,
and `clarify` as option cards (`InterpretationPanel.jsx`).
