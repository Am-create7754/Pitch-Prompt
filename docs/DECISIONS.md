# Architecture Decision Log

Records non-obvious decisions and why they were made, so future sessions don't
accidentally re-litigate or silently drift from them. Append new entries; don't rewrite
history — if a decision is later reversed, add a new entry that supersedes the old one
and say so explicitly.

## Format

```
## YYYY-MM-DD — Short title

**Decision**: ...
**Context / why**: ...
**Alternatives considered**: ...
**Status**: active | superseded by <link/date>
```

---

## 2026-08-24 — Modular monolith, no premature infrastructure

**Decision**: Single deployable Python package (`ipl_intelligence`), DuckDB + Parquet
for storage, no microservices/Redis/Postgres/Docker/queues/vector DB/LangChain unless a
concrete, demonstrated need arises later.
**Context / why**: Product vision explicitly instructed against unnecessary
infrastructure for what is fundamentally a single-user-scale historical analytics
workload. DuckDB over Parquet comfortably handles ball-by-ball IPL data volume (low
tens of thousands of matches at most) without a server process.
**Alternatives considered**: PostgreSQL (rejected — needs a running server for no
current benefit over embedded DuckDB at this data scale); a microservice split by
module (rejected — one team, one deployable, no scaling requirement demonstrated).
**Status**: active

## 2026-08-24 — Phase 0 ships zero runtime dependencies

**Decision**: `pyproject.toml` declares no runtime dependencies in Phase 0 (only
`pytest` as a dev dependency). DuckDB, pandas, and Pydantic are added starting Phase 1
when ingestion code actually needs them.
**Context / why**: Product vision explicitly said not to add dependencies "simply
because they may be useful later." Phase 0 contains no code that imports any of them.
**Alternatives considered**: Pre-declaring the full target dependency set now to "save a
step" (rejected — violates the stated anti-speculation rule, and an unused pinned
dependency provides no value while still needing maintenance).
**Status**: active

## 2026-08-24 — No `.env.example` in Phase 0

**Decision**: Did not create a `.env.example` file in Phase 0.
**Context / why**: The instruction was to create one only "if genuinely required."
Nothing in Phase 0 reads environment variables — there's no config surface yet to
document. This should be added in the phase that first introduces a configurable secret
or setting (likely Phase 7, an AI provider API key).
**Alternatives considered**: Adding a speculative placeholder now (rejected — same
anti-speculation reasoning as the dependency decision above).
**Status**: active

## 2026-08-24 — `DATA_MODEL.md` written before any Cricsheet file was inspected

**Decision**: Phase 0's `DATA_MODEL.md` defines the canonical (target) entity shapes but
explicitly marks every raw-field mapping as unconfirmed, to be resolved in Phase 1 by
inspecting real Cricsheet data.
**Context / why**: Product vision explicitly forbade fabricating Cricsheet field names
that haven't been inspected yet, while still asking for a canonical data model to be
proposed in Phase 0.
**Alternatives considered**: Deferring `DATA_MODEL.md` entirely until Phase 1
(rejected — the instruction explicitly asked for a Phase 0 canonical-model proposal;
the canonical/target shape is independent of Cricsheet's specific raw encoding and is
useful to define now, as long as the raw mapping is honestly marked unconfirmed).
**Status**: active — must be updated with confirmed mappings as the first deliverable
of Phase 1 (see `ROADMAP.md`).

## 2026-08-24 — Phase 1 source format: Cricsheet IPL JSON (data_version 1.2.0)

**Decision**: Use Cricsheet's official `ipl_json.zip` (JSON format, 1243 matches) as
the sole raw data source, downloaded from `https://cricsheet.org/downloads/ipl_json.zip`.
**Context / why**: Cricsheet publishes IPL data in several formats (JSON, YAML, CSV).
JSON parses natively with Python's standard library and its nested per-delivery
structure maps directly onto this project's canonical entities.
**Alternatives considered**: YAML (rejected — requires an extra dependency for no
structural benefit over JSON for this project); CSV (rejected — Cricsheet's CSV export
flattens the ball-by-ball structure in ways that lose some of the nested detail this
project needs, e.g. multi-field extras breakdown).
**Status**: active

## 2026-08-24 — Player identity: use Cricsheet's registry id, not display name

**Decision**: `Player.player_id` is Cricsheet's own stable registry id
(`info.registry.people[name]`), confirmed present for 100% of players in the real
dataset. Resolving a `Delivery.batter`/`.bowler`/`.non_striker` name string to a global
player_id must go through the new `PlayerRegistryEntry` table (a per-match name -> id
mapping), not a global name lookup.
**Context / why**: Direct inspection found the raw name `"Harmeet Singh"` maps to two
*different* registry ids across different match files (two distinct real players
sharing a name), and conversely some registry ids map to multiple name spellings
across matches (e.g. "Navdeep Saini" / "NA Saini" — the same player). A global
name-keyed lookup would silently merge two different players' stats in the Harmeet
Singh case — a real correctness bug, not a hypothetical one.
**Alternatives considered**: A single global `name -> player_id` table (rejected —
demonstrably unsafe per the Harmeet Singh case above); fuzzy name matching (rejected —
explicitly out of scope for Phase 1 per the task brief; Cricsheet already provides an
exact per-match mapping that makes fuzzy matching unnecessary).
**Status**: active

## 2026-08-24 — Team identity: preserve raw names, do not merge historical renames

**Decision**: `Team.team_id` is a 1:1 slug of the raw Cricsheet team name string. Known
historical renames (Delhi Daredevils -> Delhi Capitals, Kings XI Punjab -> Punjab
Kings, Royal Challengers Bangalore -> Royal Challengers Bengaluru, and the more
ambiguous Deccan Chargers / Sunrisers Hyderabad franchise-slot succession) are
documented in `data/external/team_name_history.csv` with the season ranges that
support each relationship, but are **not** applied to merge team identity in Phase 1's
canonical tables.
**Context / why**: The task brief explicitly forbids automatically deciding "old name
== new franchise" without an explicit, justified policy. Some of these cases are
unambiguous same-owner rebrands (confirmed by clean non-overlapping season ranges);
others (Deccan Chargers/SRH) are a genuinely debatable "same franchise slot, different
ownership" question that later phases (which will actually need cross-era team
analytics) are better placed to decide with full context on what the decision affects.
**Alternatives considered**: Auto-merging the three unambiguous rebrands only
(rejected, for now — even "unambiguous" merges change historical team-record
leaderboards in ways a future phase should opt into deliberately, not inherit as a
side effect of Phase 1 ingestion).
**Status**: active — a future phase may introduce a `franchise_id` layer on top of
`team_id` using this reference file; that would be a new, explicit decision recorded
here when it happens.

## 2026-08-24 — Venue identity: mechanical suffix-merge only, real renames documented not merged

**Decision**: `Venue.venue_id` merges raw venue strings that differ only by a trailing
", Area, City" suffix (a pure, mechanical comma-split rule, applied automatically —
verified safe for all 15 such clusters found in the real data, e.g. "Eden Gardens" /
"Eden Gardens, Kolkata"). Four additional *genuine* venue renames identified by
inspection (Feroz Shah Kotla -> Arun Jaitley Stadium; Sardar Patel Stadium, Motera ->
Narendra Modi Stadium, Ahmedabad; Punjab Cricket Association Stadium, Mohali -> ...IS
Bindra Stadium; Subrata Roy Sahara Stadium -> Maharashtra Cricket Association Stadium)
are documented in `data/external/venue_aliases.csv` but are **not** merged into a
shared `venue_id` in Phase 1.
**Context / why**: `docs/ARCHITECTURE.md`'s original Phase 0 guidance explicitly
allows venue normalization (unlike the stricter no-auto-merge stance for teams) as
long as raw and normalized values are both kept and documented. The mechanical suffix
case is unambiguous (literally the same base string). The four real-rename cases are
higher-confidence than the team-rename cases (clean non-overlapping season ranges) but
still involve a real-world identity judgment this project didn't want to bake silently
into Phase 1's automatic normalization — kept as documented-but-inert reference data
for the same reason as the team case above.
**Alternatives considered**: Merging the four documented renames too (rejected, for
now — same reasoning as team identity: an explicit future decision, not a Phase 1
ingestion side effect).
**Status**: active

## 2026-08-24 — Super Over representation: sequence position + flag, not a fixed scheme

**Decision**: `Innings.innings_number` is the 1-based position in the source's
`innings` array (not capped at "2 normal + 2 Super Over"); `Innings.is_super_over` is
an independent boolean flag per innings.
**Context / why**: A real match (`1216517.json`, Mumbai Indians vs Kings XI Punjab,
2020-10-18) has 6 innings — 2 normal + a *double* Super Over (the match tied twice).
The Phase 0 draft's implicit assumption of "at most one Super Over" would have broken
on this real match. The sequence-position + flag scheme handles 2, 4, or 6 (or more)
innings uniformly without hardcoding a cap.
**Alternatives considered**: A fixed `innings_number` enum {1, 2, "super_over_1_a",
"super_over_1_b", ...} (rejected — more complex, and still wouldn't generalize past a
second Super Over without another special case).
**Status**: active

## 2026-08-24 — Parquet is the source of truth; DuckDB is a derived artifact

**Decision**: The Parquet files under `data/processed/` are the canonical processed
dataset. `data/processed/ipl.duckdb` is built by loading those same Parquet files as
DuckDB tables (`CREATE TABLE ... AS SELECT * FROM read_parquet(...)`) and is fully
regenerable from them — it is a queryable convenience artifact, not an independent
source of truth.
**Context / why**: `docs/ARCHITECTURE.md` (Phase 0) left this as "Parquet files
(and/or a DuckDB database file)" without picking one; Phase 1's implementation needed
a concrete answer. Parquet is simpler to regenerate deterministically from raw data and
matches the project's general "everything under data/processed/ is regenerable, not
hand-maintained" principle.
**Alternatives considered**: DuckDB-native storage as the source of truth (rejected —
couples the "source of truth" format to one query engine's file format for no
demonstrated benefit; Parquet is more portable and this project already writes it).
**Status**: active

## 2026-08-24 — Test fixtures are synthetic, not extracted-real-data, pending license verification

**Decision**: The committed automated test suite (`tests/fixtures/synthetic_matches/`)
uses small, hand-authored JSON fixtures that mirror the confirmed real Cricsheet schema
field-for-field, rather than committing trimmed extracts of real downloaded match
files. The real dataset (`data/raw/`, gitignored) is used only for the one-time Phase 1
ingestion/validation run against the full 1243-match dataset, not committed to git.
**Context / why**: Cricsheet's website did not expose a clearly stated redistribution
license on the pages checked during this session (homepage, /about/). Rather than
guess at redistribution rights, this project defaults to the safer choice: synthetic
fixtures that exercise every schema case that matters (compound extras, multiple
Super Overs, D/L targets, missing optional fields, malformed input) without
redistributing any real Cricsheet content.
**Alternatives considered**: Committing a few small real match files as fixtures
(rejected, pending explicit license confirmation — the task brief itself required
fixture data to be "legally redistributable," which this session could not verify).
**Status**: active — revisit if Cricsheet's redistribution terms are explicitly
confirmed (e.g. by contacting Cricsheet or finding a clear license statement), which
would let golden/reference tests in a later phase use small real extracts instead.

## 2026-08-24 — `Innings.target_overs` modeled as float, not int

**Decision**: `Innings.target_overs` is `float | None`, not `int | None`.
**Context / why**: One real match (`392186.json`, a 2009 D/L match) has
`target.overs = 9.2` in the raw source — cricket over-notation where the digit after
the decimal point is a ball count (0-5), not a decimal fraction of an over. An `int`
field would have silently failed to ingest this one real match (it did, in fact, fail
loudly during the real-dataset pipeline run, which is exactly why this was caught
rather than shipped as a latent bug).
**Alternatives considered**: Truncating to the nearest whole over (rejected — loses
real information, and misrepresents a rare-but-real DLS target); splitting into
separate `target_overs_whole` / `target_overs_balls` fields (deferred — a single float
preserves the raw value faithfully with the least new modeling surface; a later phase
can split it if a formula genuinely needs the parts separately).
**Status**: active

## 2026-08-24 — Phase 3 fact-table strategy: `deliveries_resolved`/`dismissals_resolved`, same Parquet-then-DuckDB pattern

**Decision**: Phase 3 adds two more materialized tables — `deliveries_resolved`
(= `deliveries_enriched` + `batter_id`/`bowler_id`/`non_striker_id` via
`player_registry`, + `batting_team`/`bowling_team`/`*_team_id`/`venue_id`/
`season_raw`/`start_date` denormalized from `matches`/`innings_state`/`teams`) and
`dismissals_resolved` (the equivalent for dismissals, plus the delivery's bowler).
Built by `python -m ipl_intelligence.analytics build`, written as new Parquet files,
loaded into the existing `ipl.duckdb` as new tables — the exact same pattern Phase 1
and Phase 2 established. Phase 1/2's tables and Parquet files are never touched.
**Context / why**: Every Phase 3 query needs the same three joins (name -> player_id
via the per-match registry per `CLAUDE.md` rule 13; batting/bowling team; venue/season
convenience columns). Repeating these joins in every analytics function would be both
a correctness risk (one function might get the join subtly wrong) and a performance
cost (re-joining ~295k delivery rows against ~34k registry rows on every call).
Materializing once, following the established pattern, avoids both.
**Alternatives considered**: Joining inline in every query (rejected — duplication
risk, and CLAUDE.md rule 14's "centralize, don't reimplement" spirit applies equally
well to identity-resolution joins as to cricket rules); a DuckDB view instead of a
materialized table (rejected — the join is non-trivial (three-way, with a `list_filter`
lambda for opponent-team derivation) and worth computing once rather than on every
query execution, especially given how many Phase 3 functions hit these tables).
**Status**: active

## 2026-08-24 — Phase 3 leaderboard performance: single grouped SQL query, not a per-player loop

**Decision**: `batting_leaderboard`/`bowling_leaderboard` compute the ranking via one
grouped DuckDB query (`GROUP BY batter_id`/`bowler_id` with window functions for
highest-score/best-figures), not by calling `get_batting_stats`/`get_bowling_stats` in
a loop over every candidate player.
**Context / why**: The naive per-player-loop implementation was built first and
measured at ~21 seconds for a career "most runs" leaderboard across the real dataset's
~900 batters (each iteration re-querying `deliveries_resolved`/`dismissals_resolved`
independently). The single-grouped-query rewrite computes the same leaderboard in
~0.15-0.2 seconds — a ~100x improvement — by doing one pass over the fact tables
instead of ~900. This is exactly the "avoid repeatedly loading/querying the full
dataset per function call" guidance the Phase 3 task brief gave.
**A genuine correctness bug was found and fixed during this rewrite**: the first
grouped-query version computed "innings batted" by grouping only rows where
`batter_id = ?`, silently missing the non-striker-only-dismissed-innings case (see the
`ANALYTICS_SPEC.md` "Matches vs. innings (batting)" entry — the real RG Sharma case,
match `501269`). This caused the leaderboard's `matches`/`innings` counts to
undercount by 1 for every affected player relative to `get_batting_stats`'
per-player result, until the leaderboard query was rewritten to `UNION` batter-role
and non-striker-role involvement, exactly mirroring `list_batting_innings`' definition.
Both code paths are now cross-checked by a regression test
(`tests/unit/test_analytics_batting.py::test_batting_leaderboard_matches_get_batting_stats`)
and a golden test against the real dataset.
**Alternatives considered**: Caching `get_batting_stats` results (rejected — the task
brief explicitly said not to prematurely build caching infrastructure; the grouped
query is fast enough on its own that no cache is needed); keeping the per-player loop
and accepting ~20s leaderboard queries (rejected — a foundational, frequently-used
query being that slow would compound badly once Phase 4+/API/AI layers call it).
**Status**: active

## 2026-08-24 — Phase 3 Super Over default: excluded from all batting/bowling/leaderboard stats

**Decision**: `AnalyticsFilters.include_super_overs` defaults to `False` — every
Phase 3 batting, bowling, and team-total query excludes Super Over deliveries unless
a caller explicitly opts in.
**Context / why**: Phase 2 deliberately left this choice to Phase 3 (see
`ANALYTICS_SPEC.md` "Super Over handling policy"). A Super Over is capped at 6 legal
balls per bowler and is not part of a normal batting/bowling innings; including it by
default would let a handful of extra Super Over balls distort a small-sample
average/economy/strike-rate, and it does not match how standard IPL statistics
(official run/wicket charts, Cricinfo-style career figures) are presented. The flag
exists specifically so a caller who *does* want Super Over data (e.g. a future
"Super Over specialists" feature) can opt in explicitly.
**Alternatives considered**: Including Super Overs by default (rejected — see above);
always excluding with no opt-in (rejected — Phase 2 explicitly built the flag so this
choice stays reversible per-query, not hardcoded).
**Status**: active

## 2026-08-24 — Team win percentage: ties in the denominator, no-results excluded

**Decision**: `win_percentage = wins / (matches - no_results) * 100`. Ties count in
the denominator as a non-win; no-result matches are excluded from the denominator
entirely.
**Context / why**: A tie has no `Match.winner` (Phase 1), so it cannot be scored as a
win for either side from that field alone; a no-result match decided nothing, so
including it in the denominator would understate a team's rate of winning the matches
that were actually played to a result. This mirrors common cricket standings
convention (points tables exclude no-results from a raw win-rate denominator, and a
tie is a distinct, non-winning outcome).
**A related nuance deliberately NOT implemented**: Cricsheet separately records
`Match.eliminator_winner` for tied matches later decided by a Super Over. Some
real-world competition points tables effectively treat a Super-Over-won tie as a "win"
for standings purposes. Phase 3's `TeamRecord.wins`/`win_percentage` do **not** do
this — a tie is counted as a tie regardless of any Super Over outcome, since
conflating the two would require a second, competition-rules-specific definition of
"win" that hasn't been requested and isn't implemented. `ties` is exposed as its own
field so a caller who wants Super-Over-adjusted standings can compute that themselves
from `eliminator_winner` (available via `get_match`).
**Alternatives considered**: Crediting the Super Over winner with a "win" (rejected,
for now — a real, defensible alternative convention, but a distinct definition this
project hasn't been asked to implement; flagging it here rather than silently picking
one).
**Status**: superseded by "Phase 3 hardening: team match-result policy" below
(2026-08-26) — the "related nuance deliberately NOT implemented" above is now
implemented.

## 2026-08-26 — Phase 3 hardening: team match-result policy (Super-Over-decided ties)

**Decision**: In `get_team_record`, a regulation tie resolved by a Super Over
(`Match.eliminator_winner` present) now counts as a win/loss, not a tie.
`TeamRecord.wins`/`losses` include these; `TeamRecord.ties` counts only *unresolved*
ties; `TeamRecord.regulation_ties` preserves the original source tie count regardless
of resolution; `wins_via_super_over`/`losses_via_super_over` isolate the
Super-Over-driven subset so the regulation-only view is always reconstructable.
**Context / why**: The prior decision above (2026-08-24) explicitly flagged this as a
deliberately-unimplemented nuance. Investigating it properly (as requested in a
Phase 3 hardening pass) found that **all 16** real regulation-tie matches in the
dataset have a recorded `eliminator_winner` — there is no historical gap in this
dataset requiring a "some matches can't be resolved" fallback, though the code still
handles that case (as `ties`) rather than assuming it can never occur. Treating a
Super-Over-decided tie as an ordinary tie was actively misleading for team standings —
e.g. Kings XI Punjab's real record included 3 matches actually won via Super Over that
the old policy reported as plain ties.
**Impact**: `TeamRecord.wins`/`losses`/`win_percentage` change for any team with a
Super-Over-resolved tie in its filtered scope (in the full real dataset: every team
that appears in the `eliminator_winner` column of at least one tie match, and its
opponent in that match). `TeamRecord.ties` decreases correspondingly (from 16
"regulation-view" ties for the dataset overall down to 0 unresolved ties). No other
Phase 3 statistic (batting, bowling, venue, or the innings-total records) is affected
— this is purely a `teams.get_team_record` change.
**Alternatives considered**: A boolean toggle parameter to switch between "regulation
tie" and "Super-Over-resolved" views (rejected — added API surface for a distinction
that's already fully recoverable from the returned fields via
`wins - wins_via_super_over` etc., without needing two code paths); leaving the
decision unimplemented indefinitely (rejected — explicitly the subject of this
hardening pass, and the investigation showed a firm, well-evidenced default is
possible).
**Status**: active — regression-tested against the real dataset (match `1216517`,
Mumbai Indians vs Kings XI Punjab, 18 Oct 2020: KXIP win, MI loss, both
`*_via_super_over`) and a dataset-wide check that all 16 real ties have a recorded
`eliminator_winner`. See `tests/golden/test_analytics_reference.py`.

