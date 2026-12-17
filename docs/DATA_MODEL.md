# Data Model

## Status

**Confirmed against the real dataset in Phase 1.** Every mapping below was checked by
directly inspecting the official Cricsheet IPL JSON dataset (`ipl_json.zip`,
`meta.data_version = "1.2.0"`, 1243 matches, downloaded 2026-08-24 from
`https://cricsheet.org/downloads/ipl_json.zip`) — not assumed from memory or
convention. Each field below is marked:

- **CONFIRMED** — observed directly in the raw source, mapped as-is (possibly renamed).
- **DERIVED** — computed from raw fields by a pure, non-statistical transformation
  (indexing, slug generation, arithmetic aggregation). Not a cricket-rule judgment —
  those belong to Phase 2's `rules` module.
- **CONDITIONALLY PRESENT** — present in some raw records and absent in others;
  modeled as optional, never fabricated when absent.
- **NOT PRESENT (Phase 1 scope)** — the raw source has related data, but it's
  deliberately not modeled in the canonical Phase 1 tables (out of scope for the
  current product vision / target output list); noted so nobody re-discovers it later
  thinking it was missed rather than deferred.

The implementation of everything in this document lives in
`src/ipl_intelligence/models/entities.py` (canonical Pydantic models) and
`src/ipl_intelligence/ingestion/parse.py` (the raw -> canonical mapping).

## Source format decision

Cricsheet publishes IPL data in multiple formats (JSON, YAML, CSV). This project uses
the **JSON** format (`ipl_json.zip`) because it parses natively with Python's standard
library, is Cricsheet's most actively maintained format, and its nested structure maps
cleanly onto the canonical entities below. See DECISIONS.md.

## Raw vs. canonical separation

- **Raw fields**: whatever the source JSON actually contains, untouched. Only
  `ipl_intelligence.ingestion.parse` reads these.
- **Canonical/analytical fields**: this project's normalized representation
  (`ipl_intelligence.models.entities`), produced by `ingestion`, and the *only* thing
  `analytics` (Phase 3+) will ever query.

No module outside `ingestion` may read a raw source file or raw field name directly.

## Top-level raw shape (confirmed)

Each match file is a JSON object with three top-level keys: `meta` (format/version
metadata), `info` (match-level facts), `innings` (a list of innings objects, each with
an `overs` list of `{over, deliveries}` objects). There is no explicit match-id field
inside the file — **the Cricsheet match id is the filename stem** (e.g. `1082591.json`
-> match_id `"1082591"`), confirmed unique across all 1243 files and consistent with
the id column in Cricsheet's own published match index.

## Canonical entities

### Match

