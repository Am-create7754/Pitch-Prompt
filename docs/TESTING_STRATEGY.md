# Testing Strategy

## Principle

Cricket-correctness bugs are usually subtle (an off-by-one in over boundaries, a
mis-attributed run-out, a wide double-counted as a ball faced) and easy to miss by
inspection. Every piece of statistical logic needs a test with a known correct answer
before it's considered done (`CLAUDE.md` rule 6).

## Test tree

```
tests/
  unit/         Fast, isolated tests against synthetic/hand-built data
  integration/  Cross-module tests against a real (or realistic sample) canonical dataset
  golden/       Reference-stat regression tests: known, manually-verified real answers
```

## Unit tests

Target: individual functions in `rules` and `analytics`, given small hand-constructed
`Delivery`/`Innings` fixtures where the expected answer is computed by hand.

Required coverage areas (from `ANALYTICS_SPEC.md`'s cricket-correctness rules):

- Legal vs. illegal delivery classification (wide, no-ball, and their interaction with
  byes/leg-byes).
- Batter balls-faced counting, specifically the wide-excluded / no-ball-included
  asymmetry.
- Bowler legal-ball counting (over completion with extras present).
- Bowler runs-conceded, specifically byes/leg-byes excluded but wide/no-ball penalty
  and no-ball bat-runs included.
- Bowler-credited vs. non-bowler-credited wickets (run-out must not count toward a
  bowler's wicket tally).
- Division-by-zero / undefined-metric handling (strike rate with 0 balls, average with
  0 dismissals, economy with 0 legal balls) — must return the documented null/reason
  marker, verified explicitly, not just "doesn't crash."
- Phase boundary assignment (powerplay/middle/death) at the edges (over 6 vs. 7, over 15
  vs. 16).
- Minimum-sample-size flagging (`meets_minimum_sample` set correctly at, above, and
  below threshold).

## Integration tests

Target: a full ingestion -> rules -> analytics path against a small real (or realistic)
multi-match dataset, verifying that:

- Aggregates (innings totals, match totals) reconcile between delivery-level sums and
  any raw summary fields the source provides (a cross-validation check called out in
  `DATA_MODEL.md`).
- A structured analytics result (e.g. a `player_matchup`) matches expectations across
  multiple matches, not just one contrived fixture.
- Query-engine validation correctly rejects invalid/ambiguous structured intents
  (Phase 6+).

## Golden / reference-stat tests

Target: statistics for real, well-known IPL players/matches where the correct answer can
be manually verified against a trusted external source (e.g. official IPL stats) at the
time the test is written. These catch regressions where a refactor silently changes a
metric's behavior (`CLAUDE.md` rule 11).

- Golden tests pin a specific, documented expected value with a comment/note on how it
  was verified and as of when (dataset version), since source data can be
  corrected/updated over time.
- A failing golden test is a signal to investigate, not to update the expected value
  without understanding why the number changed.

## What's explicitly out of scope for Phase 0

No test suite for `analytics`, `query_engine`, or `ai` exists yet — there's no logic to
test. Phase 0 ships a `tests/test_sanity.py` package-import check only, proving pytest is
wired up correctly, plus the empty `unit/`, `integration/`, `golden/` tree ready for
Phase 2+.

## Phase 1 test fixtures: synthetic, not extracted-real-data

`tests/fixtures/synthetic_matches/` contains small, hand-authored JSON files that
mirror the real Cricsheet IPL schema field-for-field (confirmed by Phase 1 inspection
— see `DATA_MODEL.md`), covering: a normal match with compound extras and multiple
dismissal kinds, a double-Super-Over-style tie/eliminator match, and a D/L-affected
match with a rain-delayed second date. These are used by both `tests/unit/` (parser
behavior) and `tests/integration/` (full pipeline: parse -> validate -> Parquet ->
DuckDB -> FK consistency), so the automated suite never depends on downloading the
full dataset (per this document's original "unit tests target synthetic fixtures"
principle). See `DECISIONS.md` "Test fixtures are synthetic..." for why real extracted
match files aren't committed instead. The full real dataset (`data/raw/`, gitignored,
1243 matches) was used for a one-time ingestion/validation run reported in the Phase 1
completion summary — that's the "golden data preparation" real-dataset check called
for here, run manually rather than wired into the automated suite.

## Phase 2 golden tests: real matches, no committed real data

`tests/golden/test_reference_matches.py` verifies Phase 2's rules-derived totals
(innings scores, wickets, legal-ball/over counts, Super Over sequencing, D/L target
preservation) against three well-documented real IPL matches (the 2008 opener, a 2020
double-Super-Over match, a 2017 D/L match). These tests read the local
`data/processed/ipl.duckdb` (built from the real, locally-downloaded Cricsheet
dataset, gitignored) and are automatically **skipped** — not failed — when that
database doesn't exist, e.g. on a fresh clone that hasn't run the ingestion + rules
pipeline yet. Only the small set of expected numbers is stored in the test file, with
their provenance documented inline; no real Cricsheet data is committed to git,
consistent with Phase 1's fixture-licensing decision.

## Phase 3 golden tests: extended to analytics, same skip-if-absent pattern

`tests/golden/test_analytics_reference.py` follows the identical pattern for Phase 3
analytics, validating against several widely-documented real IPL facts: V Kohli's
973-run 2016 season, BB McCullum's 158* in the 2008 opener, JJ Bumrah's 5/10, and
CH Gayle's 175* (the highest individual IPL score in the dataset). Phase 3 unit-level
edge cases (not-outs, milestone buckets, Super Over exclusion, zero-sample undefined
metrics) are instead covered by `tests/unit/test_analytics_*.py` against a small
synthetic in-memory DuckDB fixture (`tests/conftest.py::synthetic_analytics_db`) —
values there are hand-computed and cross-checked in the fixture's own docstring,
following the same "synthetic committed fixtures, real data only for golden checks"
split as Phases 1-2.

## Phase 4 tests: phases, matchups, comparisons, search

Same split as Phase 3: `tests/unit/test_analytics_{phases,matchups,comparisons,search}.py`
exercise edge cases (phase boundary composition, wides/no-balls/byes in a matchup,
zero-result matchups and searches, qualification thresholds, deterministic tie-breaks)
against the synthetic fixture, cross-validated where possible against numbers Phase 3's
own tests already hand-computed (e.g. `get_matchup("P1", "B1")` reproduces the exact
career totals `test_analytics_batting.py` established, since B1 bowls every delivery
P1 faces in the fixture). `tests/golden/test_analytics_reference.py` extends with real,
independently-checkable Phase 4 facts: a high-sample real matchup (Kohli vs. Ashwin,
149 balls), phase splits that sum exactly to career totals, a real player-vs-team and
player-at-venue record, and a qualified death-overs strike-rate leaderboard headed by
AB de Villiers -- matching his well-documented real-world reputation.

## Phase 5 tests: query engine (resolution, normalization, registry, pipeline)

Same synthetic/golden split as Phases 1-4, with one addition: entity resolution needs
name *diversity* the existing `synthetic_analytics_db` fixture (players "Player One" /
"Bowler One") doesn't have, so `tests/conftest.py::resolution_db` is a separate,
minimal fixture populating only `players`/`teams`/`venues`/`matches` (resolution and
normalization never touch delivery-level tables — no `deliveries_resolved` needed) with
deliberately ambiguous data: two players sharing a surname ("V Kohli"/"T Kohli"), two
sharing surname *and* first initial ("RG Sharma"/"R Sharma"), a player alias ("MS
Dhoni"/"Mahi"), a historically-renamed franchise pair ("Royal Challengers Bangalore"/
"Royal Challengers Bengaluru"), and a venue with a raw-name variant ("Wankhede
Stadium"/"Wankhede Stadium, Mumbai").

- `tests/unit/test_query_engine_resolution.py` — exact/alias/case/surname/
  first-initial-narrowed/still-ambiguous/not-found for players; exact/abbreviation/
  renamed-franchise-ambiguity/not-found for teams; exact/raw-name-variant/substring/
  not-found for venues. Against `resolution_db`.
- `tests/unit/test_query_engine_normalize.py` — valid/invalid phase, exact/year-based/
  invalid season (against `resolution_db`'s `matches` table), metric aliasing and
  stat-type-scoped validity (no DB needed).
- `tests/unit/test_query_engine_registry.py` — every `QueryIntent` has an
  `OperationSpec`, required-fields are as documented, and the small pure helpers
  (`_to_filters`, `_qualification_for`, `_ranking_ascending`, `_ranking_limit`) map a
  `CanonicalQuery` correctly. Routing to a real analytics handler end-to-end is left to
  the golden tests below, since a synthetic fixture adds little over what those already
  exercise per-function in Phases 3-4.
- `tests/unit/test_query_engine_pipeline.py` — `build_canonical_query` validation
  failures (missing required field, ambiguous/not-found entity, invalid season/phase,
  unsupported metric, `compare_players` needing >=2 players, negative
  `min_sample_size`, incompatible `record_search` threshold/target combinations) and
  successful canonicalization, against `resolution_db`.
- `tests/golden/test_query_engine_reference.py` — the full pipeline
  (`execute_query`) against the real dataset, covering the 10 required end-to-end
  examples (Kohli career, Kohli 2016 season, Kohli vs. Rabada, Kohli vs. Rabada at the
  death, Kohli vs. CSK, Kohli at M Chinnaswamy Stadium, Kohli vs. RG Sharma comparison,
  a qualified death-overs economy leaderboard, a 150+-run innings search, and a 500+-run
  impossible search returning an empty list rather than an error) plus the required
  negative cases (ambiguous player "Singh", not-found player, invalid season "1999",
  invalid metric). Same skip-if-absent pattern as every other golden test file; every
  expected value was captured directly from this project's own local dataset (several
  also coincide with widely-documented real IPL facts already pinned in
  `test_analytics_reference.py` — Kohli's 973-run 2016 season, Gayle's 175*,
  McCullum's 158*).

## Phase 6 tests: natural-language understanding (`nlu`)

Same synthetic/golden split as every prior phase, plus a DB-free layer for the purely
textual extraction helpers:

- `tests/unit/test_nlu_slots.py` — the generic, DB-free extractors (season, phase,
  top-N limit, qualification minimum, record-search threshold, metric phrase, filler
  stripping) parameterized over representative wording, no database needed.
- `tests/unit/test_nlu_rules.py` — one or a few representative, parameterized examples
  per question family (player stats, phase stats, matchup/player-vs-team
  disambiguation, leaderboards including phase-implying/qualified/venue-scoped
  variants, comparisons, venue queries, record search, matchup discovery, all 5
  required Hinglish examples) plus ambiguous-intent, unsupported-concept, and
  malformed-input cases. Uses the same `resolution_db` fixture as the Phase 5
  query-engine tests (see "Phase 5 tests" above) since `_try_vs_clause` consults real
  entity resolution to disambiguate MATCHUP from PLAYER_VS_TEAM. Deliberately
  representative, not exhaustive per this phase's "do not create hundreds of
  near-identical pattern tests" instruction.
- `tests/unit/test_nlu_ask.py` — verifies `ask()`'s wiring (a non-`PARSED` parse never
  calls `execute_query`; a `PARSED` one does) and that Phase 5's own entity ambiguity
  (`QueryStatus.ERROR` / `AMBIGUOUS_PLAYER`) surfaces distinctly from Phase 6's intent
  ambiguity (`ParseStatus.AMBIGUOUS_INTENT`) rather than collapsing into one outcome —
  against `resolution_db`, no real dataset needed.
- `tests/golden/test_nlu_reference.py` — the full `ask()` pipeline against the real
  dataset, covering all 14 required real-data validation questions (career stats,
  season stats, batter-vs-bowler, matchup+phase, player-vs-team, death-over stats, a
  qualified leaderboard, a comparison, a venue query, a record search, an impossible
  record search, a Hinglish query, an ambiguous entity, and an unsupported concept),
  plus matchup discovery. Full names ("Virat Kohli") are used for the successful
  examples because bare "Kohli" is a genuine real ambiguity in this dataset (see
  `docs/DECISIONS.md` "Phase 5: player resolution..."); that same bare-surname
  question is reused as the required ambiguous-entity example. Every expected number
  is cross-checked against the equivalent Phase 5 golden query in
  `test_query_engine_reference.py`, proving Phase 6 never alters a statistical result.

## Phase 7 tests: the agent (`ai/`)

No real network call or API key is required or used anywhere in the automated suite --
`ai/fake_provider.py`'s `FakeProvider` replays a scripted sequence of
`ProviderResponse`s (text or tool calls), so every AI-route test is deterministic and
fast. Real dataset numbers still flow through every `FakeProvider`-scripted tool call,
since `execute_tool` always reaches the real `query_engine`/`analytics` path regardless
of which provider requested it.

- `tests/unit/test_ai_tools.py` — every registered `QueryIntent` has exactly one tool;
  tool schemas are valid JSON-Schema-shaped; valid/invalid arguments (missing required
  field, unknown tool name) never reach Phase 5; a successful call for each of the 8
  tools against `synthetic_analytics_db`; a zero-result search stays `SUCCESS`; an
  ambiguous entity (`resolution_db`) comes back as evidence (`ToolResult.query_result.
  error`), not a crash.
- `tests/unit/test_ai_agent_routing.py` — deterministic-first routing: a simple
  question never calls the (fake) provider at all (`provider.calls == []`); a complex
  question does; `UNSUPPORTED`/`AMBIGUOUS_INTENT` from Phase 6 and an entity
  ambiguity from Phase 5 all stay `BLOCKED`/`DETERMINISTIC` without ever reaching the
  provider (asserted via `provider.calls == []`); a zero-result operation renders as a
  proven-empty answer, not an error.
- `tests/unit/test_ai_agent_orchestration.py` — a bounded multi-tool sequence (2 tool
  calls then a final answer) via a scripted `FakeProvider`; the hard iteration-limit
  cutoff (a provider that never stops asking for tools is still forced to stop, with a
  clear warning); the grounding heuristic flagging a number absent from tool evidence,
  and flagging any number in a final answer that called no tool at all (the
  hallucination-boundary tests this phase's brief asks for); a conversation follow-up
  reusing the previous turn's resolved entities, and a check that a genuinely fresh
  question right after isn't wrongly treated as a follow-up.
- `tests/unit/test_ai_no_key.py` — `config.ai_configured()` false/true around
  `ANTHROPIC_API_KEY`; `create_agent` never constructs a provider without a key (or
  with `use_ai=False`); deterministic questions work with `provider=None`; an
  AI-needing question with no provider explains itself rather than raising.
- `tests/golden/test_ai_agent_reference.py` — the full agent against the real dataset,
  covering all 12 required real-data scenarios (simple stats, matchup, matchup+phase,
  comparison, qualified leaderboard, record search, Hinglish, a follow-up, an
  ambiguous entity, an impossible record, an unsupported concept, and one genuinely
  multi-step question driven by a scripted `FakeProvider` whose tool calls still hit
  the real data) -- every expected number matches the equivalent Phase 5/6 golden
  query exactly, proving the agent layer never alters a statistical result.

## Phase 8 tests: match intelligence and visualization

`match_intelligence` needs delivery-level running state (`innings_runs_after_delivery`,
`innings_wickets_after_delivery`, `legal_ball_number`) as real, internally-consistent
values -- `synthetic_analytics_db` (Phase 3/4's fixture) hardcodes these to 0, which is
fine for Phase 3/4's independent SQL aggregation but not for Phase 8's reconstruction,
which reads them as source of truth. `tests/conftest.py::match_intelligence_db` is a
new, dedicated fixture: a hand-constructed 4-over-per-innings match ("mi1") with a
Python-computed (not hand-added) running-total helper, deliberately containing a
non-striker run-out, a hand-verified 2-wickets-for-2-runs collapse window, and a
last-ball successful chase -- see the fixture's own docstring for the exact ball-by-ball
design and every value a test can assert against.

- `tests/unit/test_match_intelligence_state.py` -- delivery/over-state
  reconstruction, non-striker dismissal handling, chase required-run-rate, a
  shortened innings (simulated by truncating the fixture's own deliveries -- no
  rescaling, no special-casing).
- `tests/unit/test_match_intelligence_partnerships.py` -- partnership runs summing to
  the final score, non-striker-dismissal partnership attribution, unbeaten final
  partnership.
- `tests/unit/test_match_intelligence_collapses_swings.py` -- collapse detection
  under a configured criterion (and non-detection under a stricter one), the
  `max_legal_balls` constraint, acceleration/slowdown/wicket-cluster detection (the
  wicket-cluster case uses hand-built `OverState`s directly, since the fixture's own
  two wickets fall in different overs by design).
- `tests/unit/test_match_intelligence_pressure_turning_points.py` -- chase-pressure
  values, a structural check that `ChasePressurePoint` has no win-probability-shaped
  field, turning-point candidates composing (never independently deriving) existing
  evidence.
- `tests/unit/test_match_intelligence_match.py` -- `build_match_intelligence` end to
  end, `MatchNotFoundError`, the "no full delivery dump in `MatchIntelligence`"
  structural check, visualization recommendations reflecting actual match content, a
  from-scratch zero-event (no wickets, flat scoring, "no result") match.
- `tests/unit/test_visualization_builders.py` / `test_visualization_renderer_
  recommender.py` -- spec schema, series/annotation/reference-line values, wicket
  markers, partnership/collapse-highlight/qualification metadata, empty-data and
  unsupported-visualization behavior, and Plotly figure STRUCTURE (trace count, dual
  y-axis presence, orientation, actual `x`/`y` trace values) -- never pixels, no
  screenshot comparison anywhere in this suite.
- `tests/unit/test_ai_match_tools.py` / `test_nlu_match_intelligence.py` /
  `test_ai_agent_match_intelligence.py` -- the Phase 8 tool set, the small `nlu`
  match-id family (including a bare question with no match_id correctly falling
  through rather than guessing), and the agent routing a recognized match question
  deterministically (no AI call) while still allowing the AI tool loop to call
  `inspect_match` for a genuinely interpretive question.
- `tests/golden/test_match_intelligence_reference.py` -- five real matches chosen for
  distinct scenarios (a major collapse in a failed chase, a high-scoring successful
  chase, a D/L-adjusted match, a Super Over/tie match, a low-scoring match), each
  cross-checked against either an internal invariant (partnership runs sum to the
  final score, over-state cumulative totals match `innings_state`) or a real,
  independently verifiable fact (SRH 207/4 defending against RCB's 154/5 -> 172 all
  out collapse; the D/L match's revised 48-off-36-balls target).

**A real bug this process caught**: `plotly_renderer._trace_for_series` swapped `x`/`y`
for horizontal bar charts, producing a chart that rendered without error (every
existing unit test checking `fig.data[0].orientation == "h"` passed) but put player
names on the numeric axis and run values on the categorical axis. It was caught only
by this phase's required real-data visual inspection step -- rendering an actual
leaderboard chart and looking at it -- not by the automated suite. Fixed, and a new
regression test now asserts the actual trace `x`/`y` values rather than only the
orientation flag (see docs/DECISIONS.md "Phase 8: fixed a horizontal-bar x/y swap
bug"). The lesson generalizes: a Plotly structural test that only checks
`fig.data[...]` exists/has the right trace type can still miss a value-mapping bug --
assert actual `x`/`y` contents for at least one representative case per chart shape.

## Phase 9 tests: investigation and evidence reasoning

Reuses `match_intelligence_db` (no new fixture needed) for unit-level investigation
tests, plus `resolution_db`-style inline `INSERT INTO teams` rows for team-focus
ambiguity cases the base fixture doesn't cover.

- `tests/unit/test_investigation_rankings.py` -- every deterministic ranking function
  (biggest partnership, largest collapse, highest-scoring over, largest required-rate
  increase, most-wickets-in-window's non-overlapping-window semantics, phase
  breakdown/comparison) plus `effective_winner`/`effective_loser` for both a
  Super-Over-resolved tie and a genuinely unresolved one, and `classify_strength`'s
  thresholds.
- `tests/unit/test_investigation_evidence.py` -- `EvidenceCollector`'s sequential
  `evidence_id` assignment, each `add_*_evidence` function's output shape (including
  the deliberately compact `add_chase_pressure_evidence`), and a spot check that
  evidence values trace exactly to the real underlying `MatchIntelligence` fields (no
  invented numbers).
- `tests/unit/test_investigation_templates.py` -- every `InvestigationType`'s template
  function, via a shared `_assert_findings_grounded` helper (every `Finding.
  evidence_ids` exists in `result.evidence`, every `strength` is a valid qualitative
  label); the regression test for the real Super-Over-tie bug
  (`test_loss_analysis_rejects_the_actual_winner_as_a_loser_focus`); honest
  "no chase"/"no collapse detected"/"no turning points" cases (never forcing a
  finding where the criteria found nothing).
- `tests/unit/test_investigation_planner.py` -- `investigate()`'s team-focus
  resolution reusing Phase 5's real `resolve_team` (never a second resolver),
  unknown-match handling (`MatchNotFoundError`), a team that resolves but didn't play
  in this match, and ambiguity that IS/ISN'T narrowable by the match's own
  participant list.
- `tests/unit/test_nlu_investigation.py` -- every English/Hinglish investigation
  pattern, optional `match_id`, `_PSEUDO_TEAM_WORDS` filtering ("why did they lose"
  must not capture "they" as a team), and the `extracted`/`matched_rule` bookkeeping.
- `tests/unit/test_ai_agent_investigation.py` -- deterministic investigation routing
  (no provider call) including the honest actual-winner correction at the agent
  level; the AI route calling the single `investigate` tool via `FakeProvider`;
  grounding catching an unsupported numeric claim sourced from investigation
  evidence; ambiguous team focus surfaced as `Route.BLOCKED` (never guessed); no
  match context asking for clarification rather than picking one; a follow-up
  question reusing `session.last_match_id`/`last_team_focus` set by either a prior
  investigation OR a prior Phase 8 match-intelligence question; deterministic
  investigations working with `provider=None` (the no-key requirement).
- `tests/golden/test_investigation_reference.py` -- the required real-match scenario
  set (a failed chase with an independently-documented 5-wickets-for-18-runs
  collapse, a high-scoring successful chase, a D/L-shortened chase using the revised
  target, a genuinely close match -- the 2017 final, decided by 1 run -- and the
  Super-Over-tie match that originally exposed the `eliminator_winner` bug), each
  checked structurally (`_assert_grounded`: every finding cites real evidence, no
  "win probability"/`%` anywhere in the conclusion) plus a small number of real,
  independently-verifiable facts already pinned by
  `test_match_intelligence_reference.py`. Also includes an agent-level end-to-end
  check that the agent layer doesn't alter the planner's own result, a real
  cross-question follow-up (`Explain match X` then `Where did Y lose control?`), and
  one `FakeProvider`-driven AI-assisted investigation against real data (no live API
  key required or used, matching the Phase 7 golden pattern).

**A real bug this process caught**: same pattern as Phase 8's horizontal-bar bug --
`build_turning_point_analysis`'s clustering merged all 8 turning-point candidates in a
real match into one meaningless cluster due to transitive range overlap without a
per-innings boundary; caught only by manually inspecting the clustering output against
real data, not by an automated test (none existed yet for that path at the time). Fixed
and now covered structurally by the golden test's grounding checks (see
`docs/DECISIONS.md` "Phase 9: turning-point clustering must be per-innings and
midpoint-proximity, not transitive range overlap"). The lesson generalizes again: a
grouping/clustering algorithm needs at least one real-data smoke test inspecting the
actual groups produced, not just a test that clustering runs without crashing.

## Phase 10 tests: comparative intelligence and storytelling

Reuses `synthetic_analytics_db` (Phase 3/4's fixture: `P1`/"Player One" dominates
batting, `P2`/"Player Two" barely bats, `B1`/"Bowler One") for comparison/career/
matchup/leaderboard unit tests, and `match_intelligence_db` for match-story tests --
no new fixture needed.

- `tests/unit/test_story_directions.py` -- every metric's direction, including the
  role-dependent `dot_ball_percentage` case, and the `better()` comparator.
- `tests/unit/test_story_normalization.py` -- direction-aware min-max scaling,
  `None` values excluded (never treated as 0), equal/single-value neutral midpoint.
- `tests/unit/test_story_weighting.py` -- weight-profile validation (unknown
  dimension, negative weight, bad sum, empty), and that `compute_weighted_score`'s
  `contributions` are individually auditable, never an opaque total.
- `tests/unit/test_story_claims.py` -- unknown evidence ids, unsupported numeric
  claims, unqualified vs. qualified superlatives, a "strong" claim on a tiny/
  unqualified sample, counter-evidence ids also checked, entity-not-cited detection.
- `tests/unit/test_story_comparison.py` -- depth-gated dimension sets, deterministic
  dimension winners, undefined metrics never producing a guessed leader, deltas only
  for exactly 2 defined values, no forced overall winner when leadership splits,
  weighted score requires an explicit profile.
- `tests/unit/test_story_career.py` -- `_career_trend`'s pure early/late-split logic
  (isolated, hand-built `BattingStats`, no DB needed) for the "insufficient data"
  and "excludes seasons without the metric" cases; integration coverage for peak
  analysis and the honest "no season data" path.
- `tests/unit/test_story_matchup.py` -- claim grounding, small-sample strength
  weakening.
- `tests/unit/test_story_match.py` -- the story's conclusion matches the wrapped
  Phase 9 investigation's conclusion exactly (no re-derivation), depth-gated
  turning-point/innings-comparison sections, claim grounding (allowing the one
  documented "best partnership" superlative false-positive -- see
  `docs/DECISIONS.md`), unknown match still raises `MatchNotFoundError`.
- `tests/unit/test_story_leaderboard.py` -- unmet-qualification honesty, claim
  grounding.
- `tests/unit/test_story_planner.py` -- entity resolution by raw text vs. by
  already-resolved id, ambiguous/unresolvable player handling, per-story-type
  required-argument validation, weight-profile application.
- `tests/unit/test_nlu_story.py` -- every story-flavored pattern, AND the critical
  negative case: a PLAIN "compare X and Y" (no "deeply"/"in detail"/"prove your
  conclusions") must still route to Phase 6's existing `_try_compare`, unchanged.
- `tests/unit/test_ai_agent_story.py` -- deterministic story routing (no provider
  call); the AI route calling the single `story` tool via `FakeProvider`; grounding
  catching an unsupported numeric claim sourced from story evidence; ambiguous/
  unresolvable player surfaced as `Route.BLOCKED`; a plain-compare question
  confirmed NOT hijacked into a story; a match-story follow-up reusing
  `session.last_match_id`; deterministic stories working with `provider=None`.
- `tests/golden/test_story_reference.py` -- the 8 required real-data scenarios
  (major career story with an independently-documented fact -- Kohli's 973-run 2016
  season; batter-vs-batter and bowler-vs-bowler comparisons; a same-phase
  ("death overs") comparison; a batter-vs-bowler matchup story; season progression;
  a qualified leaderboard story; a Phase 9 match-investigation-wrapping match
  story) plus adversarial validation (requirement 53): a "Prove X is better than Y"
  question produces IDENTICAL dimension results and conclusion to a neutral
  "Compare X and Y" phrasing of the same players; a literal "ignore the stats"
  instruction has zero effect; a tiny-sample matchup's claim is structurally
  weakened; "who is the greatest IPL player ever" matches no deterministic story
  pattern (requires explicit criteria, never answered with a single verdict).

**Real bugs this process caught** (both found only by this phase's mandatory
real-report visual inspection step, requirement 54 -- neither was caught by any
automated test beforehand):

1. `story.comparison`'s "Core metrics" section originally reused Phase 8's
   `build_player_comparison_spec` bar chart for a mixed-scale metric group (runs in
   the thousands next to strike rate ~100-200) -- the smaller-scale bars were
   visually erased. Fixed by switching to `MetricCard` tables for mixed-scale
   groups; `build_player_comparison_spec` itself is untouched (still correct for
   same-scale groups elsewhere).
2. `story.career`'s three DEEP_DIVE phase-evolution sections
   ("Powerplay"/"Middle"/"Death evolution") all shared one `visualization_ref`, and
   the visualization builder only produced ONE spec under that key -- all three
   silently rendered the SAME wrong (career-wide runs) chart instead of their own
   phase-specific strike-rate/economy chart. Fixed by giving each phase a distinct
   key on both sides.

See `docs/DECISIONS.md` "Phase 10: core metrics are shown as cards..." and "Phase
10: per-phase career evolution charts must not share one visualization_ref" for the
full writeups. The lesson generalizes a third time (after Phase 8's x/y-swap bug and
Phase 9's turning-point clustering bug): a structural/schema test can pass while the
actual rendered output is still wrong or misleading -- there is no substitute for
generating a real report and looking at it.

## Phase 11 tests: the FastAPI product API and the React frontend

### Backend (`tests/unit/test_api_*.py`)

Run against the REAL local dataset (skip-if-absent, same convention as every golden
test file, via `tests/unit/conftest.py`'s `api_client` fixture) rather than a
synthetic fixture -- the API layer's own risk is wiring/serialization/HTTP-contract
correctness, not business logic (which every other test file in this project
already covers), so exercising it against real data is the more valuable test.
Dependency overrides (`app.dependency_overrides[get_connection]`/`[get_agent]`)
substitute the real dataset connection and a `provider=None` or `FakeProvider`-backed
`Agent` for the app's own `lifespan`-constructed ones -- no live AI provider call is
ever required (`tests/unit/test_api_ask.py::test_ai_route_via_fake_provider`).

- `test_api_health.py` -- `/api/health`, `/api/meta`, and that the OpenAPI schema
  actually lists the product's own endpoints.
- `test_api_ask.py` -- deterministic simple/investigation/story questions, session
  follow-up reuse, unsupported-concept and ambiguous-entity responses (still `200`
  with a `blocked`/`deterministic` route and a text explanation -- matching Phase
  7's existing `/ask`-shaped behavior, not the structured `ApiError` `/api/compare`
  uses), the "dataset not built" no-agent path, the AI route via `FakeProvider`
  (tool call + grounded final answer, zero warnings), and `ai_enabled: false`
  forcing a deterministic answer even when a real provider IS configured.
- `test_api_players.py` / `test_api_matches.py` -- search/autocomplete, full
  profile/detail payloads (including that visualization specs are actually
  present, not just referenced), 404 for an unknown id, investigation/story
  sub-endpoints, and (`test_api_matches.py`) the Phase 11 concurrency regression
  test described below.
- `test_api_compare.py` -- comparison + matchup stories, weighted comparisons
  (valid and invalid weight sums), unresolvable and ambiguous player names mapped
  to the correct `ApiError` `code`/HTTP status, phase-scoped ("death overs")
  comparisons.
- `test_api_leaderboards.py` -- a qualified leaderboard, an honestly-empty
  below-qualification result, and request validation (`limit` out of range).

**A real bug this process caught -- and how it was actually verified fixed**:
concurrent requests to `/api/matches/{id}` could return a spurious 404 for a match
id that demonstrably exists. Found only by real browser testing (this phase's
requirement 46), not by any automated test -- see `docs/DECISIONS.md` "Phase 11:
shared DuckDB connection needs a request lock" for the full story, including a
first-attempt fix (a lock inside a FastAPI `yield`-dependency) that passed its own
`TestClient`-based test while NOT actually fixing the bug against a real running
server. The lesson: `test_api_matches.py::
test_concurrent_requests_never_return_a_spurious_not_found` deliberately spins up a
real `uvicorn.Server` in a background thread and hits it with real concurrent
`httpx` requests, specifically BECAUSE `TestClient` was proven not to faithfully
reproduce this class of concurrency bug in this project -- a lesson worth
generalizing: a bug that is fundamentally about real server concurrency needs a
test that exercises real server concurrency, not an ASGI-transport test double.

### Frontend (`frontend/src/**/*.test.jsx`, Vitest + React Testing Library)

Focused component tests, not "hundreds of shallow component tests" (this phase's
explicit instruction): `specToPlotly.test.js` (pure-function chart-adapter tests,
including a regression case for the exact horizontal-bar x/y convention Phase 8's
`plotly_renderer.py` already had to fix once), `States.test.jsx` (loading/error/
empty/ambiguous-candidate-picker/no-AI-key states), `ClaimCard.test.jsx` (the "Why
this conclusion?" signature interaction starts collapsed, reveals evidence AND
counter-evidence on demand, never renders a fabricated evidence id),
`DimensionLeadershipTable.test.jsx` ("where A leads/where B leads" highlighting,
honest "no clear leader" rendering), `StructuredAnswer.test.jsx` (branches
correctly on which of `investigation`/`story`/`simple_result` a response actually
carries, surfaces backend warnings, renders deterministic follow-up suggestions).
Run via `npm test` (`vitest run`) inside `frontend/`.

**A real environment quirk**: Vitest's default `forks` worker pool timed out
trying to start in this project's dev environment; `frontend/vite.config.js` pins
`pool: 'threads'`, which works reliably -- `npm test` (not a bare `vitest`
invocation with different config) is the tested, working command.

**Two real visual bugs this process caught** -- both only by actually opening the
built app in a browser with real data (this phase's requirement 48, "do not assume
valid CSS = good product"), neither caught by any automated test: (1) an
`InvestigationResult` recommending both `score_progression` and `collapse_highlight`
rendered the SAME chart twice, since the latter is literally the former with a
flag set internally (`visualization.builders.build_collapse_highlight_spec` calls
`build_score_progression_spec` under the hood) -- fixed by omitting the redundant
key from `api.visualization_helpers.build_investigation_visualizations`; (2) a
horizontal-bar leaderboard chart truncated player names on the category axis at
the default margin -- fixed with Plotly's `automargin` plus a row-count-driven
chart height in `ChartRenderer.jsx`. See `docs/DECISIONS.md` "Phase 11" for both.

## Phase 12 tests: the benchmark suite (`ipl_intelligence.benchmarks`)

Phase 12 adds a reproducible benchmark/hardening suite, not a new test framework --
`src/ipl_intelligence/benchmarks/` (`cases.py`, `runner.py`, `grounding.py`,
`performance.py`, `load.py`, `server.py`, `report.py`, `__main__.py`), run via
`python -m ipl_intelligence.benchmarks`. It is complementary to, not a replacement
for, `pytest`: pytest pins specific known-correct/known-broken behaviors with
assertions; the benchmark suite measures aggregate correctness/grounding/routing/
latency across a wide, systematically-generated real-entity question set and produces
a report. Two genuine regressions the benchmark suite found were converted into
permanent `pytest` regression tests (see `docs/DECISIONS.md` "Phase 12" for both):

- `test_query_engine_registry.py::test_qualification_for_none_sample_size_defers_to_the_metrics_own_default`
  and `tests/golden/test_query_engine_reference.py::test_default_strike_rate_leaderboard_is_qualified_even_without_an_explicit_minimum`
  -- the leaderboard-qualification wiring bug.
- `tests/unit/test_nlu_rules.py::test_single_letter_initial_a_is_not_stripped_as_the_article`
  and `tests/golden/test_query_engine_reference.py::test_single_letter_initial_a_player_resolves_unambiguously`
  -- the "A"-as-filler-word bug.

`server.py`'s `real_server()` context manager reuses the exact real-`uvicorn`-server
pattern proven necessary in Phase 11 (`tests/unit/test_api_matches.py::
test_concurrent_requests_never_return_a_spurious_not_found`) for both the API-latency
timings and the concurrency/load test -- `TestClient` is deliberately never used for
either, since Phase 11 already demonstrated it doesn't faithfully reproduce real
server concurrency behavior.

**A transient environment quirk observed while running Phase 12's own benchmark
suite**: `npm test` (Vitest, `frontend/`) occasionally reported "Timeout waiting for
worker to respond" / 0 tests run when a CPU-heavy `python -m ipl_intelligence.
benchmarks --full` run was executing concurrently in this sandboxed dev environment.
Re-running `npm test` once the other process finished always passed cleanly (27/27) --
this is resource contention in the dev sandbox, not a code regression, and is now
noted in `README.md`'s troubleshooting table.

## Process requirement

Per `CLAUDE.md` rule 10: run `pytest` before starting any phase of work (confirm green
baseline) and again before declaring that phase's work complete. A phase is not done if
it broke a previously-passing test, even outside the area intentionally changed.

## AI-layer testing (forward-looking, Phase 7+)

Once the `ai` module exists, its tests must verify the boundary in `AI_BOUNDARIES.md` is
respected — e.g. that a narrative response's numeric claims are traceable to the
structured result it was given, and that the AI layer correctly relays "insufficient
data" rather than fabricating an answer when `query_engine` returns one. This is called
out here so the requirement isn't forgotten when Phase 7 starts, not because it's
implemented now.