## 2026-08-24 — Best bowling figures ranking: most wickets, then fewest runs, defined even without a wicket

**Decision**: Best bowling figures (`BowlingStats.best_bowling_*`,
`matches.best_bowling_figures`) rank by most wickets first, then fewest runs conceded,
computed across **every** spell bowled in the filtered scope — including wicketless
ones. It is `None` only when the player bowled zero spells in scope, not merely zero
wickets.
**Context / why**: This is the standard, unambiguous cricket-statistics convention
(matches "Best Bowling Innings/Match" columns on official scorecards). Restricting the
candidate set to "wicket-taking spells only" would make `best_bowling_*` undefined for
any player/scope with zero career wickets, which is a real, non-degenerate case (e.g.
a part-time bowler who has bowled but never taken a wicket) and arguably a less useful
answer than "their least expensive spell."
**Alternatives considered**: Requiring `wickets >= 1` for a spell to be eligible
(rejected — makes the field silently disappear for a real, meaningful case rather than
reporting the true best/least-costly spell on record).
**Status**: active

## 2026-08-24 — Completed innings definition (for "lowest total" records)

**Decision**: An innings is "completed" if all-out, OR the full scheduled legal-ball
quota was bowled, OR it was a successful chase (batting team reached its target,
regardless of wickets/overs remaining).
**Context / why**: Verified against three real D/L-adjusted matches during Phase 3
development (`336025`, `392183`, `733993`) that a strict "all out only" definition
would wrongly exclude short, genuinely-completed winning chases (e.g. 44/2 off 4.2
overs, a real successful D/L chase) from a "lowest completed total" record — those are
not incomplete data, they are legitimately finished innings that simply didn't need
the full quota or all ten wickets.
**Alternatives considered**: "All out only" (rejected — demonstrably wrong per the
real cases above); "all out OR full quota" without the chase condition (rejected —
still wrongly excludes short successful chases, which are the majority of the
"genuinely short but complete" cases in a T20 dataset).
**Status**: active

## 2026-08-24 — Batting milestone bucketing: 30+ inclusive, 50s/100s mutually exclusive

**Decision**: `thirties_plus` is an inclusive threshold count (`runs >= 30`, overlapping
with fifties/hundreds); `fifties` is `50 <= runs < 100`; `hundreds` is `runs >= 100`
(a century is never also counted as a fifty).
**Context / why**: Matches standard scorecard convention for "50s"/"100s" columns
(mutually exclusive buckets, as on official statistics pages), while "30+ scores" is a
genuinely different kind of question ("how often did they pass 30 at all") that the
task brief asked for as its own metric, not as a third mutually-exclusive bucket
alongside fifties/hundreds (a "30-49" bucket was not requested).
**Alternatives considered**: Making thirties_plus mutually exclusive too (i.e.
30-49 only) (rejected — the task brief's literal phrasing, "30+ scores," reads as an
inclusive threshold, not a bucket, and a mutually-exclusive 30-49 bucket wasn't
separately requested).
**Status**: active

## 2026-08-24 — Phase 2 derived-data strategy: materialized enriched Parquet tables, not views

**Decision**: Phase 2's enriched datasets (`deliveries_enriched`, `dismissals_enriched`,
`innings_state`) are written as new Parquet files under `data/processed/` (via
`python -m ipl_intelligence.rules`, reading Phase 1's own Parquet files as input) and
then loaded as new tables into the existing `ipl.duckdb` — the same source-of-truth
pattern Phase 1 established (Parquet is authoritative; the DuckDB file is a derived,
regenerable convenience layer). Phase 1's own Parquet files and DuckDB tables are never
modified — the rules pipeline only ever adds three new tables.
**Context / why**: The task brief offered a choice between materialized enriched
Parquet/tables and plain DuckDB SQL views over the canonical tables. Views would avoid
storage duplication, but the rule logic (legal delivery, bowler-credit classification,
cumulative running state) is naturally vectorized pandas code (`groupby`/`cumsum`),
not something conveniently re-expressed as hand-written SQL without either
duplicating the rule definitions in two languages (drift risk) or wiring a
Python-UDF-in-DuckDB approach that adds complexity for no real benefit at this data
scale (~295k delivery rows, ~10MB enriched). Materializing keeps exactly one
implementation of each rule (the Python functions in `ipl_intelligence.rules`,
verified byte-for-byte identical whether called on a scalar or a pandas Series) and
reuses Phase 1's already-established Parquet-then-DuckDB pattern rather than
introducing a second architecture.
**Alternatives considered**: DuckDB SQL views generated from the same Python constants
as string-interpolated SQL (rejected — adds an extra generation/formatting layer for
marginal benefit at this data size, and only partially avoids duplication since the
running-state window functions would still need separate SQL); a Python-UDF view
(rejected — meaningfully more complex to set up in DuckDB than materializing, for no
measured performance need at this scale, violating "do not prematurely optimize").
**Status**: active

## 2026-08-24 — Team wicket definition excludes "retired hurt"; Phase 1's `total_wickets` is not a wicket count

**Decision**: `is_team_wicket` (in `dismissals_enriched`, aggregated into
`innings_state.rules_team_wickets`) is true for every dismissal kind except
`retired hurt`. Phase 1's `Innings.total_wickets` field (a raw count of every
dismissal-shaped row, including retired hurt) is explicitly documented as **not** the
correct "wickets fallen" figure — `rules_team_wickets` is.
**Context / why**: Per the Laws of Cricket, a batter who retires hurt/ill is
"retired — not out" and the team does not lose a wicket for scorecard purposes (they
may resume batting). Phase 1 deliberately deferred this judgment (a cricket-statistics
rule, not a raw fact) to Phase 2. Confirmed via the real dataset that this is not a
hypothetical edge case: 19 real retired-hurt events exist, and
`rules_team_wickets` (14,686) differs from Phase 1's `total_wickets` sum (14,705) by
exactly that count, across the whole dataset with zero other discrepancies.
**Alternatives considered**: Treating `retired hurt` as a team wicket for simplicity
(rejected — contradicts the Laws of Cricket and would silently misrepresent every
retired-hurt innings' "wickets fallen" figure to any consumer, including future golden
tests); renaming Phase 1's `total_wickets` field retroactively (rejected — Phase 1's
canonical output must not be silently mutated; documenting the distinction is the
correct fix per `CLAUDE.md` rule 9's additive-changes preference).
**Status**: active

## 2026-08-24 — Bowler runs conceded uses the full recorded wide/no-ball value, not a flat +1

**Decision**: `bowler_runs_conceded = batter_runs + (wides or 0) + (noballs or 0)`,
using whatever value Cricsheet actually recorded for `wides`/`noballs` on that
delivery — never assuming the illegal-delivery penalty is always exactly 1 run.
**Context / why**: Confirmed by inspecting the real dataset: `wides` ranges up to 5
(349 real deliveries have `wides = 5`, i.e. "5 wides" events), and `noballs` is
occasionally 2, 3, or 5. A "5 wides" event is one illegal-delivery event (not five
deliveries — explicitly required by the task brief), but the bowler is charged the
full 5 runs, matching standard scoring convention (all runs from a wide/no-ball, other
than byes/leg-byes and the batter's own runs off a no-ball, are debited against the
bowler).
**Alternatives considered**: A flat `+1` penalty plus separately tracking "extra wide
runs" elsewhere (rejected — Cricsheet's `wides`/`noballs` fields already carry the
correct total value directly; splitting it apart would be pure unnecessary
re-derivation with more room for error).
**Status**: active

## 2026-08-24 — `miscounted_overs` annotation is not reconciled against delivery-derived legal-ball counts