| Field | Provenance | Notes |
|---|---|---|
| `match_id` | DERIVED | Filename stem. Confirmed unique across all 1243 files. |
| `source_file` | DERIVED | Raw filename, for traceability. |
| `source_data_version` | CONFIRMED | `meta.data_version` (`"1.2.0"` for the entire pull). |
| `season_raw` | CONFIRMED | `info.season`. Observed as either a bare year (`2017`, sometimes int, sometimes str) or a `"YYYY/YY"` span string (`"2007/08"`, `"2020/21"`) — both forms preserved verbatim, not collapsed. 19 distinct season values observed. |
| `season_start_year` | DERIVED | Leading 4-digit year parsed from `season_raw`, for sorting/filtering. |
| `start_date` / `dates` | CONFIRMED | `info.dates` (a list of ISO date strings). Length 1 for all but 2 of 1243 matches; those 2 have length 2, representing rain-delayed matches that resumed the next day (e.g. `1082648.json`, a D/L match played 2017-05-17/18). `start_date` = `dates[0]`. |
| `city` | CONDITIONALLY PRESENT | `info.city`. Present in 1192/1243 matches; absent for the rest (mostly neutral-venue/overseas matches) — modeled as `str \| None`, never fabricated. |
| `venue_raw` / `venue_id` | CONFIRMED / DERIVED | `info.venue` preserved verbatim as `venue_raw`; `venue_id` derived by the comma-split normalization — see "Venue identity policy" below and DECISIONS.md. 60 distinct raw strings observed, normalizing to 41 canonical venues. |
| `event_name` | CONFIRMED | `info.event.name` (always `"Indian Premier League"` in this pull). |
| `match_number` | CONDITIONALLY PRESENT | `info.event.match_number`. Present for 1169/1243 matches (league-stage matches); absent for the rest, which use `stage` instead. |
| `stage` | CONDITIONALLY PRESENT | `info.event.stage`. Present for 74/1243 matches. Observed values: `Final`, `Qualifier 1`, `Qualifier 2`, `Eliminator`, `Semi Final`, `Elimination Final`, `3rd Place Play-Off`. |
| `team_type` | CONFIRMED | `info.team_type` (always `"club"`). |
| `gender` | CONFIRMED | `info.gender` (always `"male"` in this IPL pull). |
| `match_type` | CONFIRMED | `info.match_type` (always `"T20"`). |
| `overs_scheduled` | CONFIRMED | `info.overs` (always `20` in this pull). **This is the scheduled/nominal format overs, not the actual overs bowled** — confirmed via a real D/L match (`1082648.json`) whose second innings only bowled 6 overs while `info.overs` still reads 20. Do not use this field as "overs actually bowled." |
| `balls_per_over` | CONFIRMED | `info.balls_per_over` (always `6`). |
| `teams` | CONFIRMED | `info.teams`, an unordered 2-element list. Confirmed: Cricsheet does **not** distinguish home/away for IPL. |
| `toss_winner` / `toss_decision` | CONFIRMED | `info.toss.winner` / `info.toss.decision` (`"bat"` \| `"field"`). |
| `winner` | CONDITIONALLY PRESENT | `info.outcome.winner`. Present 1218/1243; absent when `result_special` is set instead (tie/no-result). |
| `win_by_runs` / `win_by_wickets` | CONDITIONALLY PRESENT | `info.outcome.by.runs` / `.wickets` — mutually exclusive per match. |
| `result_special` | CONDITIONALLY PRESENT | `info.outcome.result`. Observed values: `"tie"` (16 matches), `"no result"` (9 matches). |
| `eliminator_winner` | CONDITIONALLY PRESENT | `info.outcome.eliminator`. Present in 16 matches — the team that won a Super-Over-based tiebreaker. Independent of the per-innings `is_super_over` flag. |
| `dls_applied` | DERIVED | `True` iff `info.outcome.method == "D/L"` (the only method value observed; 23 matches). |
| `player_of_match` | CONDITIONALLY PRESENT | `info.player_of_match`, a **list** (not a single string) in the source. Present for 1234/1243 matches. |
| officials, reviews (DRS), replacements | NOT PRESENT (Phase 1 scope) | Present in the raw source (`info.officials`, per-delivery `review`/`replacements` keys) but not modeled in canonical Phase 1 tables — outside the current product vision's analytics needs. Revisit if a later phase needs them. |

### Innings

| Field | Provenance | Notes |
|---|---|---|
| `match_id` | CONFIRMED | FK. |
| `innings_number` | DERIVED | **1-based position in the source's `innings` array**, not assumed to cap at 2 or 4. A real match (`1216517.json`, Mumbai Indians vs Kings XI Punjab, 2020-10-18) has **6 innings** — 2 normal + 2 Super Overs (a "double Super Over," MI vs KXIP's famous tied-twice finish) — confirming a simple "innings 1/2 + optional Super Over 3/4" scheme would have been wrong. See "Super Over representation" in DECISIONS.md. |
| `batting_team` | CONFIRMED | `innings[i].team`. |
| `is_super_over` | CONFIRMED | `innings[i].super_over` (bool), defaults False when absent. 34 innings flagged across 16 matches (15 single Super Overs + 1 double). |
| `target_runs` | CONDITIONALLY PRESENT | `innings[i].target.runs`. Present only for a normal (non-Super-Over) chasing innings — 1237 of 1243 eligible innings. |
| `target_overs` | CONDITIONALLY PRESENT | `innings[i].target.overs`. **Confirmed NOT always an integer**: one real match (`392186.json`, a 2009 D/L match) has `target_overs = 9.2`, using cricket over-notation where the digit after the decimal is a **ball count (0-5)**, not a decimal fraction of an over. Modeled as `float \| None` — consumers must not do ordinary float arithmetic on it. |
| `total_runs` / `total_wickets` / `delivery_count` | DERIVED | Pure aggregation over this innings's deliveries (sum of `total_runs`, count of dismissals, count of delivery records). Not a rules judgment — no "legal ball" concept involved — so in scope for Phase 1. Cross-validated against the delivery-level data by `ingestion.validate` (`innings_total_runs_consistency` check). |
| `absent_hurt` | CONDITIONALLY PRESENT | `innings[i].absent_hurt`, a list of player names. Present in 6 innings — a batter who didn't bat at all due to injury (distinct from a mid-innings "retired hurt" dismissal). |
| `miscounted_overs` | CONDITIONALLY PRESENT | `innings[i].miscounted_overs`, Cricsheet's own annotation of an over bowled with the wrong ball count (umpiring error). Present in 8 innings; preserved raw (dict) rather than modeled in depth, since Phase 2's legal-ball-counting rule must be aware an over might legitimately have != 6 legal balls. |
| `declared_or_forfeited` | NOT PRESENT (Phase 1 scope) | Speculated as possible in the Phase 0 draft of this document; **not observed anywhere** in the real 1243-match IPL dataset (no declarations or forfeitures occur in IPL). Dropped from the canonical model rather than kept as an always-false field with no evidence it's ever needed. |

### Delivery

| Field | Provenance | Notes |
|---|---|---|
| `match_id`, `innings_number` | CONFIRMED | FK. |
| `delivery_id` | DERIVED | Stable row identity: `f"{match_id}_{innings_number}_{delivery_index}"`. |
| `delivery_index` | DERIVED | 0-based position across the innings' flattened `overs -> deliveries` sequence. Validated contiguous (0..n-1) per innings by `ingestion.validate`. |
| `over_number` | CONFIRMED | `overs[i].over`. **Confirmed 0-indexed** by direct inspection (first over of every innings is `over: 0`) — the Phase 0 draft's "UNCONFIRMED, proposed 0-indexed" is now settled. |
| `delivery_sequence_in_over` | DERIVED | 0-based position within that over's `deliveries` list (includes illegal deliveries, so can exceed 5). |
| `actual_delivery` | CONFIRMED | Raw `"over.ball"` label, preserved verbatim. Confirmed this can **repeat** within an over (e.g. `"0.5"` appears twice when a wide is re-bowled) — it is a display label from the source, not a substitute for `delivery_index` as a stable identity. |
| `batter` / `non_striker` / `bowler` | CONFIRMED | Raw display-name strings for this specific delivery. **Not a safe global player-identity key on its own** — see Player and PlayerRegistryEntry below. |
| `batter_runs` / `extras_total` / `total_runs` | CONFIRMED | `runs.batter` / `runs.extras` / `runs.total`. Cross-validated (`batter_runs + extras_total == total_runs`) by `ingestion.validate`. |
| `non_boundary` | CONDITIONALLY PRESENT | `runs.non_boundary`. Present (as `true`) 29 times in the dataset — flags a 4/6-run delivery that was run rather than an actual boundary (relevant to future boundary-count statistics). |
| `wides` / `noballs` / `byes` / `legbyes` / `penalty` | CONDITIONALLY PRESENT | `extras.{wides,noballs,byes,legbyes,penalty}`, each independently optional. **Confirmed compound extras occur** (28 real deliveries have more than one simultaneously: no-ball+bye, no-ball+legbye, or penalty+wide) — this is why the Phase 0 draft's single `extras_type` enum was replaced with an independent-field breakdown. |
| `is_wicket` | DERIVED | Pure presence check (`len(wickets) > 0`) — not a bowler-credit judgment (Phase 2). |
| review (DRS), replacements | NOT PRESENT (Phase 1 scope) | Present in the raw source (990 / 585 occurrences respectively) but not modeled — see Match's officials/reviews note above. |

### Player