**Decision**: `innings_state.legal_balls_bowled` is derived purely from the
ball-by-ball delivery log and is never adjusted to match Cricsheet's
`Innings.miscounted_overs` annotation, even though 8 real innings carry one. Every
pipeline run surfaces the affected innings as a standing validation warning
(`rules.validate._validate_miscounted_overs`) rather than silently ignoring the
annotation.
**Context / why**: Investigated directly (per the task brief's explicit instruction to
investigate real anomalies rather than ignore them): in 7 of the 8 real cases, the
ball-by-ball delivery log for the exact over cited by the annotation still contains
exactly 6 delivery rows (all legal) — the annotation's claimed ball count (5 or 7) is
simply not reflected anywhere in the per-delivery data. In the 1 remaining case, the
delivery log does have 7 rows for that over, but this is fully and unremarkably
explained by an ordinary wide (6 legal + 1 illegal = 7 total delivery records) — not
evidence of a genuine legal-ball miscount. There is no reliable way to "fix" the
delivery-derived count to match an annotation whose own relationship to the ball-by-
ball data is unclear/inconsistent, and fabricating a missing delivery record (with an
invented batter/bowler/runs) to force a match is expressly against this project's
correctness principles.
**Alternatives considered**: Silently trusting `miscounted_overs` and overriding the
computed legal-ball count for those 8 innings (rejected — would require inventing data
that doesn't exist, and the one case where the annotation's ball count numerically
matches the delivery-row count turned out to have an innocent explanation, undermining
confidence that the annotation reliably means "true legal-ball count" at all); ignoring
`miscounted_overs` entirely without surfacing it (rejected — silently discarding a
known data-quality signal is exactly the "no silent partial success" failure mode this
project's testing/validation strategy exists to prevent).
**Status**: active — if Cricsheet ever documents precisely what `miscounted_overs`
means and how it relates (or doesn't) to the delivery log, revisit this decision.

## 2026-08-24 — Super Over default policy: included, flagged, not auto-excluded

**Decision**: Super Over deliveries/innings are included by default in all three
Phase 2 enriched tables, carrying an `is_super_over` flag (joined from Phase 1's
`Innings.is_super_over`) rather than being filtered out or split into separate tables.
All Phase 2 rules apply identically to Super Over and regular-innings data.
**Context / why**: The task brief explicitly asked for "a reliable flag/filter path so
later analytics can decide" rather than "a global irreversible choice." Super Overs
are scored under the same Laws of Cricket as a regular innings, so there's no rules-
engine reason to treat them differently at this layer — the decision of whether a
specific Phase 3+ statistic (e.g. a career strike rate) should include Super Over
balls is a statistics-definition choice for that phase to make explicitly, not a
Phase 2 default to bake in silently.
**Alternatives considered**: Excluding Super Overs from the enriched tables by default
(rejected — would require every future consumer that *does* want Super Over data to
reach back to raw canonical tables, defeating the purpose of the enriched layer);
splitting Super Overs into wholly separate tables (rejected — adds structural
complexity for no benefit over a boolean filter column, and a double-Super-Over match
already showed that "Super Over" isn't even a fixed-shape concept — see Phase 1's
"Super Over representation" decision).
**Status**: active — Phase 3 must record its own explicit inclusion/exclusion decision
per statistic in `docs/ANALYTICS_SPEC.md` when it starts computing statistics.

## 2026-08-27 — Phase 4: extend `AnalyticsFilters` with `phase` instead of building parallel phase-scoped functions

**Decision**: Added one field, `AnalyticsFilters.phase`, translated to an
`over_number BETWEEN lo AND hi` clause inside the existing `build_where` helper.
No new "phase-scoped" batting/bowling functions were written.
**Context / why**: Because `get_batting_stats`, `get_bowling_stats`,
`list_batting_innings`, `list_bowling_innings`, `batting_leaderboard`, and
`bowling_leaderboard` all already route through `build_where`, this one change made
every one of them phase-aware for free, including in combination with every other
existing filter (season, venue, opponent) and with `Qualification` thresholds.
Verified: a player's powerplay + middle + death figures sum exactly to their
unfiltered career totals with zero discrepancy (Kohli: 3477 + 4286 + 1573 = 9336
runs; 2684 + 3407 + 835 = 6926 balls, checked against the real dataset). This is the
same lesson as Phase 3's leaderboard rewrite: extend the shared primitive once,
rather than duplicate query logic per new dimension.
**Alternatives considered**: Dedicated functions like `get_powerplay_batting_stats`
(rejected — exactly the API-explosion pattern the task brief explicitly warned
against, and would have required three near-duplicate implementations plus their own
leaderboard variants).
**Status**: active

## 2026-08-27 — Phase 4: shortened-innings phase policy — no rescaling, no exclusion

**Decision**: Phase boundaries are fixed, absolute `over_number` ranges. A shortened
innings (rain-affected, or any innings that ends early) simply contributes whatever
deliveries it has to whichever phase bucket their `over_number` falls in; there is no
attempt to rescale phase boundaries to a reduced-overs format, and no special-case
exclusion of shortened innings from phase statistics.
**Context / why**: Phase 0's original `ANALYTICS_SPEC.md` draft said phase-based
leaderboards should "exclude non-standard-length innings" by default, hedging against
having to guess a rescaled boundary. Implementing the fixed-boundary approach shows
this hedge was unnecessary: an innings that never reaches `over_number` 15 simply
contributes zero death-over balls, which is already the correct answer and requires no
exclusion logic. Verified with the synthetic fixture's shortened `m4` innings (2
deliveries, both `over_number` 0): it correctly contributes to a powerplay query and
contributes zero, cleanly, to a death-overs query, with no crash or special-casing.
**Impact**: Supersedes the Phase 0 draft's "exclude non-standard-length innings"
language in `docs/ANALYTICS_SPEC.md`. No numbers computed by prior phases change (no
phase statistic was implemented before Phase 4).
**Alternatives considered**: Rescaling phase boundaries proportionally to a
rain-reduced innings length (rejected — the task brief explicitly said "do not derive
phase from cricket-style decimal notation" and, more fundamentally, rescaling would
mean two different `over_number`-to-phase mappings existing simultaneously depending
on innings length, which is a much larger source of confusion than simply reporting
"zero death-over balls" for a chase that never reached over 15); excluding shortened
innings entirely from phase leaderboards (rejected — matches the un-implemented Phase
0 hedge, but "shortened innings must work naturally" was an explicit Phase 4
requirement, and exclusion would silently drop real data such as a rain-shortened
match's powerplay figures, which are still perfectly valid).
**Status**: active

## 2026-08-27 — Phase 4: matchup/search query performance approach

**Decision**: Matchup discovery (`batter_vs_bowlers`, `bowler_vs_batters`,
`most_frequent_matchups`) use single grouped SQL queries, never a per-pair Python
loop — the same fix Phase 3 applied to `batting_leaderboard`/`bowling_leaderboard`
after finding a ~21s per-player-loop leaderboard. Record search
(`ipl_intelligence.analytics.search`) takes a different but equally deliberate
approach: it calls the existing dataset-wide per-innings queries
(`highest_individual_scores`, `best_bowling_figures`, `highest_team_innings_totals`)
with a large internal fetch size (1,000,000, effectively "all"), then applies the
threshold condition in Python.
**Context / why (search's fetch-then-filter approach)**: The real dataset has ~2,500
batting innings and ~2,500 bowling spells total — fetching "all of them" via an
already-existing single grouped query and filtering in Python is both correct (no risk
of a new, untested HAVING-clause SQL bug) and fast (confirmed: `search_batting_innings`
with a real threshold runs in ~0.25s end to end on the full dataset), because the
expensive part (the grouped aggregation over ~295k deliveries) happens once regardless
of how many rows are ultimately returned. This deliberately reuses existing,
already-tested functions rather than writing new near-duplicate SQL for every
threshold combination.
**Measured timings on the full real dataset** (all well under 1s): `batting_leaderboard`
(phase=death + qualification) 0.89s; `bowling_leaderboard` (phase=death + qualification)
0.07s; `most_frequent_matchups` 0.62s; `batter_vs_bowlers` discovery 0.15s;
`search_batting_innings` 0.25s.
**Alternatives considered**: A dedicated SQL query with a `HAVING` clause per search
function (rejected, for now — would be marginally faster at this data scale for no
measured benefit, and duplicates query logic that already exists and is already
tested; per the task brief, "do not add caching infrastructure yet" and implicitly,
don't over-optimize past what the real data volume requires).
**Status**: active — revisit only if the dataset grows enough that "fetch all" stops
being cheap (not the case for a single T20 league's historical ball-by-ball data).

## 2026-08-27 — `dismissals_resolved` has no `batter_id` column — use `player_out_id`

**Decision**: Documented explicitly (and fixed a bug caught during Phase 4
development before it shipped): any query against `dismissals_resolved` that wants
"the batter who was dismissed" must use `player_out_id`, never `batter_id` — that
column does not exist on `dismissals_resolved` (it exists only on
`deliveries_resolved`). `bowler_id` is present directly on both tables.
**Context / why**: While writing `matchups.batter_vs_bowlers`'s dismissal-counting
query, a first draft naively reused the `other_col` variable name ("batter_id") from
the `deliveries_resolved`-oriented code path directly against `dismissals_resolved`,
which would have raised a binder error at query time (caught immediately when
smoke-testing against the real dataset, before any test was written against the buggy
version). Centralized the correct mapping in one helper,
`matchups._dismissals_col(col)`, so this can't be gotten wrong silently in a future
query against `dismissals_resolved`.
**Status**: active — a candidate for a permanent CLAUDE.md rule if a future phase
trips on this same distinction again; not added as a standing rule yet since this is
schema knowledge specific to the `analytics` module's internals, not a cricket
correctness rule of the kind CLAUDE.md's existing rules address.

## 2026-08-27 — Phase 5: phase-numbering discrepancy vs. ROADMAP.md

**Decision**: Phase 5 was implemented per an explicit instruction as "Query Model &
Entity Resolution" — the deterministic structured-query/resolution/validation/routing
layer described in `QUERY_ENGINE_SPEC.md`. `ROADMAP.md`, written in Phase 0, instead
labels this "Phase 6" and reserves "Phase 5" for match-intelligence features (situational
analytics, chase/defend framing, etc.). `ROADMAP.md` itself was intentionally left
unrenumbered — updating it was out of scope for this phase's explicit documentation
list.
**Context / why**: The instruction that opened this phase was unambiguous about scope
and phase number, and superseded the Phase 0 plan for this slot. Silently renumbering
`ROADMAP.md` to match was judged riskier than flagging the discrepancy: a full
renumbering touches every later phase's label and wasn't requested, so it's left for a
future session (or the user) to reconcile deliberately rather than as an unrequested
side effect here.
**Alternatives considered**: Renumber `ROADMAP.md` now to match (rejected — out of
scope, and a good-faith future contributor should be told about the mismatch rather
than have it silently resolved); refuse the instruction and insist on ROADMAP.md's
original Phase 5 (rejected — the instruction was explicit and current).
**Status**: active — flagged to the user in the Phase 5 completion report;
`ROADMAP.md`'s phase labels from "Phase 5" onward should be treated as stale until a
future session reconciles them.

## 2026-08-27 — Phase 5: two justified Phase 3/4 analytics extensions

**Decision**: Made two small, backward-compatible extensions to existing Phase 3/4
analytics code rather than duplicating logic inside `query_engine`:
1. Added `ascending: bool | None = None` to `batting_leaderboard`
   (`analytics/batting.py`) and `bowling_leaderboard` (`analytics/bowling.py`).
   `None` preserves each function's prior default behavior exactly (descending for
   batting; metric-dependent for bowling), so a `Ranking.direction` on a
   `StructuredQuery` can override sort order without `query_engine` reimplementing the
   sort itself.
2. Promoted each function's previously-private valid-metric set to a public
   module-level constant: `BATTING_LEADERBOARD_METRICS`, `BOWLING_LEADERBOARD_METRICS`
   (and `matchups._MATCHUP_METRICS` → public `MATCHUP_METRICS`). `normalize.py`
   imports these directly so the query engine's metric validation can never drift from
   what the target analytics function actually supports.
**Context / why**: CLAUDE.md rule 14 forbids reimplementing derived logic outside its
owning module; the query engine needed both a direction override and a real
source-of-truth metric list, and copying either into `query_engine` would have created
exactly the kind of second, driftable definition CLAUDE.md warns against.
**Alternatives considered**: Hardcode a duplicate metric set/direction table inside
`normalize.py`/`registry.py` (rejected — violates rule 14 and would silently drift the
first time a metric was added to one leaderboard function but not the copy).
**Verification**: Full existing test suite (219 tests, pre-Phase-5 baseline) re-run
after both changes with no regressions — both extensions are additive and only take
effect when the new optional parameter is explicitly passed.
**Status**: active

## 2026-08-27 — Phase 5: team abbreviation policy

**Decision**: `resolution.TEAM_ABBREVIATIONS` maps common short forms (`CSK`, `MI`,
`KKR`, ...) to team names, but abbreviations that were/are used for more than one
historically distinct franchise under the existing "never merge renamed franchises"
identity policy — `RCB` (Royal Challengers Bangalore vs. Bengaluru) and `DC` (Delhi
Capitals vs. Deccan Chargers) — always resolve `AMBIGUOUS`, listing every candidate,
rather than picking the most recent or most common one.
**Context / why**: Silently picking one would be exactly the kind of guess this phase's
"ambiguity is first-class" requirement forbids, and would contradict the team-identity
policy already established in Phase 3 (distinct `team_id`s per era, never merged).
**Alternatives considered**: Default to the most recent era (rejected — silently wrong
for any historical query about the earlier era, e.g. "RCB's record in 2010"); require
the full team name always (rejected — unnecessarily strict for the many unambiguous
abbreviations, which resolve cleanly).
**Status**: active

## 2026-08-27 — Phase 5: player resolution surname/first-initial algorithm

**Decision**: `resolution.resolve_player` matches in three steps — exact
name/alias match, then surname (last token) match, then (only if the surname match is
itself ambiguous and the input has more than one token) narrowing by first-initial. No
fuzzy/edit-distance matching was added.
**Context / why**: Confirmed by direct inspection of the real dataset that this is
necessary, not speculative: two distinct real players share the surname "Kohli" ("T
Kohli" and "V Kohli") and two distinct real players share both surname *and* first
initial under "Sharma" ("R Sharma" and "RG Sharma"). "Virat Kohli" must resolve
cleanly to "V Kohli" (first-initial narrowing succeeds), while bare "Kohli" and bare
"Sharma" must both correctly stay `AMBIGUOUS` (the first because there's no
disambiguating token at all; the second because first-initial narrowing can't separate
two candidates that already share that initial) — this is a genuine, defensible
resolution limit given the real data, not a bug. Test/example queries in this phase
that need "Rohit Sharma" specifically use the exact name "RG Sharma" rather than
relying on any further narrowing. The task brief conditioned adding fuzzy matching on
an existing dependency-policy justification; CLAUDE.md rule 8 forbids adding a
dependency ("difflib"/a fuzzy-matching library) without a demonstrated need, and exact +
surname + first-initial matching already satisfies every resolution case this phase
specifies.
**Alternatives considered**: Edit-distance/fuzzy matching (rejected — no demonstrated
need per rule 8, and would risk silently matching the *wrong* real player rather than
correctly reporting ambiguity); resolve ambiguity by "most capped"/most-recent player
(rejected — an unjustified, silent guess of exactly the kind this phase forbids).
**Status**: active

## 2026-08-27 — Phase 5: `QueryResult.data` left untyped

**Decision**: `QueryResult.data: object | None` is deliberately not a discriminated
union of every possible analytics result type (`BattingStats | BowlingStats |
list[Matchup] | ...`).
**Context / why**: Every concrete result type already exists as a typed Pydantic model
in `analytics.models`/the individual analytics modules — a discriminated union on
`QueryResult` would duplicate those types for no behavioral benefit, since a caller
that knows which `QueryIntent`/`stat_type` it asked for already knows what shape `data`
will be (and `canonical_query` on the same `QueryResult` records exactly what ran).
Pydantic v2's `arbitrary_types_allowed` is set on the model to permit this.
**Alternatives considered**: A full discriminated union keyed on `intent`/`stat_type`
(rejected — significant duplication for a benefit only a fully-generic, intent-blind
caller would need, which doesn't exist yet); returning a plain untyped `dict`
(rejected — would throw away the real Pydantic model's own validation/typing that the
routed analytics function already produced).
**Status**: active

## 2026-08-28 — Phase 6: `MATCHUP_DISCOVERY` intent added to Phase 5's model/registry

**Decision**: Added a new `QueryIntent.MATCHUP_DISCOVERY` (with a `DiscoveryRole`
enum and a `discovery_role` field on `StructuredQuery`/`CanonicalQuery`) routing to
`analytics.matchups.batter_vs_bowlers`/`bowler_vs_batters` -- e.g. "which bowlers
dismissed batter X most."
**Context / why**: Both underlying analytics functions have existed since Phase 4, but
Phase 5's registry only wired 7 intents, none of which covered "ranked opponents for
one fixed player." Phase 6's brief lists "Who dismissed Rohit most?" as a required
natural-language example, conditioned explicitly on "if that Phase 4/5 capability
already exists" -- since the *analytics* capability already existed and only the Phase
5 routing was missing, this qualified as the "smallest justified correction" the brief
explicitly permits, not new analytics logic.
**Alternatives considered**: Decline to support this phrasing as "unsupported"
(rejected -- the capability is real and already implemented in Phase 4; declining it
would be an arbitrary gap, not principled scope discipline like declining "clutch");
overload the existing `MATCHUP` intent with an optional "rank instead of look up
one pair" flag (rejected -- conflates two different operations with different required
fields and return shapes, `Matchup` vs. `list[Matchup]`).
**Status**: active

## 2026-08-28 — Phase 6: player-scoped record search

**Decision**: `registry._handle_record_search` now threads `query.player_id` into
`AnalyticsFilters` when (and only when) `search_target` is `batting_innings` or
`bowling_innings` (`registry._SEARCH_TARGETS_WITH_PLAYER_SCOPE`).
**Context / why**: `analytics.matches.highest_individual_scores`/`best_bowling_figures`
(which the search functions call) already accepted `filters.player_id` since Phase 3 --
the gap was Phase 5's `_handle_record_search` never passing it through, so a query like
"Kohli innings above 100" (a required Phase 6 example) had no way to scope the search
to one player. `team_totals`/`successful_chases`/`match_aggregate_runs` searches have
no player dimension and would raise (`build_where` requires a `player_col`, which those
queries don't have) if `player_id` were set -- the fix is scoped to exactly the two
search targets that support it.
**Alternatives considered**: Always pass `player_id` through unconditionally (rejected
-- would raise a `ValueError` for the three team/match-level search targets the moment
a query happened to carry an unrelated resolved `player` field); add player-scoping as
a new parameter path bypassing `AnalyticsFilters` (rejected -- `AnalyticsFilters.
player_id` already exists and is exactly the right mechanism, per CLAUDE.md rule 14's
"use the existing filter object, don't invent a parallel one").
**Status**: active

## 2026-08-28 — Phase 6: deterministic pattern-matching architecture, not a framework

**Decision**: `ipl_intelligence.nlu` is a fixed pipeline of generic slot extraction
(`nlu/slots.py`) followed by an ORDERED LIST of small, independent "family" functions
(`nlu/rules.py`), each either returning a candidate `StructuredQuery` or declining.
Normalization, regex, and hand-authored controlled-vocabulary tables (`nlu/vocab.py`)
only -- no NLP library, no embeddings, no LLM call, no dynamic
plugin/rule-registration framework.
**Context / why**: The brief explicitly required "avoid one giant unreadable if/elif"
and "avoid heavy NLP frameworks unless clearly necessary," and separately established
(Phase 5) a "deliberately not a plugin framework" precedent for `registry.py`. An
ordered list of pure functions gives the same readability/testability benefit a
plugin framework would, without the indirection: each family is independently unit
tested (`tests/unit/test_nlu_rules.py`), and adding a new supported phrasing means
adding one function to a list, not registering a new abstraction.
**Alternatives considered**: A generic slot-filling grammar/DSL (rejected -- more
machinery than 20-odd question families warrant, and harder to reason about which
rule fired for a given input than an ordered list); a lightweight NLP library
(spaCy-style POS tagging) for entity span detection (rejected -- no demonstrated need
per CLAUDE.md rule 8; regex spans bounded by connector words/controlled phrases already
satisfy every required example, and Phase 5's real resolvers are the actual source of
truth for whether a span is a valid entity, not this layer).
**Status**: active

## 2026-08-28 — Phase 6: leaderboard phrases are a controlled, named vocabulary

**Decision**: `nlu.vocab.LEADERBOARD_PHRASES` is a fixed, hand-authored list mapping
exact phrases (e.g. `"best death over hitters"`) to an explicit `(stat_type, metric,
implied_phase)` tuple. There is no generic "best X" -> formula translator.
**Context / why**: The brief explicitly requires "translate vague words such as `best`
only when an existing deterministic metric mapping is explicitly defined" and "never
invent a subjective ranking formula." Composite phrases naming a phase (e.g. "best
death over hitters" -> strike_rate at the death) are matched *before* the generic
phase-word stripper runs, specifically so a phrase like this is recognized whole
instead of being shredded into "best hitters" (unrecognizable) plus a separately
extracted "death" phase that the phrase-matcher would then miss.
**Alternatives considered**: Strip phase words first, unconditionally, then match the
metric phrase against what's left (rejected -- breaks every phrase that names a phase
inline, e.g. "best death over hitters" -> "best hitters", which matches nothing);
infer a metric from "best"/"hitters"/"bowler" via a generic heuristic instead of a
named table (rejected -- exactly the "invented ranking formula" the brief forbids).
**Status**: active

## 2026-08-28 — Phase 6: Hinglish support scope

**Decision**: `nlu`'s Hinglish support is five fixed, literal-token regex patterns
(`nlu/rules.py`'s `_HI_*` patterns) covering exactly the five example questions the
brief lists, gated by a small marker-word check (`vocab.HINGLISH_MARKERS`) so these
never risk matching English text. No Hindi grammar, word-order handling, or
translation is attempted beyond these literal phrasings.
**Context / why**: The brief explicitly says "add lightweight support... because this
is a realistic interaction style" but also explicitly forbids "full Hindi NLP" and
introducing translation APIs/LLMs. Five controlled, testable patterns satisfy the
requirement without overreaching into general Hindi understanding the brief doesn't
ask for and this project has no infrastructure for.
**Alternatives considered**: A token-substitution pretranslator (replace Hindi
particles like "ne"/"me"/"ko" with English equivalents, then run the English rules)
(rejected -- Hindi word order (SOV) doesn't rearrange into valid English phrase order
via simple substitution; the five example sentences alone would still need
special-casing, so a "generic" pretranslator would be no simpler and harder to reason
about than five direct patterns).
**Status**: active

## 2026-08-28 — Phase 6: team nickname words feed Phase 5's real resolver, not a second one

**Decision**: `nlu.vocab.TEAM_NICKNAME_WORDS` maps common city names ("chennai" ->
"csk", "bangalore"/"bengaluru" -> "rcb", ...) used only to normalize the text handed to
Phase 5's real `resolve_team` before calling it (in `_try_vs_clause`) -- the same
pattern `query_engine.normalize.METRIC_ALIASES` already established for metric words.
**Context / why**: `resolution.resolve_team` (Phase 5) only does exact-name and
abbreviation matching, not substring matching (unlike venues) -- "Chennai" alone
doesn't exactly match "Chennai Super Kings," so "Kohli record against Chennai" (a
required Phase 6 example) would otherwise fail to resolve. Mapping the nickname word
onto the exact abbreviation string Phase 5 already accepts, and still deferring
entirely to Phase 5 for the actual id lookup, keeps this from becoming a second
resolver (this phase's explicit "do NOT build a second player/team/venue resolver"
constraint) -- notably, "bangalore"/"delhi" still correctly surface as `AMBIGUOUS_TEAM`
via Phase 5, since their mapped abbreviations ("rcb"/"dc") are themselves ambiguous
across historically renamed franchises.
**Alternatives considered**: Extend `resolve_team` itself with substring matching
(rejected -- a real Phase 5 change beyond this phase's "smallest justified
correction" scope, and would change Phase 5's own resolution semantics/tests for every
caller, not just `nlu`); hardcode `"chennai"` to resolve directly to a specific
`team_id` inside `nlu` (rejected -- that *would* be a second resolver, bypassing Phase
5's real identity table and its ambiguity handling).
**Status**: active

## 2026-08-29 — Phase 7: anthropic SDK is an optional dependency

**Decision**: `anthropic` is declared under `[project.optional-dependencies].ai` in
`pyproject.toml`, not in core `dependencies`. `ai/anthropic_provider.py` imports it
lazily inside `AnthropicProvider.__init__`, not at module import time.
**Context / why**: This phase's brief is explicit that "if no API key is configured,
the deterministic Phase 6 system must still remain usable" -- that requirement is
stronger than just "don't crash at runtime," it means the whole package must stay
importable/installable without the AI stack. A core dependency would force every
deterministic-only install (including CI running the Phase 0-6 suite) to pull in an
HTTP client stack it never uses; a lazy import inside the one class that needs it
keeps `ipl_intelligence.ai` itself importable (for `FakeProvider`,
`tool`/`agent`/`session` modules, all of which are used by tests with zero network
dependency) even on a machine that never ran `pip install -e ".[ai]"`.
**Alternatives considered**: A core dependency (rejected -- violates CLAUDE.md rule 8
and the phase's explicit no-key requirement); a fully hand-rolled HTTP client instead
of the official SDK (rejected -- reinvents request signing/streaming/error handling
the SDK already gets right, for no benefit).
**Status**: active

## 2026-08-29 — Phase 7: `MATCHUP_DISCOVERY` reused as-is; no new tool-only capability added

**Decision**: The agent's tool set (`ai/tools.py`) is exactly one tool per registered
`query_engine.registry.OPERATIONS` entry (8 tools, including Phase 6's
`MATCHUP_DISCOVERY`) -- no new `QueryIntent`, and no `match_lookup` tool despite the
brief listing "match lookup" as a *possible* capability.
**Context / why**: The brief explicitly says "Use the actual Phase 5 capability
registry as the source of truth" and "prefer a single capable deterministic operation
when one already exists" over inventing new ones. `analytics.matches.get_match` exists
but was never registered as a Phase 5 `QueryIntent` (Phase 5 only routes structured
statistical queries, not raw match lookups by id) -- adding one now would be new
capability surface introduced speculatively ("might be useful for the agent"), which
CLAUDE.md rule 8 and this phase's "reuse Phase 5/6 instead of replacing them" both
caution against without a demonstrated need. None of the required real-data validation
questions need it.
**Alternatives considered**: Add a `match_lookup` tool anyway, since the brief mentions
it as "possible" (rejected -- no demonstrated need, and the brief's own qualifier
"possible capabilities include" is explicitly a menu, not a requirement list; the
required list is the 12 real-data scenarios, none of which need it).
**Status**: active

## 2026-08-29 — Phase 7: grounding is a heuristic warning, not a hard filter

**Decision**: `agent._grounding_warnings` extracts 2+ digit numbers from the AI's final
answer and flags (via `AgentResponse.warnings`) any that don't appear in the
stringified tool evidence, or flags the whole answer if it contains a number but no
tool was called at all. It does not block, rewrite, or reject the answer.
**Context / why**: True grounding enforcement (verifying every factual claim in
free-form model prose against structured data) is a hard, open problem beyond this
phase's scope -- the system prompt (`ai/prompts.py`) is the primary enforcement
mechanism (explicit rules against inventing statistics), and this heuristic is a
secondary, structural safety net that makes an ungrounded claim *visible and
testable* (see the hallucination-boundary tests in
`tests/unit/test_ai_agent_orchestration.py`) rather than silently trusted. Hard-blocking
on any unmatched number would produce false positives constantly (innings counts,
years, list positions, anything the model legitimately restates in different phrasing
or arithmetic) and would be worse than a visible warning.
**Alternatives considered**: No grounding check at all (rejected -- the brief
explicitly asks for hallucination-boundary test coverage, which needs something
observable to assert on); a hard filter that strips/rejects ungrounded numbers
(rejected -- high false-positive rate, and silently mangling the model's prose is its
own kind of untrustworthy behavior).
**Status**: active

## 2026-08-29 — Phase 7: two Phase 6 parser corrections (name-plausibility guards)

**Decision**: Three Phase 6 `nlu/rules.py` families (`_try_compare`,
`_try_player_at_venue`, `_try_vs_clause`) now reject a captured span that doesn't
"look like a name" (`_looks_like_a_name` -- short, alpha-ish, no common grammatical/
qualifier words like "at"/"their"/"peaks") instead of accepting whatever text a greedy
regex captured. Separately, the `"why"` unsupported-concept keyword was narrowed to
`"why did"/"why does"/"why was"/"why is"/"why has"`.
**Context / why**: Both were real Phase 6 bugs, surfaced by this phase's required
example "Compare Kohli and Rohit at their peaks" and "Find me one of Rohit's best IPL
innings and explain **why** it stands out statistically": the compare/venue/vs-clause
families were greedily accepting trailing qualifier phrases as literal player/venue
names (e.g. `player_at_venue(player="compare kohli and rohit", venue="their peaks")`),
and the bare substring `"why"` matched inside "explain **why** it stands out" -- a
request for statistical explanation, not a causal "why did X happen" question -- and
incorrectly short-circuited it to `UNSUPPORTED` before the agent ever got a chance to
answer it with real tool evidence. Both are the "smallest justified correction" this
phase's brief explicitly permits ("if an earlier API requires a small correction,
prove the need with a test and make the minimum change") -- they make Phase 6 correctly
decline (fall through to `MALFORMED`, which Phase 7 then routes to AI) instead of
silently mis-parsing, which is a strict improvement to Phase 6 on its own terms, not
just a Phase 7 workaround.
**Alternatives considered**: Handle this entirely in Phase 7 by re-validating/
overriding Phase 6's output (rejected -- would duplicate name-plausibility logic
outside its owning module, and CLAUDE.md rule 14's "don't reimplement elsewhere"
spirit applies); leave `"why"` as a bare substring match (rejected -- confirmed false
positive against a required Phase 7 example question, not a hypothetical).
**Status**: active

## 2026-08-30 — Phase 8: Plotly chosen for interactive charts; Kaleido kept optional

**Decision**: `plotly` (graph_objects) is a core dependency; `kaleido` (static
PNG/SVG/PDF export via `fig.write_image`) is an optional extra
(`pyproject.toml`'s `viz-static`), and `plotly_renderer.write_static_image` catches
any exception and returns `False` rather than raising.
**Context / why**: The brief asked to prefer Plotly for interactive analytical charts
"unless repository/environment evidence suggests a better choice" -- nothing in this
repo suggested otherwise, and Plotly's `graph_objects` API (confirmed current via
`https://plotly.com/python/creating-and-updating-figures/` against the installed
plotly 7.0.0: `go.Figure`, `add_trace`, `update_layout`, `write_html`, `to_json` are
all unchanged) gives both a fully interactive HTML output and a structured
`to_dict()`/`to_json()` escape hatch without adding a second charting library. Kaleido
v1+ requires a local Chrome/Chromium install (confirmed via
`https://plotly.com/python/static-image-generation-changes/`) -- a real environment
dependency this project has no guarantee of everywhere, so static export is kept
strictly secondary per the brief's explicit "do not let optional static-export
dependencies block the implementation" instruction. (Static export was verified
working in this development sandbox, which happens to have Chrome available.)
**Alternatives considered**: Matplotlib for everything (rejected -- static-only,
loses the interactive exploration and hover-evidence requirement); Dash or a small
web framework to serve charts (rejected -- explicitly forbidden by this phase's
brief: "do not introduce Dash or a full web framework just to display charts"); a
hand-rolled SVG-only chart library (rejected -- reinvents axis/legend/hover rendering
Plotly already does well, for every chart type this phase needs, not just the
diagrams SVG is genuinely better suited for).
**Status**: active

## 2026-08-30 — Phase 8: `VisualizationSpec` is a provider-independent contract, not a Plotly wrapper

**Decision**: `visualization.spec.VisualizationSpec`/`DataSeries`/`SeriesPoint`/
`Annotation`/`ReferenceLine` use only chart-library-neutral concepts (a `kind` string,
`x`/`y` values, an `axis` string for dual-axis, a `meta` dict for hover evidence) --
no Plotly type or parameter name appears anywhere outside `plotly_renderer.py`, the
one module that imports Plotly.
**Context / why**: The brief is explicit that "the future React frontend may render
the same visualization specification using a JavaScript chart library" -- tying the
analytical contract to Plotly's own object model would defeat that. Every
`VisualizationSpec` is a plain Pydantic model, JSON-serializable via `model_dump_json`
with no Plotly objects inside it (verified: `report.py` writes each spec straight to
`<spec_type>.json` alongside the HTML report).
**Alternatives considered**: Build `go.Figure` objects directly in `builders.py` and
have `report.py` introspect them for a JSON export (rejected -- couples the analytical
layer to Plotly's object model, and makes "what does this chart actually show"
untestable without importing Plotly in every builder test).
**Status**: active

## 2026-08-30 — Phase 8: collapse detection is a sliding-window scan, not a fixed lookup

**Decision**: `match_intelligence.collapses.detect_collapses` scans every wicket index
as a candidate collapse start, growing/shrinking the window to find the largest
run of consecutive wickets satisfying the caller's `CollapseCriteria`
(`min_wickets`/`max_runs`/optional `max_legal_balls`), returning every
non-overlapping qualifying window found (an innings can have more than one).
**Context / why**: The brief explicitly forbids treating one threshold as "universal
cricket truth" and requires configurable criteria -- a fixed single-pass check (e.g.
"do the last N wickets fit the criteria") would miss collapses not anchored at the
innings' most recent wicket, and would only ever report zero or one collapse per
innings even when a match genuinely has two separate collapses. The sliding scan is
still cheap (at most `wickets²` comparisons, and real innings have at most 10
wickets) and was verified against a real match with exactly one hand-confirmed
collapse (SRH vs RCB, 2017-04-05, match `1082591`: RCB 154/5 -> 172 all out) and a
synthetic fixture with a hand-computed 2-wickets-for-2-runs stretch.
**Alternatives considered**: A single fixed-position check (rejected -- as above,
misses non-final collapses and can't report multiple); a truly maximal/overlapping
report of every qualifying sub-window (rejected -- would report highly redundant,
nested collapse events for the same underlying stretch, adding noise rather than
evidence).
**Status**: active

## 2026-08-30 — Phase 8: `cricket_notation_value_to_legal_balls` added to `rules.overs`

**Decision**: Added the inverse of `legal_balls_to_cricket_notation` to
`ipl_intelligence.rules.overs` -- converts a value already stored in cricket
over-notation as a float (confirmed the case for `Innings.target_overs`/
`innings_state.target_overs`, e.g. `9.2` meaning 9 completed overs + 2 balls, not 9.2
decimal overs) back into a legal-ball count.
**Context / why**: `match_intelligence.pressure`/`state.build_over_states` need "legal
balls remaining in a (possibly D/L-revised) chase," which requires converting
`target_overs` to legal balls -- and CLAUDE.md rule 14 forbids reimplementing
over-notation logic outside `rules.overs`. Verified against a real D/L match (`
1082648`): revised target `48` off `target_overs=6.0`, i.e. 36 legal balls -- matches
`innings_state.legal_balls_bowled` for that (D/L-shortened) chase innings exactly.
**Alternatives considered**: Compute `int(target_overs) * 6 + round((target_overs %
1) * 10)` inline wherever needed (rejected -- exactly the "reimplement over-notation
logic outside its owning module" CLAUDE.md rule 14 forbids, and this project already
has a `rules.overs` module that is the designated single source of truth for every
over-notation conversion).
**Status**: active

## 2026-08-30 — Phase 8: turning-point candidate kinds implemented (6 of the brief's example list)

**Decision**: `match_intelligence.turning_points` implements exactly six candidate
kinds -- `collapse`, `acceleration`, `slowdown`, `wicket_cluster`,
`high_impact_partnership`, `required_rate_spike` -- each a direct composition of an
already-detected collapse/swing/partnership/pressure event. The brief's example list
also named `major_wicket`, `exceptional_over`, and `chase_recovery`.
**Context / why**: The brief's own framing is "candidates MAY include" (a menu, not a
mandatory checklist), and each of the three omitted kinds is already substantially
covered by an implemented one at comparable evidentiary strength: an "exceptional
over" is what `acceleration`/`slowdown` (window size 1) already surfaces; a
"major_wicket" that meaningfully changes the match is what `wicket_cluster`/
`collapse`/the ending of a `high_impact_partnership` already capture; a
"chase_recovery" is the mirror image of `required_rate_spike` (a falling required
rate) and would need its own separate detector for genuinely new value. Implementing
three more thinly-evidenced kinds to hit a round number was judged lower value than
keeping six kinds each backed by a real, already-tested detector.
**Alternatives considered**: Implement all nine named kinds (rejected -- three would
either duplicate an existing kind's evidence under a new label, or need meaningfully
new detection logic not otherwise required by this phase's completion criteria);
implement only the kinds with a chase-innings target (rejected -- `collapse`/
`acceleration`/`slowdown`/`wicket_cluster`/`high_impact_partnership` all apply to
either innings, correctly).
**Status**: active -- a future phase can add `chase_recovery` (or any other kind) the
same way, without redesigning this module.

## 2026-08-30 — Phase 8: `MatchIntelligence`'s own visualization recommendations stay self-contained

**Decision**: `MatchIntelligence.visualization_recommendations` is populated by a
small, private function inside `match_intelligence/match.py` (`_recommend`) using only
match-intelligence-shaped facts (has a chase? any partnerships? any collapses under
the default criteria?) -- it does NOT import from `visualization`. The general,
result-type-keyed recommender for Phase 3/4 analytics results (player comparison,
leaderboard, matchup, ...) lives separately in `visualization.recommender.recommend`,
which reads `MatchIntelligence.visualization_recommendations` back out when given a
`"match_intelligence"` result type rather than recomputing it.
**Context / why**: `visualization` already depends on `match_intelligence` (its chart
builders consume `MatchIntelligence`/`OverState`/`Partnership`, etc.) -- if
`match_intelligence` also imported `visualization` to fill this one field, the two
packages would depend on each other, which `ARCHITECTURE.md`'s one-directional
dependency rule forbids introducing anywhere in this codebase. Keeping the
match-intelligence-specific recommendations self-contained (just `spec_type`/`title`/
`reason` strings, no chart-building logic) avoids the cycle while still satisfying the
brief's "MatchIntelligence... should provide... visualization recommendations"
requirement.
**Alternatives considered**: Have `visualization.recommender` compute the
match-intelligence recommendations too, and have `match.py` call it (rejected --
creates the exact `match_intelligence <-> visualization` cycle above); merge
`match_intelligence` and `visualization` into one package (rejected -- conflates "what
happened in this match" with "how to chart it," which the brief's own pipeline
diagram keeps as two explicit, separate stages).
**Status**: active

## 2026-08-30 — Phase 8: fixed a horizontal-bar x/y swap bug in the Plotly renderer, caught by real-data visual inspection

**Decision**: Fixed `plotly_renderer._trace_for_series`: for a horizontal
(`orientation="h"`) bar series, `go.Bar(x=xs, y=ys, orientation="h", ...)` -- NOT
`go.Bar(x=ys, y=xs, ...)`, which an earlier version of this function used.
**Context / why**: `spec.SeriesPoint` deliberately stores the numeric value in `x` and
the category label in `y` for a horizontal-bar series (see its docstring) --
Plotly's own `orientation="h"` convention already expects `x`=bar length (numeric),
`y`=category, so no swap is needed at all; the swap was a bug, not a translation this
renderer needed to perform. It produced a chart that LOOKED plausible (bars rendered,
axes had titles) but put player names on the numeric axis and run values on the
categorical axis -- every unit test that only checked `fig.data[0].orientation ==
"h"` passed anyway, because the bug never touched orientation. Caught only by this
phase's required real-data visual inspection step (rendering an actual leaderboard
chart from `data/processed/ipl.duckdb` and looking at it), not by the automated test
suite -- a new regression test (`test_render_horizontal_bar_does_not_swap_x_and_y`)
now asserts the actual trace `x`/`y` values, not just the orientation flag, and this
incident is recorded in `TESTING_STRATEGY.md` as the reason that test exists.
**Status**: active (fixed) -- see `tests/unit/test_visualization_renderer_recommender.py`.

## 2026-08-30 — Phase 8: `outputs/` is gitignored, regenerable-only

**Decision**: `outputs/visualizations/` and `outputs/matches/<match_id>/` (charts,
match reports, spec JSON) are git-ignored (`outputs/*` with `!outputs/.gitkeep`) --
identical policy to `data/processed/` (Phase 1) and consistent with the brief's
"generated outputs should normally be ignored by Git."
**Context / why**: Every file under `outputs/` is fully regenerable from
`data/processed/ipl.duckdb` via `python -m ipl_intelligence.visualization`, so
committing them would just be a large, stale binary/HTML diff on every regeneration
with no informational value the source data and code don't already provide.
**Status**: active

## 2026-08-31 — Phase 7.1: OpenAI as a second provider

**Decision**: Added `ai/openai_provider.py` (`OpenAIProvider`, backed by OpenAI's
Responses API -- the current-generation API OpenAI recommends over the legacy Chat
Completions API, confirmed via `https://developers.openai.com/api/docs/guides/
migrate-to-responses`) as a second concrete `AIProvider`, alongside the existing
`AnthropicProvider`. `ai/config.resolve_provider_choice()` auto-selects whichever
provider has a configured API key (`ANTHROPIC_API_KEY` preferred if both are set,
matching the original Phase 7 default; `IPL_AI_PROVIDER` forces an explicit choice).
`create_agent` uses this instead of only ever checking for an Anthropic key.
**Context / why**: The user does not have Anthropic API access (no purchased key) but
does have an OpenAI key, and asked for the agent to work with it. `provider.
AIProvider` was already designed in Phase 7 as a small, provider-independent
protocol specifically so a second implementation wouldn't require touching the agent,
tools, or routing logic -- this is exactly that: one new file plus a provider-choice
function, no change to `agent.py`'s routing/orchestration logic itself. Verified
end-to-end against the user's real OpenAI account: the request reached OpenAI
successfully (correct model name, correct Responses API request shape accepted by
the API) and failed only on account credit balance (`insufficient_quota` -- a
billing issue on the user's account, not a code defect), which is genuine
confirmation the integration itself is correct.
**A real robustness gap this surfaced and fixed**: `Agent._run_ai` had no handling for
a provider call raising an exception (rate limit, auth, network) -- it would crash the
whole `ask()` call. Fixed: `provider.complete(...)` is now wrapped in `try/except`,
returning `Route.BLOCKED` with the real error message relayed plainly (never hidden,
never silently retried) and whatever tool evidence was already gathered preserved --
the same "explain, don't crash" pattern already used for "no provider configured."
Regression test: `test_provider_call_failure_is_relayed_not_raised`
(`tests/unit/test_ai_agent_orchestration.py`), using a `_RaisingProvider` test double
so the suite doesn't depend on a real (or real-but-uncredited) API account.
**Alternatives considered**: A generic multi-provider framework (e.g. LiteLLM or
similar) (rejected -- CLAUDE.md rule 8 forbids an unjustified dependency, and the
brief for the original Phase 7 work explicitly said "do not build an unnecessary
multi-provider framework"; the existing `AIProvider` protocol already *is* the
minimal abstraction needed, so adding a heavier framework on top would be pure
duplication); making Anthropic a hard requirement and telling the user to purchase
access (rejected -- the whole point of the provider abstraction is to not force one
vendor).
**Status**: active

## 2026-09-01 — Phase 9: OpenAI as the default provider

**Decision**: `ai/config.resolve_provider_choice()`'s auto-detection order flipped:
OpenAI is now preferred over Anthropic when both API keys happen to be present
(previously Anthropic was preferred, from Phase 7's original default). No other
change -- `AnthropicProvider` is untouched and fully supported, still selectable via
`IPL_AI_PROVIDER=anthropic` or by only setting `ANTHROPIC_API_KEY`.
**Context / why**: Explicit instruction that "the project has switched from Anthropic
API to OpenAI API." This is a one-line ordering change in one function
(`resolve_provider_choice`), not a rewrite -- Phase 7's provider abstraction was
already designed so a preference change never touches `agent.py`, the tool
architecture, or either provider implementation, and neither provider was broken or
Anthropic-specific-assumption-laden enough to need any cleanup beyond this. In this
project's actual working environment only `OPENAI_API_KEY` is set, so this ordering
change doesn't alter today's runtime behavior -- it only changes the *documented,
tested default* for an environment where both happen to be configured.
**Alternatives considered**: Remove `AnthropicProvider` entirely (rejected -- the
brief explicitly says "do NOT rewrite working provider code merely because of this
instruction," and a provider abstraction that only supports one vendor defeats its
own purpose); leave Anthropic preferred and just document that OpenAI is "also
supported" (rejected -- doesn't reflect the explicit "switched to OpenAI"
instruction as the new default).
**Status**: active

## 2026-09-01 — Phase 9: stale unsupported-concept keywords removed

**Decision**: Removed `"momentum"`, `"turning point"`, `"partnership"`, `"collapse"`,
`"pressure"` from `nlu.vocab.UNSUPPORTED_CONCEPTS`. `"clutch"` and the `"why
did"/"why does"/"why was"/"why is"/"why has"` causal-question keywords remain.
**Context / why**: All five removed entries were written in Phase 6/7, before Phase
8's `match_intelligence` (collapse/partnership/turning-point/pressure detection) and
Phase 9's investigation family existed -- they were accurate when written, but by
Phase 9 they were flatly false (the capabilities they named as "not implemented" had
been implemented for a full phase already) and were actively misclassifying real,
now-supported questions. Caught concretely: Phase 9's new investigation patterns for
"Why did RCB lose this match?" and "What was the turning point of the match?" were
implemented and tested working, but two EXISTING Phase 7 tests in
`tests/unit/test_nlu_rules.py::test_unsupported_concepts` still asserted these exact
questions were `UNSUPPORTED` -- a real regression the test suite caught immediately,
not a hypothetical. (Both new investigation patterns are tried before the
unsupported-concept fallback check regardless, so this bug was latent rather than
currently reachable for those two exact phrasings -- but any OTHER phrasing
mentioning "collapse"/"partnership"/"turning point"/"pressure" that didn't match a
specific pattern would still have been wrongly rejected as a named "not implemented"
capability, which is now fixed.)
**Alternatives considered**: Leave the stale entries and just let the new investigation
patterns pre-empt them (rejected -- doesn't fix the latent misclassification for any
other phrasing using those words, and leaves permanently false documentation in the
codebase); update the two existing Phase 7 tests without removing the stale keywords
(rejected -- would silence the specific regression the tests caught without fixing the
underlying inaccuracy).
**Status**: active

## 2026-09-01 — Phase 9: "where did the chase go wrong" moved from Phase 8's raw match-intelligence family to the investigation family

**Decision**: Removed the `chase_analysis` pattern (`"where did the chase go wrong in
match X"`) from `nlu.rules._MATCH_INTELLIGENCE_PATTERNS` (which routed to Phase 8's
raw `get_chase_analysis` tool -- a flat list of `ChasePressurePoint`s) and added it to
the new investigation family instead, where it now produces a full `CHASE_ANALYSIS`
investigation (synthesized conclusion, ranked findings, evidence, visualization
recommendations).
**Context / why**: This exact phrase appears in Phase 9's own required example list,
explicitly asking for interpretation ("where did it go wrong"), not a raw data dump --
the investigation-shaped answer is strictly more complete and useful for this
phrasing, and having two families compete for ownership of the same exact string
would be confusing and untestable (which one "wins" would depend on which family
happens to run first). Phase 8's `get_chase_analysis` tool itself is unchanged and
still directly reachable (by the AI tool loop, or via a differently-worded
match-intelligence request) for a caller that specifically wants the raw per-over
pressure data rather than a synthesized investigation.
**Status**: active

## 2026-09-01 — Phase 9: a real bug -- loss analysis didn't check for a Super-Over-resolved tie

**Decision**: Added `eliminator_winner: str | None` to `match_intelligence.models.
MatchIntelligence` (populated from `Match.eliminator_winner`, already read by
`analytics.matches.get_match` but previously discarded by `match_intelligence.match.
build_match_intelligence`) and `investigation.rankings.effective_winner`/
`effective_loser`, which apply the exact "a Super-Over-resolved tie counts as a win
for `eliminator_winner`" policy Phase 3 already established for team win/loss records
(`docs/ANALYTICS_SPEC.md` "Phase 3: team match-result policy") to Phase 9's loss
analysis. `build_loss_analysis` now also explicitly checks: if an explicitly-given
`team_focus` is actually the (possibly Super-Over-resolved) winner, it returns an
honest correction instead of fabricating a loss narrative.
**Context / why**: Found by real-data testing (match `1082625`, Gujarat Lions vs
Mumbai Indians, tied in regulation, resolved by a Super Over won by Mumbai Indians):
asking "Why did Mumbai Indians lose match 1082625?" produced a full, fluent-sounding
loss analysis for a team that had actually WON the match. The root cause: `mi.winner`
(Cricsheet's raw `Match.winner`) is null for every regulation tie regardless of
Super-Over resolution -- `build_loss_analysis`'s `_losing_team` helper treated
`mi.winner is None` as "no winner, so no basis to identify a loser," which is correct
ONLY for a genuinely unresolved tie/no-result, and separately never validated an
explicitly-given `team_focus` against the actual result at all. This is exactly the
kind of "obvious unsupported claim" this phase's grounding requirement exists to
prevent, caught by manually exercising the investigation against a real Super-Over
match rather than only the more common decisive-result matches.
**Alternatives considered**: Only fix `_losing_team`'s auto-detection path (rejected
-- would still let an explicitly-named team_focus produce a fabricated loss analysis
for the actual winner, which is the more likely real trigger since a user naming a
team is exactly what happened here); recompute the win/loss policy independently
inside `investigation` (rejected -- CLAUDE.md rule 14; the policy already exists in
one place, `analytics.teams.get_team_record`'s documented contract, and
`effective_winner`/`effective_loser` apply the identical rule rather than
re-deriving a second version of it).
**Status**: active (fixed) -- regression test:
`tests/unit/test_investigation_templates.py::test_loss_analysis_rejects_the_actual_winner_as_a_loser_focus`.

## 2026-09-01 — Phase 9: turning-point clustering must be per-innings and midpoint-proximity, not transitive range overlap

**Decision**: `investigation.templates.build_turning_point_analysis` clusters
`TurningPointCandidate` evidence per-innings, ordered by the midpoint of each
candidate's `over_range`, starting a new cluster whenever the gap since the previous
candidate's midpoint exceeds `CLUSTER_WINDOW_OVERS` (2.0 overs).
**Context / why**: The first implementation clustered candidates using transitive
range overlap (`a.over_range` overlaps `b.over_range`) across the whole match, with no
per-innings separation. Verified against real match `1082591` (SRH vs RCB): a
wide-spanning `high_impact_partnership` candidate (overs 1-10) transitively bridged
several unrelated events, and innings 1/2 candidates were never kept apart, so all 8
turning-point candidates in the match merged into one meaningless cluster
("corroborated by 8 independent pieces of evidence... overs 0-19") — a technically
"strong" finding that said nothing useful. Caught by manual smoke-testing immediately
after writing the template, not by an automated test (none existed yet for this path).
**Alternatives considered**: Shrinking the overlap definition (e.g. requiring a
smaller overlap fraction) — rejected, since the actual bug was TRANSITIVITY (A
overlaps B overlaps C does not mean A and C are related) plus the missing per-innings
boundary, not the overlap threshold itself; a smaller threshold would still eventually
re-merge distant events through a long enough chain.
**Status**: active (fixed) -- verified via a live smoke test showing 3 distinct,
sensible per-innings clusters for match `1082591` instead of 1 giant one; structural
coverage via `tests/unit/test_investigation_templates.py::test_turning_point_analysis`
and the grounding checks in `tests/golden/test_investigation_reference.py`.

## 2026-09-01 — Phase 9: evidence is compact by construction, never a raw `MatchIntelligence` dump

**Decision**: `investigation.evidence.EvidenceCollector`'s `add_*_evidence` functions
each wrap an existing `match_intelligence` result into a small, capped number of
`EvidenceItem`s rather than the full underlying object — most visibly
`add_chase_pressure_evidence`, which returns only the chase's starting point, the
single biggest required-rate jump (from `rankings.largest_required_rate_increase`),
and the ending point, never every per-over `ChasePressurePoint`. `EvidenceItem` itself
carries `values: dict` (small, targeted fields) rather than embedding the source
Pydantic object wholesale. `ai._summarize_tool_result` sends this same compact
`InvestigationResult` to the AI provider — never the full `MatchIntelligence` or raw
deliveries.
**Context / why**: This phase's explicit requirement ("Do not simply pass enormous
raw dictionaries into the agent. Create compact evidence suitable for reasoning") and
cost/token-efficiency requirement (never send complete tables/thousands of deliveries
to the API) apply to both the deterministic template output AND whatever the AI layer
receives — designing the SAME `InvestigationResult` to serve both, rather than a
verbose internal representation with a separate compaction step for the AI path, keeps
there being exactly one investigation output shape to test and reason about.
**Alternatives considered**: Give the AI tool a separate, richer "full evidence" mode
for cases needing more detail (rejected -- speculative; no concrete failure case
observed where the compact form was insufficient, and it would create two evidence
contracts to keep synchronized under CLAUDE.md rule 14's "never recompute
independently" spirit applied to evidence composition itself).
**Status**: active -- see `tests/unit/test_investigation_evidence.
py::test_add_chase_pressure_evidence_is_compact`.

## 2026-09-01 — Phase 10: core metrics are shown as cards, not a mixed-scale bar chart

**Decision**: `story.comparison.build_comparison_story`'s "Core metrics" section
renders a `MetricCard` table (raw values side by side) instead of reusing Phase 8's
`visualization.builders.build_player_comparison_spec` bar chart for the combined
runs/average/strike-rate/dot%/boundary% dimension group.
**Context / why**: Caught by this phase's mandatory real-report visual inspection
step (requirement 54) -- generating and actually looking at a real Kohli-vs-Sharma
comparison report showed a bar chart with runs (~9,000) and strike rate (~130) on the
SAME y-axis: the runs bar dwarfed every other bar into near-invisibility, actively
misleading rather than clarifying (violates requirement 25: "if a visualization does
not add information, omit it"). `build_player_comparison_spec` itself is unchanged
(still used correctly elsewhere for same-scale groups) -- this is a Phase-10-specific
choice about which existing chart shape fits which metric group, not a Phase 8 bug.
**Alternatives considered**: A dual/triple-axis bar chart (rejected -- three
different scales still need three axes, which is not meaningfully more readable than
a table, and `VisualizationSpec.DataSeries.axis` only supports "y"/"y2", not a third
axis); log-scale bars (rejected -- misleads a non-technical reader about the actual
magnitude of the gap, which is the exact kind of "fake precision"/distorted-picture
problem CLAUDE.md rules 16-18 exist to prevent one level up).
**Status**: active -- verified via a live report screenshot before and after the fix.

## 2026-09-01 — Phase 10: per-phase career evolution charts must not share one visualization_ref

**Decision**: `story.career.build_career_story`'s DEEP_DIVE "Powerplay/Middle/Death
evolution" sections each use a distinct `visualization_ref`
(`season_trend_powerplay`/`season_trend_middle`/`season_trend_death`), and
`story.visual_narrative.build_career_visualizations` builds one spec per phase to
match, keyed identically.
**Context / why**: The first implementation gave all three sections the same
`visualization_ref="season_trend"`, and the visualization builder only produced ONE
career-wide (runs-by-season) spec under that key. All three "evolution" sections
silently rendered the identical wrong chart (career runs, not phase-specific strike
rate) -- caught only by visually inspecting a real generated report (requirement 54)
and noticing "Powerplay evolution" was titled "Runs by Season" instead of "Strike
Rate by Season" and showed the same curve as "Middle evolution". Not caught by any
automated test, since nothing asserted that DIFFERENT sections' charts were actually
different.
**Alternatives considered**: None seriously considered -- this was a straightforward
missing-distinct-key bug, not a design tradeoff.
**Status**: active (fixed) -- verified via a live report screenshot showing three
visually distinct curves after the fix.

## 2026-09-01 — Phase 10: claim-evidence number grounding uses a small numeric tolerance, not exact substring match

**Decision**: `story.claims.validate_story_claims`'s numeric-grounding check accepts
a claim number if it EITHER appears verbatim in the cited evidence's `values`, OR is
within 0.05 of some number actually present there (e.g. a claim stating "6.7" matches
evidence storing the full-precision `6.666666666666667`). A `#2`/`#3` ranking-position
reference is stripped before the check entirely (it's a label, not a value pulled
from evidence).
**Context / why**: Phase 9's own finding text rounds displayed numbers to 1 decimal
place; a byte-exact substring check flagged this ordinary, harmless display rounding
as an "unsupported number" on real match-story data, which would have made the
validator noisy to the point of being ignored (the opposite of this phase's
requirement 17: "focus on high-value failure modes"). A genuinely fabricated number
(e.g. "99999" nowhere near any real evidence value) is still caught -- the tolerance
is far too small to mask an actual hallucination.
**Alternatives considered**: Round both sides to a fixed number of decimals before
comparing (rejected -- breaks for evidence storing integers, like `runs=9336`, that a
claim might state with a decimal point added by formatting, e.g. "9336.0"; an
absolute-difference tolerance handles both cases uniformly).
**Status**: active -- see `tests/unit/test_story_claims.py` and the grounding
assertions in `tests/unit/test_story_match.py`/`tests/golden/test_story_reference.py`.

## 2026-09-01 — Phase 11: shared DuckDB connection needs a request lock

**Decision**: `api.app.create_app` registers an `@app.middleware("http")` function
(`_serialize_database_access`) that wraps every `/api/*` request (except
`/api/health`) in a single process-wide `asyncio.Lock`, serializing access to the
one shared, process-lifetime DuckDB connection and `Agent` (`api.app.lifespan`).
**Context / why**: Found by real browser validation (this phase's requirement 46),
not by any automated test: opening `/matches/{id}` in the React app intermittently
returned "match not found" for a match id that demonstrably exists (confirmed
immediately via a direct `curl` returning 200 with the real data). Root cause: React
18/19's development-mode `StrictMode` deliberately double-invokes effects (mount ->
cleanup -> mount again) to surface exactly this class of bug, firing two
near-simultaneous `GET /api/matches/{id}` requests. FastAPI dispatches sync route
handlers to a thread pool, so both requests executed `connection.execute(...)` calls
on the SAME shared `duckdb.DuckDBPyConnection` object from different threads at
overlapping times -- DuckDB's Python connection object is not safe for that. The
actual failure mode wasn't a clean race on one field: concurrent requests produced
scrambled internal errors ("too many values to unpack", "zip() argument shorter than
argument", spurious "not found") from partially-interleaved result-set reads.
**Alternatives considered**: (1) A `threading.Lock`/`RLock` acquired inside a
`yield`-based FastAPI dependency (`get_connection`/`get_agent`) -- implemented
first, and it did NOT fix the bug: a `TestClient` + `ThreadPoolExecutor` test built
around it passed, but the SAME concurrent load against a REAL running `uvicorn`
server still corrupted results, meaning the lock's held-duration relative to the
actual route-handler execution was not what the dependency-injection lifecycle
suggested. Diagnosing FastAPI's exact exit-stack timing wasn't worth the time
against a simpler, provably-correct alternative (middleware wraps the full
request/response cycle, including the awaited handler call, by construction).
(2) A per-request DuckDB connection (rejected as the sole fix -- DuckDB read-only
mode supports many independent concurrent readers, so this WOULD fix the connection
race, but the shared `Agent` object, expensive to reconstruct per request (~400ms,
mostly AI provider client setup), still needs its own single connection reused
correctly; the middleware lock covers both the connection and the Agent uniformly
without touching `ai.agent.Agent`'s established single-connection design).
**Status**: active (fixed) -- verified two ways: (1) 24 concurrent real HTTP
requests via `httpx` + `ThreadPoolExecutor` against a real `uvicorn.Server` spun up
in a background thread, all returning 200 with correct data
(`tests/unit/test_api_matches.py::test_concurrent_requests_never_return_a_spurious_not_found`
-- deliberately NOT a `TestClient`-based test, per the false-positive found in
alternative (1) above); (2) manually re-triggering the original failing browser
workflow (cold navigation to `/matches/1082591` and `/matches/1082625`) and
confirming it now succeeds on the first load, no retry needed.

## 2026-09-01 — Phase 11: `/api/ask` must not recommend a redundant duplicate chart

**Decision**: `api.visualization_helpers.build_investigation_visualizations`
deliberately omits a `"collapse_highlight"` entry, even when a match's
`InvestigationResult.visualization_recommendations` includes one, because
`visualization.builders.build_collapse_highlight_spec` is implemented as a thin
wrapper around `build_score_progression_spec(mi, highlight_collapses=True)` --
which is already the spec built under the `"score_progression"` key. `frontend/
src/components/structured/InvestigationView.jsx` additionally deduplicates
`visualization_recommendations` by `spec_type` before rendering, as a second,
independent safety net.
**Context / why**: Found only by opening a real investigation answer in the
browser (this phase's requirement 48) -- a loss-analysis question about a match
with a real collapse rendered the identical "Score Progression" chart twice in a
row, back to back, with no visual distinction between them. Neither
`build_collapse_highlight_spec` nor the recommendation list itself is wrong on its
own (both are correct, already-tested Phase 8/9 behavior) -- the bug was entirely
in Phase 11's NEW code assuming every recommended `spec_type` maps to a visually
distinct chart, which isn't true for this one pairing.
**Alternatives considered**: Changing `build_collapse_highlight_spec` to produce a
visually different chart (rejected -- it's correct and already relied on
elsewhere, e.g. `visualization/report.py`'s match report and `api/routers/
matches.py`'s richer per-match chart set, where showing it as a distinct,
independently-labeled section is fine); deduplicating only in the frontend
(kept as a defense-in-depth SECOND fix, but not the primary one, since the
backend sending fewer, more meaningful chart keys is the more correct fix at the
source).
**Status**: active (fixed) -- verified by re-opening the same real investigation
answer in the browser and confirming the chart now renders exactly once.

## 2026-09-01 — Phase 11: horizontal leaderboard charts need `automargin`, not a fixed margin

**Decision**: `frontend/src/components/charts/specToPlotly.js` sets
`automargin: true` on both axes (Plotly.js expands the margin to fit tick-label
text rather than clipping it), and `ChartRenderer.jsx` computes chart height from
the number of rows for a horizontal-bar spec (`40px` per row, minimum `360px`)
instead of a single fixed `360px` for every chart.
**Context / why**: Found only by opening a real qualified leaderboard (top-10
strike rate) in the browser (this phase's requirement 48) -- longer player names
("V Suryavanshi", "Priyansh Arya") were silently truncated against the fixed
left margin, and with 10 rows in a fixed 360px chart the bars were visually
cramped. The underlying `VisualizationSpec`/`build_leaderboard_spec` data was
correct throughout; this was purely a frontend rendering/layout gap, the exact
kind of issue "valid CSS/valid Plotly call" doesn't catch and only looking at the
actual rendered output does.
**Alternatives considered**: Truncating long names with an ellipsis and a tooltip
(rejected -- `automargin` is a built-in, zero-cost Plotly feature that solves this
correctly with no information loss; ellipsis truncation is a reasonable fallback
only for cases automargin genuinely can't handle, which this isn't).
**Status**: active (fixed) -- verified via a live browser screenshot showing every
player name fully readable before/after.

## 2026-09-01 — Phase 12: leaderboard qualification silently disabled for every real caller

**Decision**: `query_engine.registry._qualification_for` now returns `None` (not the
concrete `NO_QUALIFICATION` object) when a `LEADERBOARD` question has no explicit
"minimum N balls/wickets" override.
**Context / why**: Found by Phase 12's benchmark suite, category `insufficient_sample`
(`src/ipl_intelligence/benchmarks/cases.py::expect_qualification_enforced`), which
checks that a rate-based leaderboard never returns an entry below its metric's default
qualification threshold. It failed: a plain "highest strike rate" question (no explicit
qualification phrase) returned **KT Maphaka at 400.0 strike rate off 2 balls faced**,
ranked #1 -- ahead of every real high-volume batter -- a direct violation of
`CLAUDE.md` rule 12 ("never present a leaderboard-style claim without checking it
against the configured minimum sample size"). Root cause: `batting_leaderboard`/
`bowling_leaderboard` (`analytics/batting.py`, `analytics/bowling.py`) each have their
own correct fallback -- `if qualification is None: qualification =
DEFAULT_QUALIFICATIONS.get(metric, NO_QUALIFICATION)` -- but `registry._handle_leaderboard`
always passed a *concrete* `Qualification` object (`NO_QUALIFICATION` itself, an
all-`None`-fields instance, when no override was given), which is not `None` and so
silently defeated that fallback for every LEADERBOARD question reaching the query
engine -- i.e. every real caller (CLI, API, agent). Confirmed the bug was purely at the
registry layer: calling `batting_leaderboard("strike_rate", connection=con)` directly
(bypassing the registry) already produced the correct, qualified top-10 the whole time
-- every existing test either called the analytics function directly or supplied an
explicit `min_sample_size`, which is why this went undetected until a benchmark
exercised the plain "no override" path specifically.
**Fix**: `_qualification_for` returns `None` for the no-override case; only builds a
concrete `Qualification` when `query.min_sample_size` is actually set. One existing
unit test (`test_query_engine_registry.py`) had been asserting the OLD (buggy) return
value (`is NO_QUALIFICATION`) and was updated to assert the correct one (`is None`),
with a docstring explaining why. A new golden regression test
(`test_default_strike_rate_leaderboard_is_qualified_even_without_an_explicit_minimum`)
pins the fixed end-to-end behavior against the real dataset.
**Alternatives considered**: Changing `batting_leaderboard`'s own fallback to treat
`NO_QUALIFICATION` the same as `None` (rejected -- `NO_QUALIFICATION` is also a valid,
intentional caller choice elsewhere, e.g. an explicit "unqualified" leaderboard
request; conflating the two would remove that capability rather than just fixing the
registry's accidental use of it).
**Status**: active (fixed) -- verified directly (before/after query_engine output
comparison) and via the new regression test; full Phase 0-11 suite re-run clean
(787 passed, 1 skipped, up from the 786-passed baseline).

## 2026-09-01 — Phase 12: a player's initial "A" was stripped as the English article

**Decision**: `nlu.slots._FILLER_TOKENS` no longer includes `"a"`/`"an"`.
**Context / why**: Found by the same Phase 12 benchmark run -- two `player_bowling`
cases for a real player ("A Mishra") failed with a spurious `AMBIGUOUS_PLAYER` result
(4 candidates: MD/A/SS/T Mishra) despite the question naming the player's *exact*,
correctly-disambiguating Cricsheet display name. Root cause: `strip_fillers` (applied
to every entity span `nlu/rules.py` extracts) treated a leading "a" as the English
article and removed it, reducing "A Mishra" to a bare "mishra" *before* entity
resolution ever ran -- `resolution.resolve_player`'s own exact-match-first logic is
correct, but by the time it saw the text, the disambiguating initial was already gone.
This dataset has 28 real players with the single-letter initial "A" (e.g. "A Kumble",
"A Mishra", "A Nehra", "A Symonds", "A Flintoff") -- for any of them sharing a surname
with another player, this bug silently manufactured a false ambiguity out of an
unambiguous name; for a unique surname it was harmless by coincidence (the surname
alone still resolved correctly), which is why it went unnoticed until specifically
benchmarked.
**Fix**: Removed `"a"`/`"an"` from `_FILLER_TOKENS`. Checked every real call site of
`strip_fillers` (`rules.py`) first -- each is applied to an already-isolated entity/
metric span (never a full sentence), and no phrasing in `tests/unit/test_nlu_rules.py`
relies on stripping a literal leading/trailing "a"/"an" from such a span, so this is
safe. Added `test_single_letter_initial_a_is_not_stripped_as_the_article` (unit) and
`test_single_letter_initial_a_player_resolves_unambiguously` (golden, real dataset --
confirms "A Kumble" resolves to exactly 45 wickets / 42 matches, not an ambiguity).
**Status**: active (fixed) -- full Phase 0-11 suite re-run clean (789 passed, 1
skipped).

## 2026-09-01 — Phase 12: profiled N+1 season-loop bottleneck in Player Explorer/Ask/Compare -- documented, not rewritten

**Decision**: `analytics.comparisons.batting_by_season`/`bowling_by_season` are a
confirmed, real performance bottleneck (profiled, not guessed) -- but this phase
deliberately does NOT rewrite them, and instead records the finding and a proposed
fix here for a future pass.
**Context / measured impact**: Phase 12's deterministic-operation benchmark
(`benchmarks/performance.py`) measured `batting_by_season(kohli_id)` at **p50 ≈
948ms-1225ms** for one player's full career (~19 seasons) -- by far the slowest
deterministic operation measured, next to which `build_season_trend_spec` itself
(pure Python chart-spec construction over that same data) takes **0.2ms**. The
real-server API-latency benchmark then traced this cost into three separate
user-facing endpoints that each call it: `GET /api/players/{id}` (**p50 ≈ 4.4
seconds**), `POST /api/compare` (**p50 ≈ 3.1 seconds**, calling it for both
players), and even `POST /api/ask` for a plain single-player question like "V
Kohli stats" (**p50 ≈ 988ms**, via `routers/ask.py`'s `_simple_visualizations`
building a season-trend chart). A ~4.4-5.2-second Player Explorer page load is a
real, material product-quality defect, corroborated across three separate `--full`
benchmark runs on this machine: the two least-contended runs measured `GET /api/
players/{id}` p50 at 4.4s and 5.2s and `POST /api/compare` p50 at 3.1s and 3.4s
respectively (`reports/benchmark_report.md` holds the latest); one run executed
under heavy concurrent CPU load (a simultaneous `pytest` run plus the benchmark's
own load-test section) measured the same two endpoints far higher still (9.0s /
5.4s) -- consistent with the same bottleneck, just amplified by contention, not a
different problem.
**Root cause**: `batting_by_season` calls `get_batting_stats` once PER SEASON
(`{season: get_batting_stats(replace(base_filters, player_id=player_id, season=season),
connection=con) for season in season_list}`) -- a classic N+1 pattern, and each
`get_batting_stats` call itself issues 2 separate DuckDB queries
(`list_batting_innings` plus a standalone dot-balls query). For a ~19-season career
that's up to ~38 sequential round-trips. `batting_leaderboard` avoids exactly this
class of problem with a single grouped aggregate query (see its own docstring,
"Phase 3 leaderboard performance design") -- `batting_by_season` predates that lesson
being applied to the per-season case.
**Why not fixed now**: A correct fix means adapting `batting_leaderboard`'s proven
grouped-query pattern (`involved` UNION `batter_id`/`non_striker_id`, the `dismissed`/
`ranked`/`top_score_status`/`dot_balls_agg` CTEs) into a variant grouped by
**season** for one fixed player, instead of grouped by **player**. That SQL directly
implements cricket-correctness-sensitive logic this project holds to a very high bar
(`CLAUDE.md` rule 4 -- the non-striker-dismissal edge case from Phase 3's own
`docs/DECISIONS.md` entry lives in exactly this code path). Getting a rewrite of it
exactly right, with full validation against the real dataset across many real
careers, is a real (not small) undertaking on its own -- rushing it inside an already
large Phase 12 pass, under CLAUDE.md's explicit "measure before optimizing... do not
perform speculative large refactors" and "smallest necessary fix" guidance, was
judged a worse trade than shipping a well-documented, precisely root-caused, ready-
to-implement finding.
**Proposed fix** (for a future phase): a new `batting_by_season_bulk`/
`bowling_by_season_bulk` grouped-by-`(season_start_year)` query mirroring
`batting_leaderboard`'s CTE structure exactly, validated by cross-checking its output
against the existing (slow but correct) per-season loop for a representative sample
of real players spanning short and long careers, before replacing the loop.
**Status**: active (profiled, not fixed) -- see the final Phase 12 report's
"Remaining limitations" for the same numbers; `benchmarks/performance.py` will
re-measure this the moment a fix lands, so the before/after comparison is already
wired up and ready.

## 2026-09-01 — Phase 12: token-usage plumbing added to the provider abstraction

**Decision**: `ai.provider.ProviderResponse` gained an optional `usage: TokenUsage |
None` field (`TokenUsage(input_tokens, output_tokens)`), populated defensively (never
raising) by both `OpenAIProvider`/`AnthropicProvider` from their SDK responses'
`usage` object when present. `ai.model.AgentResponse` and `api.models.AskMetadata`
now also carry `model_calls`/`input_tokens`/`output_tokens`, summed across a turn's
AI-route calls.
**Context / why**: Phase 12 requirement 8 ("OpenAI efficiency: measure ... input
tokens, output tokens ... where available") had no data source to measure at all --
the provider abstraction never captured token usage. This is purely additive
observability (no existing behavior changed) and directly unblocks
`benchmarks/__main__.py --ai`'s optional live-sample measurement.
**Status**: active -- `input_tokens`/`output_tokens` are `None` (not a fabricated
`0`) whenever a provider's SDK response doesn't report usage (always true for
`FakeProvider`, used by every existing automated test) or when no live AI call was
actually made this run.

## 2026-09-01 — Phase 12: bounded every free-text API request field

**Decision**: Every free-text field in `api/models.py` request bodies (`CompareRequest.
players`, `.season`, `.venue`, `.opponent_team`; `MatchupRequest.batter`/`.bowler`/
`.season`; `InvestigationRequestBody.team_focus`) and the equivalent GET query
parameters (`leaderboards.metric`/`.season`, `matches.../investigate`'s `team_focus`)
now carry an explicit `max_length` bound (200 chars for entity names, 20 for season
strings, 40 for a metric name) via a shared `_EntityText`/`_SeasonText` type alias.
**Context / why**: Phase 12 security review (`CLAUDE.md`/this phase's requirement 16,
"bounded input sizes"). `/api/*/search`'s `q` query parameter already had this
discipline (`Query(min_length=1, max_length=60)`) since Phase 11, but several POST
body fields and two GET query parameters added afterward did not -- a request could
carry an arbitrarily large string into entity resolution's exact/substring name
matching. The practical blast radius is modest (resolution just fails the comparison
quickly against ~964 real player rows, no catastrophic-backtracking regex involved),
but there is no legitimate reason a player/team/venue/season string should ever need
to exceed these bounds, so this closes the gap for defense-in-depth rather than
because a real exploit was demonstrated.
**Status**: active (fixed) -- `tests/unit/test_api_compare.py`, `test_api_matches.py`,
`test_api_leaderboards.py` re-run clean against the real dataset after the change.

## 2026-09-01 — Phase 12: measured, not fixed -- concurrency ceiling from the Phase 11 DB lock

**Decision**: The Phase 11 `asyncio.Lock()` request-serialization fix
(`docs/DECISIONS.md` "Phase 11: shared DuckDB connection needs a request lock")
stays as-is. Its throughput ceiling is documented as the honest safe operating range
for this v1 architecture, not treated as a Phase 12 regression to fix.
**Context / measured impact**: `benchmarks/load.py`'s concurrency test
(`GET /api/matches/{id}`, 40 requests per level) measured:

| Concurrency | Throughput (req/s) | p50 latency | p95 latency |
|---|---|---|---|
| 1 | 6.81 | 152ms | 208ms |
| 4 | 6.92 | 582ms | 652ms |
| 8 | 6.92 | 1,129ms | 1,183ms |
| 16 | 6.17 | 2,499ms | 2,673ms |

(figures from the final, cleanest -- least system-contended -- `--full` run;
`reports/benchmark_report.md` is the reproducible source. An earlier, more
contended run measured a lower ~3.7-4.0 req/s ceiling with the same flat-throughput/
linear-latency shape -- the absolute numbers vary with machine load, the *pattern*
does not.)

Zero errors at every level (the concurrency-safety fix itself holds correctly under
load -- no corrupted reads, no spurious `not_found`, matching
`test_api_matches.py::test_concurrent_requests_never_return_a_spurious_not_found`).
But throughput stays essentially flat regardless of concurrency, while
latency grows linearly with it -- the exact signature of full request serialization:
every request queues behind the global lock and effectively runs one at a time, so
adding concurrent clients only adds queueing delay, never additional throughput.
**Why not fixed**: A real throughput improvement requires either a small pool of
independent read-only DuckDB connections (DuckDB supports concurrent readers across
separate connections to the same file; Phase 11's bug was specifically about
concurrent *query execution on one shared connection object* from different threads,
not about the database file disallowing concurrent readers) or a different
concurrency model entirely. Either is a genuine architectural change, not a
one-line fix, and CLAUDE.md rule 7 / this phase's "do not introduce ... complex
caching unless measurements prove necessary; prefer simple architectural
improvements" counsels against rushing a connection-pooling rewrite in the same pass
that already carries the two correctness fixes above -- especially since this
project's own Phase 11 history (`docs/DECISIONS.md` "Phase 11") shows a first,
plausible-looking concurrency fix attempt failing against a real server despite
passing a naive test; a pooling change deserves the same rigor, not less.
**Status**: measured, not fixed -- flagged as the top candidate for a future
performance phase, with the exact reproduction command
(`python -m ipl_intelligence.benchmarks --full`) and this table as its starting
baseline. For a single local user (this product's actual v1 scope -- see
`docs/DECISIONS.md` "Scope boundary"), ~4-7 req/s with sub-second latency at
concurrency 1 is a genuinely acceptable operating range; it is not, and does not
claim to be, enterprise scale.

## 2026-09-01 — Phase 12: loss-analysis "this match in match ID" phrasing

**Decision**: `nlu.rules._INVESTIGATION_PATTERNS`'s `LOSS_ANALYSIS` regex was
rewritten from a single alternation ("this match" OR "the match" OR "match ID" OR
bare "match", mutually exclusive) to a chain of independent optional connector
groups, so "this match"/"the match" phrasing and an explicit "in match ID" suffix can
both be present in the same question.
**Context / why**: Found live, via a real browser session against the running
product (not a synthetic test) -- "Why did RCB lose this match in match 1082591?"
returned `BLOCKED` / "causal match explanations are not implemented," even though
this repository's Phase 9 investigation engine has fully implemented loss analysis
for years, and even though the home page's own example prompt is "Why did RCB lose
this match?" (a user naturally extending that exact example with an explicit match
id hits precisely this gap). Root cause: the original regex's four alternatives after
"lose" were mutually exclusive (`(?:\s+this\s+match|\s+the\s+match|\s+match\s+
(?P<match_id>\S+)|\s+match)?`) -- "this match" could never be followed by an id at
all, unlike every OTHER pattern in this same family, which all correctly compose a
lead-in phrase with the shared, independently-optional `_MATCH_ID_SUFFIX`.
**Fix**: `^why did (?P<team>.+?) lose(?:\s+(?:this|the))?(?:\s+match)?(?:\s+(?:in|for)\s+match)?(?:\s+(?P<match_id>\S+))?$`
-- each connector word is now its own independently-optional group, so "lose",
"lose this match", "lose match", "lose match ID" (bare, preserving the original
working phrasing), and "lose this match in match ID" (the new, previously-broken
case) are all recognized, with `match_id` captured exactly once regardless of which
path led to it. Verified it does NOT introduce false positives: "why did India lose
the world cup" (not a real match reference) still correctly falls through to
UNSUPPORTED, since `world cup` can't satisfy the trailing single-token `\S+` id
group. New regression test:
`test_nlu_investigation.py::test_why_did_team_lose_this_match_combined_with_an_explicit_match_id`.
**Status**: active (fixed) -- full suite re-run clean.

## 2026-09-27 — Phase 13: batched Detective scan (measured before/after)

**Decision**: Detective pattern scans no longer call `build_match_intelligence` once
per match. `match_intelligence.match.build_match_intelligence_batch` fetches a batch
of matches with a FIXED number of queries (matches, innings, teams, and ONE
`reconstruct_deliveries_for_matches` call sharing `state.py`'s single delivery SQL,
whose window functions are now `PARTITION BY match_id, innings_number`), then runs the
SAME `_assemble` (extracted from `build_match_intelligence`, not duplicated) per match.
`search.patterns.get_match_facts` runs all ten detectors once per match and caches the
small results (plus regular-innings partnerships) keyed by the database FILE's
(path, mtime, size) and the thresholds -- in-memory databases are never cached. The
API warms that cache on a background thread with its own DuckDB cursor at startup
(`IPL_SEARCH_WARMUP=0` disables it).
**Why a refactor (CLAUDE.md rule 9)**: profiling, not preference. The per-match path
spent ~36 ms per single-innings delivery query (7.3 s per 100 matches) plus ~40 ms per
match on batting/bowling performance queries no Detective pattern reads.
**Measured** (real dataset, 1,243 matches; this machine's background load varied
during the session, so ranges are reported):
- before: one unscoped pattern search 98 s ("collapsed but recovered") and 153 s
  ("late collapse") -- rebuilt every time, no reuse across searches;
- batched delivery SQL for all matches: 2.5 s (vs ~90 s as per-innings calls);
- cold whole-dataset fact build: 6.1 s unloaded, 7.6-13.9 s under load -- once per
  process, off the request path when the startup warm-up runs;
- warm scan of all 1,243 matches: 0.8-3.6 ms per pattern.
**Equivalence**: batch output equals the per-match builder's `model_dump()` for 157
real matches (every super-over match, DLS and no-result samples) -- pinned by
`tests/golden/test_search_reference.py` and `tests/unit/test_match_intelligence_match.py`.
The one documented difference: `InningsSummary.top_scorer`/`top_bowler` are `None`
in batch output (both optional; no batch consumer reads them). Batch rows use
`DeliveryState.model_construct` (DuckDB already typed them; re-validation of ~300k rows
measured 2-3 s).
**Not fixed**: the first list-typed DuckDB parameter in a process imports pandas
(1-4 s once). Pre-existing -- Phase 8's `build_match_intelligence` already triggers it.
**Status**: active.

## 2026-09-27 — Phase 13: Detective pattern definitions corrected (CLAUDE.md rule 11)

The ten patterns were kept; every threshold now lives in
`search.patterns.PatternThresholds` (validated, overridable per query) and
`docs/ANALYTICS_SPEC.md` "Phase 13: Cricket Detective patterns". Definitions that
changed, with the reason and what moves:
- **SUCCESSFUL_COMEBACK**: was "peak required rate >= 11 and the chase was won" --
  that flags EVERY won chase of a 221+ target, because the required rate starts above
  11. Now also requires the peak to be >= 2.0 above the starting required rate
  (target / scheduled overs). Big targets chased evenly drop out (synthetic
  regression `big_even`).
- **SLOW_START_ACCELERATION**: was "any acceleration swing" (never checked the start
  was slow). Now the slow window must start by over 5 with run rate <= 7.0.
- **RECOVERY / COLLAPSE_AND_RECOVERY**: the recovering swing was required to START
  after the collapse (`before.start_over >= end_over`), which excluded the most natural
  recovery (collapse window -> next window). Now the swing's LATER window must start
  after the collapse's final over. C&R strength was `min(collapse severity, run-rate
  delta)` -- two incomparable units, so effectively always the severity. Now: runs
  added after the collapse ended. Both patterns match the same innings by
  construction and differ only in ranking (documented).
- **PARTNERSHIP_RESCUE**: adds `start_score >= collapse end_score` (starts at/after
  the last collapse wicket); the 1-over window is now a threshold.
- **CLOSE_FINISH**: ties were excluded. Now a tie always qualifies, and a wickets win
  also qualifies with <= 2 balls to spare (a last-ball win with 6 wickets in hand is a
  close finish).
- **LOW_SCORING_WIN**: excludes DLS and reduced-overs matches -- a 10-over total isn't
  comparable to the 140 threshold.
- **CHASE_PRESSURE_SPIKE**: scoped to the regular chase innings only (super-over
  innings excluded).
Every result now carries `why_matched` (the rule with measured values), a `timeline`
of score states (e.g. 42/0 -> 48/4 -> 168/4) and the batting side's `result`.
`CollapseEvent` gained optional `start_wickets`/`end_wickets` (additive) so "120/2 ->
137/6" is read, not inferred.
**Status**: active -- tests in `tests/unit/test_search_patterns.py` pin a positive and
a near-miss negative for every pattern.

## 2026-09-27 — Phase 13: completion fixes to the uncommitted Universal Search draft

Found while finishing Phase 13 (each has a regression test):
- **Season**: `season_raw` values include "2020/21", "2007/08", "2009/10"; the executor
  compared `season_raw = '2020'` literally, so those seasons silently returned zero
  results. Seasons now go through `query_engine.normalize.normalize_season`; an
  unknown season is a structured error.
- **Pattern searches ignored every condition** ("successful chases with a partnership
  rescue" returned failed chases too). Conditions, `innings`, `team`/`opponent_team`
  are now applied to the innings each pattern was found in.
- **Match checkpoints checked one pre-chosen innings** (the chase row), missing
  matches where the other innings qualified. Every condition is now evaluated per
  innings; a match qualifies if any innings passes all of them.
- **`runs_required` was registered but never evaluated** (always no match).
- **Population cap**: player-innings searches fetched the top 5,000 of 18,768 batting
  innings (14,700 spells), silently missing rows ("strike rate above 200" innings with
  few runs). Now the full population (~0.2 s).
- **`value_at_checkpoint`** returned a value for a batter who never reached the
  checkpoint, contradicting its own docstring. Now `None`.
- **Validator crash paths**: an unknown `pattern`, `role`, `phase`, sort direction, or
  a string value on a numeric field raised (HTTP 500). Now each is a structured
  rejection, and filters a target can't honor (e.g. `phase` on a match search) are
  rejected instead of silently ignored.
- **Team renames**: "RCB" resolves AMBIGUOUS (Bangalore/Bengaluru). For ROW-level
  searches only, an abbreviation whose candidates are all one documented rename group
  (data/external/team_name_history.csv: DD->DC, KXIP->PBKS, RCB, RPS spelling) matches
  every name in the group, and the interpretation lists them. Aggregate (career)
  searches still refuse to merge (Team identity policy); "DC" (Delhi Capitals vs
  Deccan Chargers) stays ambiguous everywhere.
- **Sample-size honesty (rule 12)**: a batter/bowler aggregate search on a rate stat
  applies `DEFAULT_QUALIFICATIONS` unless the query sets its own volume floor (e.g.
  "at least 50 runs"); the applied minimum is shown in the interpretation.
- **Stale session context**: `ConversationSession.record` now clears the last search,
  so a later terse follow-up ("in 2016") after an unrelated question can't refine a
  stale search. `/api/ask` only routes to search for command-led questions
  ("find/show/list/search/which/what ...") so Phase 6 questions are never swallowed.
- **Provider docs**: `resolve_provider_choice` already preferred OpenAI; the stale
  `create_agent` docstring ("Anthropic wins") and CLI text were corrected.
**Status**: active.

## 2026-09-27 — Phase 13: startup warm-up must be serialized with requests

**Decision**: The Detective fact-cache warm-up runs as a lifespan task that warms in
chunks of 100 matches, each chunk HOLDING the Phase 11 request lock
(`app.state.db_lock`) on the one shared connection in a worker thread -- exactly like
a request.
**Context / why**: Found in real browser validation. Right after a backend restart, an
`/api/ask` Detective question hung for > 45 s and queued every other request behind
it. A reproduction (faulthandler traceback) showed no deadlock: the request and the
warm-up thread were BOTH rebuilding the whole dataset at once, competing for the GIL
on a loaded machine. A second attempt held the lock for the WHOLE warm-up: no
duplicate work, but at 79% background CPU load the warm-up took ~40 s and every API
request -- even `/api/meta` -- waited behind it. Chunking fixes both: `asyncio.Lock` is
FIFO, so a queued request runs between chunks (waiting at most one chunk), and a
Detective request computes only its still-missing matches, which the warm-up then
skips. The connection is also no longer used from two threads at once, matching the
Phase 11 concurrency rule. Shutdown awaits an in-progress warm-up before closing the
connection. `SET enable_progress_bar = false` on the API connection keeps DuckDB's
console progress bar (drawn for the multi-second batched query) out of the server log.
**Regression test**: `test_search_api.py::test_startup_warmup_is_serialized_with_requests`.
**Status**: active.

## 2026-09-28 — Phase 6 fix: role words and question lead-ins were parsed as player names

**Decision**: (1) In the player-stats fallback, an explicit "batting"/"bowling" at
either end of the name span is a `stat_type` slot, not part of the name ("Virat Kohli
batting stats" -> player "virat kohli", batting; "Bumrah bowling stats" -> bowling,
where it was previously typed as batting). (2) The fallback now also rejects spans
containing question or ranking words (who/which/what/most/least/lowest/highest/top/
worst/has/have/had), via a fallback-only word set so other families' name checks are
unchanged. (3) `_try_leaderboard` also accepts an exact `LEADERBOARD_PHRASES` phrase
behind a question lead-in ("who has the", "which bowler has taken the") and/or with a
phase or a dangling preposition left by season extraction ("... in the death overs",
"... in 2016"). The phrase itself must still match exactly; contradictory phases
("best death over hitters in the powerplay") are declined.
**Context / why**: Found while validating Phase 13 in the browser and confirmed
identical on the committed HEAD: "Virat Kohli batting stats" -> "No player found
matching 'virat kohli batting'"; "Who has the best economy in the death overs?" ->
"No player found matching 'who has the best'"; "who has the most runs in 2016" -> the
same class of failure. Root cause: the last-resort fallback checked only the SHAPE of
a name, and the leaderboard family required the bare phrase.
**Effect**: the death-economy question now returns the qualified death-overs economy
leaderboard (SP Narine first, every row meeting the default 300-ball qualification);
"who has the most runs in 2016" returns V Kohli, 973. A bare surname plus role word
("Kohli batting stats") now reaches Phase 5 as "kohli" and is correctly reported
AMBIGUOUS (T Kohli / V Kohli) instead of "not found". No metric definitions changed.
**Tests**: `tests/unit/test_nlu_rules.py` (role words, lead-ins, declines, unchanged
phrasings); `tests/golden/test_nlu_reference.py` (real-data answers).
**Status**: active.

## 2026-09-28 — Ask page examples must work without AI; provider errors are explained, not dumped

**Decision**: (1) Every `AskPage.jsx` example prompt must be answered
deterministically; four of five were replaced by supported phrasings of the SAME
capabilities (comparison, matchup discovery, qualified death-overs economy leaderboard,
career story) plus one Universal Search example. `tests/golden/test_ask_examples.py`
reads the list from the JSX and fails if any example needs AI, is ambiguous, or can't
be answered. (2) A provider failure is shown through `ai.provider.describe_provider_error`
(a plain reason + the provider's error code, e.g. "the AI provider account has no
credits left (credit_balance_exhausted)"), never the raw exception text; the search AI
parser uses the same function.
**Context / why**: A real user clicked the example "Best qualified death-over bowlers"
with an OpenAI key whose account had no credits. It wasn't a Phase 6 phrasing, went to
the AI route, and the page showed the raw `Error code: 429 - {'error': {...}}` dict with
an account billing URL. Checking every example with no provider: only the
investigation example worked; "Compare Kohli and Rohit" hit a genuine name ambiguity
(T Kohli / V Kohli). No new phrase-to-metric mapping was invented for "best qualified
... bowlers" (CLAUDE.md: vague words are translated only via an explicitly defined
mapping); the example now uses "Who has the best economy in the death overs?".
**Status**: active.

## 2026-09-28 — Ask works without AI credits (deterministic first, AI only when needed)

**Decision**:
- **Deterministic first.** A question Phase 6 doesn't confidently parse (MALFORMED, or
  only its last-resort name guess) is offered to Universal Search WITHOUT requiring a
  leading "find/show" before AI is ever considered ("successful 180+ chases after
  2020", "centuries in 2016"). Phase 6's confidently-parsed questions are unchanged
  (Phase 12 benchmark still 276/276, 98.9% deterministic).
- **"best (qualified) death(-over) bowlers"** is now an explicit leaderboard phrase:
  bowling economy, death phase -- the same metric the existing "best death bowlers by
  economy" phrases already define. "qualified" is a no-op word (the default 300-ball
  economy qualification always applies). This is a documented vocabulary mapping,
  not a guessed translation of "best".
- **Circuit breaker.** `create_agent` wraps the real provider in
  `ai.provider.GuardedProvider`: after a failure, AI calls fail fast for 10 minutes
  (no credits, rejected key, unknown model) or 30 seconds (network, rate limit)
  instead of every AI-needing question waiting ~4-12 s for the same 429.
  `/api/meta.ai_unavailable_reason` exposes it, and the Ask/Search pages and footer
  say AI is unavailable while deterministic questions keep working.
- **Clean message.** A question that genuinely needs AI when none is available gets
  one plain explanation (reason + provider error code, e.g. "the AI provider account
  has no credits left (credit_balance_exhausted)") plus questions that work without
  AI. Never the raw provider error, a billing URL, or a stack trace. The UI labels the
  internal "blocked" route as "not answered".
- **Local LLM**: no local LLM/Ollama integration exists in this project (only the
  OpenAI/Anthropic providers), so none was added (instructions: reuse one only if it
  already exists; add no new framework).
**Context / why**: The owner has no OpenAI credits; the Ask page showed BLOCKED with
the raw `Error code: 429 - {...}` body for its own example "Best qualified death-over
bowlers", which the analytics engine can answer deterministically.
**Tests**: `tests/unit/test_ai_credit_fallback.py` (breaker, clean messages, the
reported example, 11 deterministic questions with a zero-credit provider asserting 0
provider calls, `/api/ask` + `/api/meta` + `/api/search` with an exhausted provider).
**Status**: active.

## 2026-09-28 — Dashboard views for comparisons, player profiles and leaderboards

**Decision**: `/api/ask` answers for `compare_players`, `player_stats` (and
`player_vs_team`/`player_at_venue`) and `leaderboard` render as dedicated dark
dashboard views (`frontend/src/components/dashboard/`) instead of the raw
`display_name=...` text and generic key/value tables.
- **The backend says what it executed**: `simple_result.context` (intent, stat type,
  ranking metric, phase, season). A view is chosen from that, never from the rows'
  shape -- a 2-row leaderboard is not a comparison.
- **Differences are computed in Python** (`analytics.comparisons.metric_differences`,
  A − B per stat, `None` when either side is undefined) and sent as
  `simple_result.differences` (CLAUDE.md rule 1). The UI labels it a plain
  difference, never a verdict or a "% better" (rule 19).
- **No invented data**: the dataset has no photos, player roles, team logos, fielding
  statistics, or 4-/5-wicket haul counts, so none are shown. Photos come from
  `frontend/src/assets/playerImages.js` (player_id -> URL, empty by default) with an
  initials fallback that also covers broken image paths. Missing values show "—".
- **Formatting**: floats with exactly 2 decimals. Rate stats (average, strike rate,
  economy, dot %) always get 2 decimals, because JSON `6.0` parses as the integer `6`
  in JavaScript (a test found an economy of 6.0 rendering as "6").
- **Mobile (375 px)**: leaderboard columns get explicit widths and abbreviated
  headers on phones (full label kept as the accessible name and tooltip). A browser
  check found player names breaking one letter per line under equal-width columns.
**Tests**: `frontend/src/components/dashboard/dashboard.test.jsx`,
`tests/unit/test_api_ask.py::test_simple_results_carry_context_and_python_computed_differences`,
`tests/unit/test_analytics_comparisons.py::test_metric_differences_is_a_minus_b_with_undefined_as_none`.
**Status**: active.

## 2026-09-28 — Season ordering was non-deterministic (2009 vs 2009/10)

**Decision**: `analytics.comparisons._discover_seasons` orders a player's seasons by
the date of each season's first match (then the raw key), not by `season_start_year`.
**Context / why**: Found through the new career-story view: the same question showed
"2008, 2010, 2009, …" on one request and "2008, 2009, 2010, …" on the next.
`season_start_year` is 2009 for BOTH "2009" and "2009/10" (the 2010 IPL), so ordering
on it alone left their order undefined.
**Impact (CLAUDE.md rule 11)**: no metric formula changed, but the career trend takes
the "first third" and "last third" of seasons in this order. For a player whose third
boundary fell between 2009 and 2009/10, which season counted as "early" (and so the
early/late means and their difference) could differ between runs. It is now fixed
and chronological. Season-by-season charts no longer occasionally swap 2009/2010.
Other season sorts in the code sort raw keys as strings, which is deterministic and
chronological for every season present.
**Test**: `tests/golden/test_analytics_reference.py::test_season_order_is_chronological_and_deterministic`.
**Status**: active (fixed).

## 2026-09-28 — Career story view and data-derived season labels

**Decision**: `player_career` stories render as a dashboard view
(`frontend/src/components/dashboard/CareerStoryView.jsx`) built from the story's
structured evidence (SEASON_PROGRESSION, PEAK_SEASON, CAREER_TREND), selected by
evidence type (a player with no qualified rate season has one peak, and the trend is
then E3, not E4), never by parsing the prose. `StoryResult.subject_player_ids`
(additive) carries the player id for the photo mapping. `/api/meta.season_labels`
maps each raw season to the year its matches were played ("2007/08" -> 2008,
"2009/10" -> 2010, "2020/21" -> 2020); no single rule on the raw text gets all three
right. The frontend re-sorts season-keyed objects chronologically, because JS objects
list integer-like keys ("2009") before others ("2007/08").
**Status**: active.

## 2026-09-28 — Player photos: one image per player, mapped by registry id

**Decision**: player avatars use ONE photo per player from a local archive
(`archive/images/<player_folder>/`, 10-19 photos each), copied by
`scripts/import_player_images.py` to `frontend/public/players/<player_id>.jpg` (59
players, ~3 MB). Folder -> player id is an explicit table checked against each
player's IPL seasons, not name matching: name resolution mapped `avishka_fernando` to
CRD Fernando (Dilhara Fernando, 2008-10) and `shadab_khan` to SN Khan (Sarfaraz Khan),
so both are excluded, as are six folders for players absent from the IPL data. The
automatic pick (portrait-ish, >= 200 px, <= 200 KB, sharpest) was reviewed by eye; 18
bad picks (posters, two people in frame, tiny figures in action shots) are overridden
in `CHOSEN` with a clear single-person headshot. Unmapped players, and images that fail
to load, keep the same-size initials avatar. Standard library only — no image
dependency (CLAUDE.md rule 8).
**Status**: active.

## 2026-09-29 — One presentation system for every answer type

**Decision**: every `/api/ask`, Search and Detective answer renders on one navy
"answer surface". The dashboard palette (`--dash-*`) is defined on `.dash` and
`.answer-surface`, and the app's generic tokens (`--surface`, `--border`, `--accent`,
...) are re-pointed at it inside that scope, so story, investigation, claim-card and
search components adopt it without their own CSS changing. Charts inside it are told
to draw dark text (`ChartThemeContext`), and chart category values / series names that
are backend field names are shown by their labels (values untouched).
New views close the gaps that still fell through to the backend's `key=value` text:
`MatchupView` (batter VS bowler), `MatchupListView` (one player's opponents, podium +
ranked table), `RecordListView` (batting innings, bowling spells, team innings, match
aggregates as cards with team pills, venue, date and a match link), and `DataView`, a
labelled fallback for any other shape — so no structured result is ever shown raw.
A deterministic structured answer no longer repeats the backend's text rendering; AI
prose is kept as an "Explanation" card, and an unanswered question is a "Not answered"
notice card. Shared pieces live in `dashboard/primitives.jsx`; CLAUDE.md rule 20 makes
shipping a view with every new user-facing result mandatory.
**Backend (additive)**: `/api/meta` returns `team_labels` / `venue_labels` from the
`teams` / `venues` tables, so ids show as dataset names, never names guessed from ids.
`simple_result.context.limit` carries the row cap the engine applied (leaderboard,
matchup discovery, record search — default 10), so a capped list says "first 10
shown" instead of "10 found".
**Reader-facing strings fixed at the source**: comparison claims showed
`V Kohli=40.41558441558441 ... (difference: 10.5013)` and the methodology showed the
`AnalyticsFilters(player_id=None, ...)` repr. Claims now read `V Kohli 40.42 vs RG
Sharma 29.91 (difference: 10.50)` (display only; unrounded values stay in
`dimension_results` / evidence) and the scope reads "all IPL matches (Super Overs
excluded)". Search's `sort_described` reads "target runs, highest first", not
"target_runs desc". No metric definition changed.
**Also fixed**: an `/ask?q=` deep link submitted twice under React's development
double-invoke, and a superseded (aborted) question stayed "Analyzing…" forever.
**Open question (not changed)**: `docs/ANALYTICS_SPEC.md` "batter-vs-bowler matchups"
says matchup `dismissals` count regardless of bowler credit, but
`analytics/matchups.py` counts only `is_bowler_wicket`. Per rule 11 neither side was
changed; the matchup view makes no claim about which definition applies.
**Status**: active.

## 2026-09-29 — Gemini as a third provider (temporary active provider)

**Decision**: add `ai.gemini_provider.GeminiProvider`, a third implementation of the
existing `AIProvider` protocol, using Google's official GenAI SDK (`google-genai`,
optional `[ai]` extra, `>=2.25`) and its stateless `models.generate_content` call —
the agent already resends the full conversation each round, so the newer stateful
Interactions API isn't needed. The OpenAI account has no credits; Gemini is made the
active provider by configuration only (`GEMINI_API_KEY` + `IPL_AI_PROVIDER=gemini`),
not by changing code defaults: auto-detection stays OpenAI → Anthropic → Gemini, so
removing `IPL_AI_PROVIDER` switches back. Default model `gemini-3.8-flash` (Google's
current stable Flash per ai.google.dev/gemini-api/docs/models, 2026-09-29), overridable
with `IPL_AI_MODEL`.
**Boundaries unchanged**: Gemini gets the same tool schemas as the other providers,
never a SQL/code tool; SDK automatic function calling is disabled so only the agent
executes tools; the Search AI parser's `build_cricket_query` output still goes through
`validator.validate_query` before the executor. Gemini's per-call `thought_signature`
is kept by the provider (bounded LRU keyed by call id) and handed back on the next
turn, because the provider-independent `ToolCallRequest` has no field for it.
**Errors**: Gemini's `API_KEY_INVALID` / `PERMISSION_DENIED` / `NOT_FOUND` are
persistent (10-minute breaker), `RESOURCE_EXHAUSTED` (rate limit / free-tier quota)
is transient (30 s); users see only the described reason, never the raw message.
**Startup safety**: a provider that can't even be constructed (SDK missing, key
missing) now becomes `UnavailableProvider` instead of raising inside the API lifespan —
the server starts, deterministic questions work, AI questions get the clean
"unavailable" answer.
**`.env` loading**: `.env.example` said "Copy to .env", but nothing read it.
`ai.config.load_env_file` now reads a repo-root `.env` with the standard library (no
new dependency, rule 8), never overriding a real environment variable, returning
only variable names, disabled with `IPL_DOTENV=0` (set by `tests/conftest.py`, so a
developer's `.env` can never make tests call a real provider). `.env` is gitignored.
**Status**: active.

## 2026-09-30 — Query understanding and clarification (deterministic retrieval, no vector DB)

**Problem**: loosely-worded but answerable questions were rejected ("who bowls best in
the end overs", "most tons in ipl", "top run getters 2016" -- 17 of 26 messy test
questions failed or were answered wrongly; "how did bumrah do" showed his batting).
**Decision**: a new `ipl_intelligence.understanding` package runs only where the
fixed-phrase parser isn't confident (after Universal Search). It grounds the question
in the dataset's identity tables through the Phase 5 resolvers, a hand-authored
cricket lexicon and the existing capabilities, builds readings of existing query
shapes, and assigns HIGH / MEDIUM / LOW / UNCLEAR (docs/QUERY_ENGINE_SPEC.md "Query
understanding and clarification"). Measured on the same 26 questions (no AI
provider): 18 answered from a grounded reading (8 HIGH, 10 MEDIUM with the reading
shown), 4 clarified with grounded options (LOW), 4 explained as not answerable
(UNCLEAR: ball speed, team results x2, no recognizable subject); nothing executed on a
wrong player.
**Why not a vector database / RAG framework** (CLAUDE.md rule 7): the vocabulary that
matters is small and closed -- ~1,000 players, 19 teams, 41 venues, 3 phases, ~12
metrics -- and must resolve to exact ids, not "similar" text. Exact resolver lookups
plus a lexicon are deterministic, testable and dependency-free; embeddings would add
infrastructure and fuzziness with no gain.
**Behavior changes (deliberate)**:
- An ambiguous player name whose candidates include one with far more IPL appearances
  (>= 20 matches, >= 3x the next) now uses that player and SAYS so, offering the
  others ("Kohli" -> V Kohli, T Kohli offered). Before, it stopped with an ambiguity
  error. With no dominant candidate, the user is asked (new `clarify` route). Tests
  pinning the old stop were updated to pin the new behavior.
- Questions whose wording the lexicon grounds are answered deterministically even
  when an AI provider is configured ("Who has troubled RG Sharma the most?" no longer
  calls the AI). AI-orchestration tests now use genuinely open-ended questions.
- A named player's stats question with no role word uses the player's primary role
  from the data (a bowler's "how did X do" shows bowling), stated as an assumption.
- Phase 6 parser fixes: a role word next to a name in compare / vs / at-venue
  questions ("compare bumrah and kumar bowling", "bumrah bowling vs mi") is the stat
  type, not part of the name; trailing "head to head / record / stats" after a vs
  clause isn't resolved as a surname ("... bumrah head to head" had resolved "head" to
  TM Head); "X's IPL bowling career story" sets the story role.
**No metric definitions changed** (rule 11). Primary role / appearance counts are
routing signals only, never displayed as statistics (the clarification label says
"batted or bowled in N IPL matches" to name exactly what it counts).
**Status**: active.

## 2026-09-30 — Phase 15: Player DNA + Similarity Engine

**Decision**: `ipl_intelligence.dna` builds per-role style profiles from the existing
leaderboard rows (overall + per phase, 8 grouped queries for both roles, cached per
connection and warmed at API startup) -- no new cricket aggregation. Similarity is
cosine over population-standardized dimensions, reported with a typical gap and the
dimensions driving and separating it (docs/ANALYTICS_SPEC.md "Phase 15: Player DNA").
**Why these choices**:
- *Leaderboards as the source*: they already compute every player's full stat row in
  one query with the rules-correct legal-ball / bowler-run / innings logic; per-player
  loops would be ~300 queries. Golden tests cross-check the DNA against independent
  per-player analytics, so the two paths can't drift.
- *Standardize, then cosine*: dimensions have different units (runs per 100 balls, % of
  balls, runs per over); z-scores make each count equally and make "similar" mean
  "deviates from the average qualified player in the same directions". Cosine alone
  ignores magnitude, so the RMS z gap is always shown beside it.
- *Explanations are structural*: contributions z_a*z_b / (|a||b|) sum to the score, so
  "why similar" lists exactly the dimensions that produce it -- never a post-hoc story.
- *Sample minimums* (500 balls per role, 60 per phase dimension): below them the
  profile is noise; the player is told why and excluded from the population.
- *Conversion instead of a 50+ rate*: average, 30+ rate and 50+ rate are strongly
  correlated and would triple-weight one idea.
- *Percentile in words, per direction*: the first browser check showed "6th" for
  Bumrah's middle-overs economy reading as a bad rank; every dimension now carries a
  `standing` ("cheaper than 94%").
- *No new dependency* (rule 8): numpy/scikit-learn were not needed for ~150-player
  populations; the math is a few lines of standard library.
**AI**: a `player_dna` tool returns the deterministic results with values rounded to 2
decimals (so repeated figures pass the grounding check); prompt rule 17 forbids
computing, re-scoring ("X% similar") or cross-role comparisons.
**Measured**: cold build of both populations 1.2-1.5 s; warm DNA report (DNA + 5 most
similar per role) ~0.01 s.
**Status**: active.

## 2026-09-30 — Phase 16: Player archetypes + Weakness Hunter

**Decision**: archetypes are discovered by k-means over the Phase 15 standardized DNA,
named by a fixed rule from each cluster centre's factor scores; weaknesses are
thresholded (percentiles with phase sample minimums) or tested (binomial / exact
Poisson, Bonferroni-adjusted per player). Definitions: docs/ANALYTICS_SPEC.md "Phase 16".
**Why**:
- *Names from factors, not labels*: the brief forbids hand-assigned labels. Each name is
  a function of measured factor scores (a test re-derives every name), and the factors
  and defining numbers are always shown beside it.
- *k by silhouette in 4..8*: silhouettes are flat (0.17-0.26) on real player data; the
  global maximum was always k = 3 (only batting order / new ball vs rest), too coarse to
  be useful, so the lower bound is 4. The flatness is reported, not hidden.
- *Anchor rule*: first drafted as tempo <= -0.4 and consistency >= 0; on real data the
  slow-scoring opener cluster (Rahane, Sangakkara, Jayawardene) had consistency -0.03 --
  "not clearly below average". The rule was set to "> -0.35" to match the adjective
  threshold (one principle for "clearly"), not tuned to one cluster.
- *Multiple comparisons*: the first draft flagged any bowler matchup with z >= 2; for
  Kohli that tested ~300 bowlers, so chance findings were guaranteed (e.g. Nehra, 6
  dismissals in 54 balls). Exact Poisson tails with a Bonferroni correction across every
  bowler tested now decide; Kohli ends with no matchup weakness, which is the honest
  answer at a 5% family-wise error rate.
- *Opponent / venue splits dropped*: measured 10.1 s for one player's 19 opponent
  queries via `get_batting_stats`; not worth it for a weaker signal (rosters change
  across seasons). Documented as a limitation.
- *numpy*: already installed as a pandas dependency (not added to pyproject); used for
  k-means and a vectorized silhouette (batting model 4.2 s -> 2.0 s measured).
**Added analytics**: `analytics.dismissal_patterns.dismissal_kind_counts` (additive;
team wickets by kind, rules-derived `is_team_wicket`, Super Overs excluded).
**Measured**: archetype models ~2.0 s (batting) + ~1.0 s (bowling) once, warmed at API
startup; weakness report 0.2-1.7 s cold per player (matchup query), cross-feature
search ~0.6 s after warm-up.
**Status**: active.

## 2026-09-30 — Phase 17: Autonomous cricket research agent

**Decision**: a planner -> allowlisted tools -> evidence -> verdict pipeline
(`src/ipl_intelligence/research/`) with five fixed research designs, a hard budget, and
the LLM limited to choosing a design (enum schema) and an optional summary that is
dropped if it states any number not in the evidence. Design: `docs/RESEARCH_AGENT.md`;
definitions: `docs/ANALYTICS_SPEC.md` "Phase 17".
**Why**:
- *Fixed designs, not free planning*: a free-form LLM planner would choose metrics and
  comparisons the data can't support. Each design names its hypotheses, evidence,
  counter-checks and stopping conditions in code, so the same question always gets the
  same study. The AI can only pick among them, and its choice is re-planned
  deterministically.
- *Premise as a hypothesis*: "why did CSK struggle" presupposes a struggle; on real data
  CSK's chase win rate after 2020 (54.3%) was above other teams' (53.4%). H0 tests the
  premise first, and the report says so instead of explaining a struggle that didn't happen.
- *Two-sided test for phase measures*: "worse than the league" alone lets a team-wide
  style (e.g. slow powerplays in wins too) be blamed for losses; "different in losses than
  wins" alone ignores that every team's losses look worse. Both must hold for
  *supported*; one alone is *mixed*, reported as such.
- *Holm correction*: six phase measures per team and ~14 teams per ranking; without it a
  "significant" finding would be expected by chance in most runs.
- *No plan truncation*: the first version cut the plan to the tool budget, which made a
  budget-starved run look *complete*. Steps now stay in the plan and are marked
  `skipped_budget`, and the report is *partial*.
- *AI call cap (8 s)*: with the provider overloaded, a single summary call took ~11 s
  before failing and held back a report that was already complete (1.4 s). The call now
  runs with a wall-time cap and failure only adds a limitation.
- *Vectorized permutation tests*: the Python-loop version took ~2.5 s of the chase
  study's 2.8 s warm time; vectorized batches cut it to 1.4 s (same seed, same test).
- *Ask routing*: `research.planner.detect` runs before the Phase 6 parser (whose "why
  did ..." rule would otherwise answer "not implemented"), but only for general
  questions: a match id or date, "the chase" of one match, or "find matches with a late
  collapse" (a Universal Search listing) stay on their existing routes -- three
  regression tests caught those overlaps.
**Added (additive)**: `search.patterns.InningsProfile` / `innings_profiles` /
`uncached_match_count` (phase lines per innings from the existing over states, so the
agent reuses the Detective fact cache); `POST /api/research`; `research` on the Ask
response.
**Measured**: warm runs 0.13-1.9 s with 3-6 tool calls and 0 match rebuilds; cold (no
warm-up) up to 8.8 s building 786 match analyses (docs/RESEARCH_AGENT.md §11).
**Status**: active.

## 2026-11-02 — Phase 18: Match Centre (Daily Matches) for all international formats

**Decision**: add every international Test / ODI / T20I from Cricsheet as a separate,
post-match "Daily Matches" section: the existing ingestion / rules / resolved-table
pipelines run once per format into their own dataset, combined into one DuckDB file with
a `format` column; a new `matchcentre` package builds a stored per-match analysis with a
ball-by-ball replay, player cards as of the match date, venue context and
historical-comparables projections. Design: `docs/MATCH_CENTRE.md`.
**User choices** (asked, not assumed): Cricsheet only (no paid live API); historical
comparables instead of a win-probability model; all formats; scoring areas only if the feed
provides coordinates (Cricsheet doesn't, so none -- rule 16).
**Why**:
- *A separate dataset, not the IPL database*: every IPL query assumes IPL-only rows; mixing
  10k internationals in would silently change every IPL number. The IPL engine is untouched.
- *Per-format builds*: ~4.8M deliveries as Pydantic models exceed memory in one pass.
- *Pointer publish*: the API holds the database open; Windows can't replace an open file,
  so `combine` writes a timestamped file and swaps a `CURRENT` pointer that the API checks.
- *Shared analytics, one new filter*: player cards call `get_batting_stats` /
  `get_bowling_stats` with an additive `AnalyticsFilters.match_format` instead of a new
  aggregate query (CLAUDE.md 15).
- *Comparables, documented and backtested* (rule 17): counts of earlier matches only, no
  hindsight; skill 0.48-0.57 vs base rate across formats. The ODI total range covers 70-75%,
  not 80% -- worded as a statement about the comparables, not this innings.
- *Rules additions* (rule 14): `retired not out` (not a team wicket), `handled the ball`,
  `hit the ball twice` (team wickets, not bowler) -- an unrecognized kind used to default to
  a team wicket. A shared maiden-over rule. No IPL number changes (none of these kinds occur
  in IPL data; IPL tests unchanged).
- *Custom SVG charts* for this section: the charts must redraw up to a moving replay
  cursor and share the strip's look; they only position values the API computed (rule 1).
**Bugs found while building**: NaN (pandas) read as a truthy "won by an innings" -- rows are
now read as dicts with real None; the first Test backtest excluded draws (overstated wins);
sparkline colours followed innings order instead of team; projection queries took 3.75 s per
ODI until `ball_states` was physically sorted (0.62 s).
**Measured**: per-format builds 170-182 s; combine 25-40 s; full ODI analysis ~2 s, stored
load 48 ms; feed 72-77 ms warm.
**Status**: active.

## 2026-11-02 — Phase 19: "Stadium night" design system (redesign, step 1 of the rollout)

**Decision**: replace the light/dark + navy-answer-surface styling with one dark theme:
near-black pitch with fixed floodlight glows and a faint grid, frosted-glass surfaces, a
lime interface accent, condensed display headlines (Barlow Condensed), Inter for text and
JetBrains Mono for numbers, a floating glass navigation bar with a sliding active pill, a
page-enter transition per section and staggered reveals (all disabled under
`prefers-reduced-motion`). Chosen by the user from three directions.
**How**: every existing token name (`--bg`, `--surface`, `--accent`, `--dash-*`,
`--wire-*`) is kept and re-pointed at the new `--pp-*` tokens in `index.css`, so every
page changed at once without touching component CSS; CLAUDE.md rule 20's wording
("navy answer surface") updated accordingly -- the rule itself is unchanged.
**Data colours are separate from interface colours**: a categorical palette
(#1d9bd1, #c97a18, #8a6cf0, #6f9e18, #df4f79, fixed order) run through the dataviz
validator on the #11161f surface -- all five checks pass (lightness band 0.48-0.67,
chroma, CVD worst adjacent ΔE 8.5, normal-vision 26.7, contrast). The first ordering put
green next to orange (CVD ΔE 2.9, fail) and was reordered. The lime accent is never a data
series. Teams = slots 1-2; replay events: four = 4, six = 3, wicket = 5; runs neutral.
**Dependencies** (rule 8, needed now): `@fontsource-variable/inter`,
`@fontsource-variable/jetbrains-mono`, `@fontsource/barlow-condensed` -- fonts bundled
with the app, so no runtime request to a font CDN and it works offline.
**Status**: active; page-by-page redesign follows.

## 2026-11-03 — Phase 19 steps 3-4: every page redesigned; real photos and ground maps

**Pages**: one shared `PageHero` (eyebrow, display title with a lime-to-cyan highlight,
one-line purpose) on Players, IPL Matches, Compare, Leaderboards, Archetypes, Search and
Credits; portrait hero on the player page (photo in a lime ring over a blurred copy, the
headline career figures); scoreboard hero on the IPL match page; shared glass form
controls, segmented mode switch, animated switches. Search was moved onto the Ask command
bar (it had silently lost its styling when the old `.ask-form` was removed in step 2).
**Rule 20 fixes found on the way**: the player stat grid printed raw field names
("OVERS DISPLAY") and unrounded rates -- now `StatTile` + `statLabel` + `formatStat`; the
leaderboard verdict printed "228.95322939866372 strike rate, qualified under
balls_faced >= 200" three times -- now "leads on strike rate with 228.95, qualified under
at least 200 balls faced" (new `QualificationThreshold.describe_words()`; `describe()`
unchanged for evidence/methodology) and shown once (`StoryView` no longer repeats the
conclusion; `ClaimCard hideStatement`); horizontal ranking charts drew #1 at the bottom
(Plotly order) -- `autorange: 'reversed'`; `/api/meta` sent the first season as "2007"
(start year) so the UI showed "2007-2026" for the IPL's 2008-2026 -- it now sends the raw
season code, which `season_labels` translates.
**Pictures** (`scripts/fetch_media.py` -> `frontend/public/media/{players,venues}.json`):
freely licensed Wikimedia Commons images, hot-linked (thumbnails), each with author and
licence shown where the picture is shown and on a `/credits` page.
- *Players by id, never by name* (rule 13): Cricsheet's register gives each player id its
  ESPNcricinfo id; Wikidata's P2697 (ESPNcricinfo id) + P18 (image) joins on that id.
  1,064 of 9,874 players get a photo; the project's own photo set still wins.
- *Grounds*: no shared id, so a ground is accepted only on an exact name/alias match (case
  and punctuation normalised, spaced initials joined: "M. A. Chidambaram" = "MA
  Chidambaram") to a Wikidata sports venue with coordinates, a single candidate, AND within
  75 km of a place with the city name our data records. The location check was added after
  "St George's Park" (Port Elizabeth) matched the English football centre of that name.
  17 renamed / sponsor-named grounds are mapped by a hand-checked list
  (`data/external/venue_wikidata_overrides.csv`), still location-checked. Result: 175 of
  413 grounds located (112 with a photo); 37 of 41 IPL grounds (1,202 of 1,243 IPL
  matches). 11 names shared by several grounds are skipped as ambiguous.
- Batched SPARQL instead of one search per ground: the per-ground search hit Wikidata's
  rate limit (429) within minutes; batched queries finish in about a minute. Requests are
  cached and honour Retry-After.
**Maps**: `leaflet` (dependency, rule 8: needed now for the requested maps), OpenStreetMap
tiles with their attribution always visible, loaded only when a map is shown (own chunk,
43 KB gzipped), tiles tinted to the dark theme, scroll-zoom off.
**Status**: active.