| Field | Provenance | Notes |
|---|---|---|
| `player_id` | CONFIRMED | Cricsheet's own stable registry id (`info.registry.people[name]`, an 8-character hex string). **Confirmed present for every player in every match** (27,909/27,909 squad-listed player entries resolved to a registry id — zero gaps). 964 distinct player ids across the dataset. |
| `display_name` | DERIVED | The most frequently observed raw name spelling for this id across the dataset (ties broken alphabetically). |
| `known_aliases` | DERIVED | Every other raw name spelling observed for this id. **Confirmed necessary, not speculative**: e.g. player id for "Navdeep Saini" is also recorded as "NA Saini" in other matches — the same real player under two spellings. |

**Critical finding — display names are NOT a safe global identity key.** The raw name
`"Harmeet Singh"` resolves to **two different registry ids** in different match files
— two distinct real players sharing a name. Resolving a `Delivery.batter`/`.bowler`
string to a global `player_id` must therefore go through the *per-match* registry
mapping, not a global name lookup — see `PlayerRegistryEntry` below and CLAUDE.md's new
rule 13.

### PlayerRegistryEntry (new — not in the Phase 0 draft)

| Field | Provenance | Notes |
|---|---|---|
| `match_id`, `raw_name`, `player_id` | CONFIRMED | One row per `(match, raw name)` -> `player_id` resolution, flattened directly from that match's own `info.registry.people`. |

Added during Phase 1 because the Phase 0 draft's `Player.known_aliases` alone can't
correctly resolve a specific delivery's name string to the correct global identity in
the (rare but real) case of two different players sharing a name — this table is the
per-match join key that makes that resolution correct. 27,909 rows in the real dataset.

### Team

| Field | Provenance | Notes |
|---|---|---|
| `team_id` | DERIVED | Slug of the raw team name (lowercase, non-alphanumeric -> `_`). **One row per distinct raw name string — historical renames are NOT merged in Phase 1.** See "Team identity policy" in DECISIONS.md. |
| `raw_name` | CONFIRMED | `info.teams[*]`, preserved verbatim. 19 distinct raw team names observed. |

`data/external/team_name_history.csv` documents the observed rename relationships
(Delhi Daredevils -> Delhi Capitals, Kings XI Punjab -> Punjab Kings, Royal
Challengers Bangalore -> Royal Challengers Bengaluru, and the more ambiguous Deccan
Chargers / Sunrisers Hyderabad franchise-slot case) for a later phase to act on
explicitly, if it chooses to.

### Venue

| Field | Provenance | Notes |
|---|---|---|
| `venue_id` / `display_name` | DERIVED | Raw venue string split on the first comma; the part before the comma, slugified. Confirmed safe by inspection: every case where two raw strings share this prefix is genuinely the same physical ground recorded with/without a ", Area, City" suffix in different seasons (e.g. `"Eden Gardens"` / `"Eden Gardens, Kolkata"`). |
| `raw_names` | DERIVED | All raw venue strings observed for this `venue_id`. |
| `city` | DERIVED | Most frequently co-occurring `Match.city` value for this venue_id (best-effort; `Match.city` itself can be null). |

60 distinct raw venue strings observed, normalizing to 41 canonical venues. Four
**genuine** venue renames were also identified by inspection (non-overlapping season
ranges) but are **deliberately not merged** into the same `venue_id` in Phase 1 —
documented in `data/external/venue_aliases.csv` instead. See "Venue identity policy"
in DECISIONS.md.

### Dismissal

| Field | Provenance | Notes |
|---|---|---|
| `match_id`, `innings_number`, `delivery_id` | CONFIRMED / DERIVED | FK to the owning delivery. |
| `dismissal_index` | DERIVED | 0-based position within the delivery's `wickets` list. **The source schema structurally supports more than one dismissal per delivery** (a list), though 0 such cases were observed in this real 1243-match dataset — modeled as 1-to-many to stay faithful to the schema rather than to the (currently) observed data only. |
| `kind` | CONFIRMED | `wickets[*].kind`. Ten distinct values observed: `bowled`, `caught`, `caught and bowled`, `lbw`, `run out`, `stumped`, `hit wicket`, `retired hurt`, `retired out`, `obstructing the field`. Cricsheet's format spec allows others (e.g. `"timed out"`) not observed in this pull — `ingestion.validate` treats an unrecognized kind as a warning, not a fatal error, since a future data refresh may legitimately introduce one. |
| `player_out` | CONFIRMED | `wickets[*].player_out`. |
| `fielders` | CONDITIONALLY PRESENT | `wickets[*].fielders[*].name`. A `substitute: true` flag also occurs in the source (227 times) marking a substitute fielder — **NOT PRESENT (Phase 1 scope)**, not modeled in the canonical `fielders` list of plain names; revisit if a later phase needs to distinguish substitute fielding credit. |
| `bowler_credited` | **Deferred to Phase 2** | The Phase 0 draft proposed this as a Delivery/Dismissal field; Phase 1 deliberately does NOT compute it — whether a dismissal counts toward the bowler's wicket tally (e.g. run-outs don't) is a cricket-statistics rule, not a raw fact, and belongs to the Phase 2 `rules` module per the Phase 1 scope boundary. |

## Resolved from the Phase 0 open-questions list

1. **Source format**: JSON (`ipl_json.zip`), data_version 1.2.0 — see "Source format
   decision" above.
2. **DLS flagging**: `info.outcome.method == "D/L"` (23 matches); revised target
   preserved via `Innings.target_runs`/`target_overs` (the latter float-valued in one
   real case — see Innings table above).
3. **Super Over representation**: NOT a fixed "2 extra innings" scheme — `innings_number`
   is a 1-based sequence position with an `is_super_over` flag per innings, supporting
   the real double-Super-Over match (6 innings total). See DECISIONS.md.
4. **Compound extras**: confirmed to occur (28 real deliveries); modeled as an
   independent-field breakdown, not a single enum.
5. **Historical team identity**: NOT auto-merged in Phase 1; observed renames
   documented in `data/external/team_name_history.csv`. See DECISIONS.md.
6. **Player registry id availability**: confirmed present for 100% of players in this
   dataset (`info.registry.people`), but confirmed **not** globally 1:1 with display
   names in either direction — see Player and PlayerRegistryEntry above.
7. **Incomplete/abandoned matches**: represented via `Match.result_special ==
   "no result"` (9 matches) and/or fewer than 2 innings present (6 matches have exactly
   1 innings recorded). No partial-innings truncation flag beyond this was observed;
   analytics consumers (Phase 3+) must filter on `result_special`/innings count rather
   than assume every match has complete data for both teams.

## Phase 2: rule-derived fields and enriched tables

Phase 2 (`src/ipl_intelligence/rules/`) adds a second layer on top of the Phase 1
canonical tables: three **enriched** tables, each written as new Parquet files under
`data/processed/` and loaded as new tables into the existing `ipl.duckdb` (Phase 1's
own tables and Parquet files are never modified — see `docs/DECISIONS.md` "Phase 2
derived-data strategy"). Every field in these tables is clearly one of:

- **source** — copied verbatim from a Phase 1 canonical column (no transformation).
- **canonical (Phase 1)** — a Phase 1 field already documented above.
- **rule-derived (Phase 2)** — computed by `ipl_intelligence.rules` from canonical
  fields; the exact formula is the permanent contract in `docs/ANALYTICS_SPEC.md`
  ("Phase 2: cricket rules engine").

### `deliveries_enriched`

All of `Delivery`'s canonical columns, plus:

| Field | Provenance | Notes |
|---|---|---|
| `is_legal_delivery` | rule-derived | See `ANALYTICS_SPEC.md` "Legal delivery". |
| `counts_as_batter_ball` | rule-derived | See `ANALYTICS_SPEC.md` "Batter ball faced". |
| `bowler_runs_conceded` | rule-derived | See `ANALYTICS_SPEC.md` "Bowler runs conceded". |
| `team_wickets_this_delivery` / `bowler_wickets_this_delivery` | rule-derived | Count of team/bowler wickets among this delivery's dismissal(s) — usually 0 or 1; the schema supports more (see `Dismissal`), so this is a sum, not a boolean. |
| `legal_balls_bowled_before` | rule-derived | Legal deliveries completed in this innings strictly before this one. |
| `legal_ball_number` | rule-derived | 1-based position among legal deliveries in the innings; **null for illegal deliveries** (nullable integer). |
| `innings_runs_after_delivery` / `innings_wickets_after_delivery` | rule-derived | Cumulative running totals, inclusive of this delivery; non-decreasing within an innings by construction (checked invariant). |
| `is_super_over` | canonical (Phase 1) | Joined from `Innings.is_super_over` for convenience — see `ANALYTICS_SPEC.md` "Super Over handling policy". |

### `dismissals_enriched`

All of `Dismissal`'s canonical columns, plus:

| Field | Provenance | Notes |
|---|---|---|
| `is_bowler_wicket` | rule-derived | See `ANALYTICS_SPEC.md` "Bowler wicket". |
| `is_team_wicket` | rule-derived | See `ANALYTICS_SPEC.md` "Team wicket" — false only for `retired hurt`. |
| `is_recognized_kind` | rule-derived | False for any kind outside `ipl_intelligence.rules.dismissals.RECOGNIZED_DISMISSAL_KINDS`; never observed as false against the real dataset (all 14,705 real dismissals are recognized), but the field always exists so a future data refresh introducing a new kind is caught, not silently mis-scored. |

### `innings_state`

One row per `(match_id, innings_number)`, all rule-derived except where noted:

| Field | Provenance | Notes |
|---|---|---|
| `legal_balls_bowled` | rule-derived | Sum of `is_legal_delivery` for the innings. |
| `overs_display` | rule-derived | Cricket over-notation string (e.g. `"15.1"`), never a decimal fraction — see `ANALYTICS_SPEC.md`. |
| `overs_numeric` | rule-derived | True decimal overs, for rate arithmetic only. |
| `rules_total_runs` / `rules_delivery_count` | rule-derived | Cross-checked against Phase 1's `Innings.total_runs`/`delivery_count` — confirmed **zero** discrepancies across the full real dataset. |
| `rules_team_wickets` / `rules_bowler_wickets` | rule-derived | See "Team wicket" — `rules_team_wickets` is always `<= Innings.total_wickets`, the gap being exactly the innings' retired-hurt count (confirmed: 14,686 = 14,705 − 19 across the full dataset). |
| `total_runs`, `total_wickets`, `delivery_count`, `is_super_over`, `target_runs`, `target_overs`, `batting_team` | canonical (Phase 1) | Carried through from `Innings` for convenient cross-referencing without a join. |

### How a shortened/DLS-affected innings is identified

No new boolean flag was added for this — it's already fully derivable: compare
`innings_state.legal_balls_bowled` (or `overs_display`) against `Match.overs_scheduled
* Match.balls_per_over`. A chasing innings with `target_runs`/`target_overs` present
and `Match.dls_applied = true` is a DLS-adjusted innings (Phase 1 fields, unchanged).

## Phase 3: analytics fact tables

Phase 3 (`src/ipl_intelligence/analytics/`) adds two more materialized tables, built
by `python -m ipl_intelligence.analytics build` and following the same
Parquet-then-DuckDB pattern as Phases 1-2 (see `docs/DECISIONS.md` "Phase 3 fact-table
strategy"). Phase 1/2's tables are never modified.

### `deliveries_resolved`

All of `deliveries_enriched`'s columns, plus:

| Field | Provenance | Notes |
|---|---|---|
| `batter_id` / `bowler_id` / `non_striker_id` | rule-derived (join) | Resolved via `player_registry` per `(match_id, raw_name)` — never a global name lookup (`CLAUDE.md` rule 13). Confirmed 0 unresolved ids across the full real dataset. |
| `batting_team` / `bowling_team` | rule-derived (join) | From `innings_state.batting_team` and the other element of `Match.teams`. |
| `batting_team_id` / `bowling_team_id` | rule-derived (join) | Via `teams.raw_name`. |
| `venue_id`, `season_raw`, `season_start_year`, `start_date` | canonical (Phase 1) | Denormalized from `matches`, so no analytics query needs to join it separately. |

### `dismissals_resolved`

All of `dismissals_enriched`'s columns, plus `player_out_id` (via `player_registry`),
`bowler`/`bowler_id` (joined from the owning delivery in `deliveries_resolved`), the
same team/venue/season convenience columns as above, and `over_number` (added in
Phase 4 for phase-scoped dismissal/wicket queries — e.g. "wickets taken in the death
overs"; joined from the owning delivery, same as `bowler`/`bowler_id`).

**Note**: `dismissals_resolved` has no `batter_id` column — the dismissed batter is
`player_out_id`. `bowler_id` is present directly on both `deliveries_resolved` and
`dismissals_resolved`. See `docs/DECISIONS.md` "dismissals_resolved has no batter_id
column" for why this is called out explicitly (a real bug was caught, before it
shipped, from conflating the two during Phase 4 development).

## New open items surfaced during Phase 1 (resolution status as of Phase 2)

- **Legal-ball / bowler-credit rules deferred to Phase 2** — ✅ resolved: implemented
  in `ipl_intelligence.rules`, see the "Phase 2: rule-derived fields" section above
  and `docs/ANALYTICS_SPEC.md`. Phase 3+ boundary (powerplay/middle/death) assignment
  remains genuinely unimplemented (out of Phase 2's scope per `docs/ROADMAP.md`).
- **`Innings.miscounted_overs`** (8 real cases) — ✅ investigated in Phase 2: the
  ball-by-ball delivery log for the affected overs does **not** reflect the
  annotation's ball count in 7/8 cases (still exactly 6 delivery rows), and the 8th is
  fully explained by an ordinary wide. `legal_balls_bowled` is derived purely from the
  delivery log and is never "corrected" against this annotation — see
  `docs/ANALYTICS_SPEC.md` "Innings total validation" and `docs/DECISIONS.md`.
- **`Innings.target_overs` can be non-integral** — ✅ still true and unchanged;
  `innings_state` does not attempt to reconcile a chase innings' *actual* bowled overs
  against a DLS target's fractional-notation overs (they're different things — one is
  what was bowled, the other is a revised target).
- **`Match.overs_scheduled` is not "overs actually bowled"** — ✅ resolved:
  `innings_state.legal_balls_bowled`/`overs_display` is the correct actual-overs
  figure, derived purely from delivery data as originally required.

## Phase 18: international Tests, ODIs and T20Is (confirmed by inspection)

Inspected all 9,992 files of Cricsheet's `tests_json`, `odis_json` and `t20s_json`
archives (data_version 1.2.0 and 1.3.0) before changing the parser:

| Finding | Handling |
|---|---|
| Tests have no `info.overs` (921/921) | `Match.overs_scheduled` is `None` for Tests |
| `innings.declared: true` (553 Test innings) | `Innings.declared` |
| `innings.penalty_runs: {"pre": 5}` / `post` (12 innings) -- on no delivery | `Innings.penalty_runs_pre/post`; NOT in `total_runs` (still the pure delivery sum); scorecard total = total_runs + pre + post |
| `innings.powerplays` on ODIs / T20Is (`[{"from": 0.1, "to": 9.6, "type": "mandatory"}]`; old ODIs also `batting` / `fielding`) | `Innings.powerplays` (raw), used for format phases |
| `outcome.by: {"innings": 1, "runs": N}` (171 Tests) | `Match.win_by_innings` |
| `outcome.method`: "D/L", "Awarded" | `Match.outcome_method` (raw); `dls_applied` unchanged |
| `outcome.result: "draw"` (179 Tests) | already `result_special` |
| `info.match_type_number` | `Match.match_type_number` |
| 2 Test innings store `miscounted_overs` balls as a string (`"5"`) | normalized to int at parse (lossless) |
| 18 T20Is claim `info.overs: 50` but were played over 20 | kept raw; the projection pool only uses innings whose scheduled length is the regulation one |
| Dismissal kinds `retired not out`, `timed out`, `handled the ball`, `hit the ball twice` | classified in `rules.dismissals` (see ANALYTICS_SPEC "Phase 18: dismissal kinds") |
| 2,842 women's matches | `gender` is carried everywhere; men and women are never pooled |
| Up to 8 innings in a T20I (double Super Over) | already supported (innings_number not capped) |

All new fields are additive with defaults, so the IPL dataset and its tests are unchanged.
The combined database (`data/processed/world/cricket_<stamp>.duckdb`) has the Phase 1-3
tables with a `format` column, plus `ball_states` (docs/MATCH_CENTRE.md).
