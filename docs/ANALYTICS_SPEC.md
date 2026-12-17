# Analytics Specification

This document defines the formulas and cricket-rule semantics for every statistic the
system computes. It is the single source of truth for metric definitions — code
implements this spec, and any change to a formula's meaning must update this document
first (`CLAUDE.md` rule 11). All formulas operate over the canonical `Delivery` entity
(`DATA_MODEL.md`), not raw source fields.

## Phase 2: cricket rules engine — deterministic contracts

**Status: implemented.** This section is the permanent, exact contract for the
derived cricket-statistics fields produced by `src/ipl_intelligence/rules/` and
materialized in the `deliveries_enriched`, `dismissals_enriched`, and `innings_state`
Parquet/DuckDB tables (see `docs/DATA_MODEL.md` and `docs/DECISIONS.md` "Phase 2
derived-data strategy"). Every definition below was checked against the real
Cricsheet IPL dataset during Phase 2 development, not assumed — see the field-level
notes for what was actually observed. Per `CLAUDE.md` rule 14, no other module may
reimplement any of these rules; they must be consumed from `ipl_intelligence.rules` or
the enriched tables.

The rest of this document (below this section) predates Phase 2 and still refers to
the raw canonical field names as originally sketched in Phase 0 (`runs_batter`,
`extras_type`) rather than Phase 1's actual confirmed field names (`batter_runs`,
`wides`/`noballs`/`byes`/`legbyes`/`penalty` as independent optional columns — see
`docs/DATA_MODEL.md`). Where the two disagree, **this Phase 2 section and the actual
code are authoritative**; the rest of the document is retained as the original design
intent for Phase 3+ statistics not yet implemented, and should be read as "same idea,
correct the field names against `docs/DATA_MODEL.md` when implementing."

### Legal delivery

A delivery is legal (`is_legal_delivery = true`) unless it was called a wide or a
no-ball (`wides`/`noballs` present and non-zero). Byes, leg-byes, and penalty runs
occur on an otherwise-legal delivery and never affect legality — confirmed by
inspection that these can co-occur with a no-ball (28 real compound-extras cases) and
never change the delivery's legality.

```python
is_legal_delivery = (wides is None or wides == 0) and (noballs is None or noballs == 0)
```

Implementation: `ipl_intelligence.rules.deliveries.is_legal_delivery`.

### Batter ball faced

A delivery counts toward the batter's balls faced unless it was a wide. A **no-ball
DOES count** as a ball faced — the batter can play and be dismissed/score off it, even
though it isn't a legal delivery for the bowler's over. This asymmetry between
"counts as a batter ball" and "is a legal delivery" is intentional and must not be
simplified to treat wides and no-balls the same way.

```python
counts_as_batter_ball = (wides is None or wides == 0)
```

Confirmed by inspection: `batter_runs` is always 0 on a real wide delivery (0
counterexamples in 9876 real wide deliveries) — a batter cannot be credited with runs
off a delivery never fairly bowled to them.

Implementation: `ipl_intelligence.rules.deliveries.counts_as_batter_ball`.

### Bowler runs conceded

```python
bowler_runs_conceded = batter_runs + (wides or 0) + (noballs or 0)
```

Byes, leg-byes, and penalty runs are **never** charged to the bowler, regardless of
what else co-occurs on the same delivery (including on a no-ball).

**Important, confirmed-by-inspection nuance**: `wides` and `noballs` are each the
*full* extra-run value Cricsheet recorded for that illegal delivery, not always a flat
1-run penalty. A "5 wides" event has `wides = 5` (349 such deliveries exist in the
real dataset) and must be charged to the bowler as 5, not 1. The same holds for
`noballs` (observed values 1, 2, 3, 5 in the real data) — the formula above already
handles this correctly by using the field's actual value, but a naive
`+1`-per-illegal-delivery implementation would be wrong and must never be introduced.

Implementation: `ipl_intelligence.rules.deliveries.bowler_runs_conceded`.

### Team wicket

Whether the innings loses a wicket (the fall-of-wickets count increments). **True for
every dismissal kind except `retired hurt`.** A batter who retires hurt/ill is, by the
Laws of Cricket, "retired — not out": the team does not lose a wicket for scorecard
purposes. This is the one dismissal-shaped event in the real dataset (19 occurrences)
that is not a wicket at all in the statistical sense.

Consequence documented explicitly: Phase 1's `Innings.total_wickets` field counts
*every* dismissal-shaped row including `retired hurt` (Phase 1 deliberately deferred
all cricket-statistics judgment — see `docs/DATA_MODEL.md`). The correct
"wickets fallen" figure is `innings_state.rules_team_wickets`, which is always
`<= Innings.total_wickets`, differing by exactly the retired-hurt count for that
innings. Analytics code must use `rules_team_wickets`, never Phase 1's raw
`total_wickets`, when "wickets fallen" is the intended meaning.

Implementation: `ipl_intelligence.rules.dismissals.classify_dismissal` /
`NON_TEAM_WICKET_KINDS`.

### Bowler wicket

Whether the dismissal is credited to the bowler. **Never** derived as a naive
`player_out is not None` check. True only for: `bowled`, `caught`, `caught and
bowled`, `lbw`, `stumped`, `hit wicket`. False (but still a team wicket) for: `run
out`, `obstructing the field`, `retired out`, and the unobserved-but-recognized
`timed out`. Neither a team nor a bowler wicket: `retired hurt`.

All ten dismissal kinds actually observed in the real IPL dataset are classified
explicitly (`docs/DATA_MODEL.md` has the full list with real counts). A kind not in
this classification is never silently guessed: it's treated as `is_recognized=False`,
conservatively `is_bowler_wicket=False` and `is_team_wicket=True` (a wicket-shaped
event was unambiguously recorded; under-crediting a bowler is safer than
over-crediting one), and surfaced as an audit warning — see
`ipl_intelligence.rules.validate`.

Implementation: `ipl_intelligence.rules.dismissals.classify_dismissal` /
`BOWLER_CREDITED_KINDS`.

### Legal-ball <-> cricket over-notation conversion

Cricket overs are not decimal fractions. `legal_balls_to_cricket_notation(3905)`
returns `"650.5"` (650 completed overs + 5 balls — the digit after the decimal point
is a **ball count 0-5**, never a fraction). A separate function,
`legal_balls_to_numeric_overs`, returns the true decimal (650 + 5/6 = 650.8333...)
**for rate arithmetic only** (e.g. `economy = runs_conceded / numeric_overs`); it must
never be used for display. Implementation: `ipl_intelligence.rules.overs`.

### Innings score progression (running state)

For every delivery, `deliveries_enriched` carries:

- `legal_balls_bowled_before` — legal deliveries completed in this innings strictly
  before this one (the over/ball state entering this delivery).
- `legal_ball_number` — 1-based position among legal deliveries in the innings, for
  legal deliveries only; **null for illegal deliveries** (a wide/no-ball is not "the
  Nth legal ball" — it doesn't advance the bowler's over).
- `innings_runs_after_delivery` / `innings_wickets_after_delivery` — cumulative
  running totals, inclusive of this delivery. Both are non-decreasing within an
  innings by construction and checked as an invariant (`rules.validate`).

These are computed vectorized (pandas `groupby`/`cumsum` over `(match_id,
innings_number)` ordered by Phase 1's `delivery_index`), never via a Python
row-by-row loop over the full dataset. Implementation:
`ipl_intelligence.rules.innings_state.enrich_deliveries`.

### Innings total validation

`innings_state` cross-checks the rules-derived per-innings totals against Phase 1's
own `Innings` totals:

- `rules_total_runs == Innings.total_runs` and
  `rules_delivery_count == Innings.delivery_count` must hold with **zero exceptions**
  (both sides are sums/counts over the same delivery rows) — confirmed across the
  full real dataset.
- `rules_team_wickets <= Innings.total_wickets`, with the gap explained entirely by
  retired-hurt events (see "Team wicket" above) — also confirmed exactly across the
  full real dataset (14,686 = 14,705 − 19).

A genuine investigated finding, not silently resolved: Cricsheet flags 8 real innings
with a `miscounted_overs` annotation (an over where match officials recorded a
different real ball count than 6). In 7/8 cases, the ball-by-ball delivery log for
that exact over still contains exactly 6 rows (all legal) — the annotation's ball
count is **not** reflected in the per-delivery data at all. The 8th case's delivery
log does have 7 rows, but that's fully explained by an ordinary wide (6 legal + 1
illegal), not evidence of a genuine miscount. `legal_balls_bowled` is therefore
**never "corrected" against this annotation** — there is no reliable way to reconcile
the two without fabricating delivery data that doesn't exist in the source. The
affected innings are surfaced as a standing audit warning
(`rules.validate._validate_miscounted_overs`), every pipeline run, not silently
absorbed.

### Extras behavior

Every extras type observed in the real dataset (`wides`, `noballs`, `byes`,
`legbyes`, `penalty` — see `docs/DATA_MODEL.md`) is modeled as an independent optional
numeric field, because compound extras genuinely occur (28 real cases: no-ball+bye,
no-ball+legbye, penalty+wide). None of `byes`/`legbyes`/`penalty` ever affect
`is_legal_delivery`, `counts_as_batter_ball`, or `bowler_runs_conceded` — they matter
only to the innings' total runs (already captured in `total_runs`, unaffected by
Phase 2) and, in a future phase, to team extras totals (not implemented yet).

### Super Over handling policy

Every delivery and innings row carries `is_super_over` (joined from Phase 1's
`Innings.is_super_over`). **Default policy: Super Over deliveries are included in
`deliveries_enriched`/`dismissals_enriched`/`innings_state` alongside regular-innings
data, not excluded or separated into different tables.** All Phase 2 rules (legality,
batter ball, bowler runs conceded, wicket classification, running state) apply
identically regardless of `is_super_over` — a Super Over delivery is scored by the
same Laws of Cricket as any other.

This is a **default inclusion policy, not a statement that Super Overs belong in every
future statistic**: Phase 3+ analytics functions (career stats, leaderboards, etc.)
must explicitly decide whether to include, exclude, or separately break out Super Over
data using the `is_super_over` flag — the flag exists precisely so that choice is
never accidental. This document will record whichever default Phase 3 chooses when it
does; until then, no such choice has been made.

**Phase 3's choice (implemented)**: every `AnalyticsFilters` defaults to
`include_super_overs=False` — all Phase 3 batting/bowling/team stats and leaderboards
**exclude** Super Over deliveries unless a caller explicitly passes
`include_super_overs=True`. Rationale: a Super Over is a fundamentally different,
artificial mini-format (max 6 legal balls, min-sample distortions to average/economy)
and standard IPL statistics tables (career/season batting and bowling figures) do not
fold Super Over performance into a player's regular figures. See
`docs/DECISIONS.md` "Phase 3: Super Over default policy".

## Phase 3: core analytics (implemented)

Every formula below is implemented in `src/ipl_intelligence/analytics/` against
Phase 1's actual confirmed field names (`batter_runs`, `wides`/`noballs`/etc. — see
`docs/DATA_MODEL.md`) and Phase 2's rule-derived fields
(`is_legal_delivery`/`counts_as_batter_ball`/`bowler_runs_conceded`/
`is_bowler_wicket`/`is_team_wicket`), consumed via the `deliveries_resolved` /
`dismissals_resolved` fact tables (`ipl_intelligence.analytics.build`) — never
recomputed (`CLAUDE.md` rule 14). These definitions supersede the "Batting
statistics"/"Bowling statistics" sections above wherever the two differ (this section
is the exact, current contract; the sections above are the original Phase 0 design
intent, some of which used since-corrected field names).

### Matches vs. innings (batting)

An innings counts as "batted" if the player was **batter OR non-striker** at any point
in that (match, innings) — not only rows where they were specifically the striker.
Confirmed necessary by a real case found during Phase 3 development: RG Sharma, match
`501269` innings 2, was run out at the non-striker's end having never faced a single
ball — a genuine dismissed innings with 0 runs and 0 balls faced that a
striker-only definition would silently drop, undercounting both `matches` and
`innings`. `matches` = count of distinct `match_id` among these innings.

### Not-out determination

A batted innings is **out** iff a dismissal exists in `dismissals_resolved` for that
`(match_id, innings_number)` with `player_out_id` = this player and `is_team_wicket =
true` (i.e. every kind except `retired hurt` — see the Phase 2 section above).
Otherwise **not out**. This correctly handles the RG Sharma case above (out, despite
0 balls faced) and ordinary not-outs (innings ended with no qualifying dismissal).

### Highest score

`MAX(runs)` across a player's batted innings in scope. `highest_score_is_not_out` is
true if **any** innings tied for that maximum was not out (ties are rare; when they
occur, a not-out tie is reported as such rather than arbitrarily picking one).

### 30+ scores, fifties, hundreds

- `thirties_plus` = count of innings with `runs >= 30` — an **inclusive threshold
  count**, deliberately overlapping with fifties and hundreds (NOT a mutually
  exclusive bucket).
- `fifties` = count of innings with `50 <= runs < 100` — standard scorecard
  convention: a century is reported under `hundreds`, not double-counted here.
- `hundreds` = count of innings with `runs >= 100`.

This bucketing asymmetry (thirties_plus inclusive, fifties/hundreds mutually
exclusive) is intentional and matches how "30+ scores" is a different kind of
question ("how often did they pass 30") than "50s"/"100s" (a scorecard-style tally).

### Dot balls (batter, refined)

Refines the "Dot balls (batter)" definition above with the exact rule: a legal
delivery faced with `batter_runs = 0`, **excluding only the specific delivery on
which this player themselves was given out** (checked via
`dismissals_resolved.player_out_id`) — not "any delivery with any wicket." This
matters because a delivery can carry a wicket for the *non-striker* (e.g. a run out)
while the batter on strike genuinely played a dot ball; that dot must still count for
the striker.

### Bowler runs conceded / dot balls (bowler)

Unchanged from the Phase 2 section above (`bowler_runs_conceded`,
`is_legal_delivery AND total_runs = 0`). Note the **asymmetry with the batter's dot
balls**: a bowler's dot-ball count does **not** exclude the delivery on which a wicket
fell — a wicket-taking dot ball is still a dot ball from the bowler's perspective
(standard convention; "wicket maiden" overs are built on exactly this).

### Best bowling figures ranking

Ranked by **most wickets first, then fewest runs conceded** (e.g. `3/10` ranks above
`3/20`, and `4/50` ranks above `3/5`). Computed via `ORDER BY wickets DESC, runs_conceded
ASC` / Python `min(spells, key=lambda s: (-s.wickets, s.runs_conceded))`. Defined
across **all** spells bowled in scope, including wicketless ones — a player with zero
wickets in the filtered scope still gets their least expensive spell as "best" (it is
only `None` when they bowled no spells at all in scope). This matches standard
cricket-statistics convention (Cricinfo-style "BBI"/"BBM" columns).

### Phase 3: team match-result policy (hardening pass, supersedes the original "Team win percentage" section below)

**Status: resolved.** Phase 3's original report flagged this as deliberately
unimplemented; it is now implemented and tested.

Investigated by inspecting every real tie match in the dataset: of the 16 matches with
`Match.result_special == "tie"`, **all 16** have a recorded `Match.eliminator_winner`
(the team that won the Super Over used to decide the match) — 0 real cases where a tie
is left with no recorded resolution. `eliminator_winner` is always one of the two
competing teams in every case checked.

**Policy**: for team W/L/T/NR analytics (`ipl_intelligence.analytics.teams.get_team_record`),
a regulation tie **resolved** by a Super Over (`eliminator_winner` present) counts as
a **win for `eliminator_winner` and a loss for the other team** — not an ordinary tie.
A regulation tie **without** a recorded resolution (`eliminator_winner` is null) counts
as a genuine tie. Concretely, per match:

```
if result_special == "no result":     no_result
elif result_special == "tie":
    if eliminator_winner is not null:  win (eliminator_winner) / loss (other team)
    else:                              tie (unresolved)
else:                                  win (winner) / loss (other team)
```

`TeamRecord` exposes both the new, standings-oriented counts and the original
source-preserved counts side by side, so neither view is lost:

- `wins` / `losses` — include Super-Over-resolved ties (the new default).
- `ties` — **unresolved** ties only (0 in the real dataset today; the case is handled,
  not assumed impossible, since a future data refresh could include one).
- `regulation_ties` — every match with `result_special == "tie"`, regardless of
  resolution — the pre-policy tie count, fully preserved.
- `wins_via_super_over` / `losses_via_super_over` — the subset of `wins`/`losses` that
  came specifically from a resolved tie, so "regulation-only" standings remain
  reconstructable (`wins - wins_via_super_over` = regulation-only wins).

```
win_percentage = wins / (matches - no_results) * 100
```

`wins` here already includes Super-Over-resolved ties; no-result matches are excluded
entirely from the denominator (nothing was decided); an unresolved tie counts in the
denominator as a non-win. Undefined (null) when `matches - no_results = 0`. See
`docs/DECISIONS.md` "Phase 3 hardening: team match-result policy" for the full
investigation and rationale, including the deliberately-unimplemented alternative
(treating a Super-Over eliminator win identically to a full points-table win, which
this project does not model since IPL points allocation rules for a Super-Over-decided
tie are a separate, competition-specific concern not addressed here).

**Player statistics are unaffected**: this policy is match-level only (team win/loss
counting). It does not change `AnalyticsFilters.include_super_overs` (still defaults
to `False` for all batting/bowling player statistics — see "Super Over handling
policy" above) — a team's win/loss record can be affected by a Super Over's *outcome*
without that Super Over's *deliveries* ever entering a player's normal career figures.

### Team win percentage (original Phase 3 section, retained for history — see the policy above for the current, exact contract)

```
win_percentage = wins / (matches - no_results) * 100
```

Ties count in the denominator as a non-win (a tie has no `Match.winner`, independent
of any Super-Over eliminator that decided competition points); no-result matches are
excluded entirely (nothing was decided). Undefined (null) when
`matches - no_results = 0`. See `docs/DECISIONS.md` "Phase 3: team win percentage
convention" for why this specific convention was chosen over alternatives.

### Completed innings (for "lowest total" records)

An innings counts as **completed** if any of:

1. `rules_team_wickets = 10` (all out), or
2. `legal_balls_bowled >= Match.overs_scheduled * Match.balls_per_over` (full quota
   bowled), or
3. it is a successful chase (`target_runs IS NOT NULL AND rules_total_runs >=
   target_runs` — the batting team reached its target, regardless of wickets lost or
   overs remaining).

Condition 3 is why some real "lowest completed totals" are short D/L-adjusted chases
(e.g. 44/2 off 4.2 overs) rather than only "bowled out cheaply" innings — both are
genuinely completed innings, and forcing only condition 1 would incorrectly exclude a
legitimate short winning chase. Verified against three real D/L matches during Phase 3
development (matches `336025`, `392183`, `733993` — all `dls_applied = true`).

### Qualification thresholds (leaderboards)

See `ipl_intelligence.analytics.qualification.DEFAULT_QUALIFICATIONS` for the exact
configurable defaults (batting average: 10 innings; strike rate: 200 balls faced;
bowling average/strike rate: 10 wickets; economy: 300 legal balls — matching this
document's pre-existing economy figure). Pure count-based leaderboards (most runs,
most wickets, most fours/sixes) have **no default threshold** — they are inherently
self-selecting for high-volume players. Every leaderboard function accepts an
explicit `qualification` override.

## Foundational rule: legal deliveries (Phase 0 draft — superseded by "Phase 2" above)

A delivery is **legal** (`is_legal_delivery = true`) unless its extras type is `wide` or
`no_ball`. Byes and leg-byes occur on otherwise-legal deliveries and do not affect
legality.

- **Bowler's over/legal-ball count**: increments only on legal deliveries. An over
  consists of 6 legal deliveries, regardless of how many total deliveries (including
  wides/no-balls) were bowled.
- **Batter's balls faced**: increments on legal deliveries where the batter is on strike,
  **including no-balls in some scoring conventions but not wides** — see "Balls faced"
  below for the precise rule and its rationale.

## Batting statistics

### Runs (batter)

Sum of `runs_batter` across all deliveries where the player is the striker (`batter`
field), regardless of extras type. Runs scored off a no-ball (excluding the no-ball
penalty itself, which is an extra) count toward the batter's total; byes and leg-byes do
not, since they are not credited to the batter.

### Balls faced

Count of deliveries where the player is the striker and
`deliveries_enriched.counts_as_batter_ball = true` (the Phase 2 centralized field —
see "Phase 2: cricket rules engine" above). A wide is not faced by definition; a
no-ball **is** counted as a ball faced. This asymmetry with the bowler's legal-ball
count is intentional and must not be "simplified" to treat both the same way.

### Strike rate

```
strike_rate = (runs / balls_faced) * 100
```

Undefined (must return null/None with an explicit reason, not 0 or infinity) when
`balls_faced = 0`.

### Dismissals (batter) / Batting average

```
batting_average = runs / times_out
```

`times_out` counts innings where the batter was dismissed in a way attributable to the
batter's own tenure ending (all dismissal kinds count, including run-out, since the
batter's innings ended — this differs from bowler-credited wicket counting below).
Innings where the batter was **not out** (including retired hurt, if resumed status is
unresolved — see `DATA_MODEL.md` Open Questions) do not count as a dismissal for average
purposes but do count for runs. Average is undefined (null) when `times_out = 0`.

### Boundaries

`fours` = count of deliveries where `runs_batter = 4` and it was not affected by an
overthrow/extras miscount (batter-credited runs only, not all-run boundary edge cases —
document further if Phase 1 data reveals such edge cases exist).
`sixes` = count of deliveries where `runs_batter = 6`.

### Dot balls (batter)

Count of legal deliveries faced where `runs_batter = 0` **and no wicket fell on that
delivery** (a dismissal delivery is categorized as a wicket, not merely a dot, for
event-classification purposes — but note it may still be counted as a dot for strike
rate pressure metrics; this distinction must be kept explicit in function naming, e.g.
`dot_balls` vs `dot_balls_excluding_dismissal`, not conflated).

## Bowling statistics

### Wickets (bowler-credited)

Count of dismissals where `dismissals_enriched.is_bowler_wicket = true` (the Phase 2
centralized classification — see "Phase 2: cricket rules engine" above) **and** the
delivery's `bowler` field matches this player. Never derived from a naive
`player_out is not None` check. Run-outs (and similar fielding-only dismissals) are
**not** credited to the bowler even if they occur off that bowler's delivery.

### Runs conceded

Sum of `bowler_runs_conceded` (the Phase 2 centralized per-delivery field — see
"Phase 2: cricket rules engine" above) on deliveries bowled by this player. Never
computed from `total_runs` directly, and never reimplemented here — see
`ipl_intelligence.rules.deliveries.bowler_runs_conceded`.

### Economy rate

```
economy = runs_conceded / legal_balls_to_numeric_overs(legal_balls_bowled)
```

i.e. runs conceded per legal over (6 legal deliveries), not per total deliveries
bowled — use `ipl_intelligence.rules.overs.legal_balls_to_numeric_overs`, never a
hand-rolled `legal_balls / 6`. Undefined (null) when `legal_balls_bowled = 0`.

### Bowling average

```
bowling_average = runs_conceded / wickets
```

Undefined (null) when `wickets = 0` — must not silently return 0 or infinity; callers
must handle the null case explicitly (e.g. leaderboard sorting excludes null-average
bowlers rather than treating them as best or worst by a sentinel value).

### Bowling strike rate

```
bowling_strike_rate = legal_balls_bowled / wickets
```

Undefined (null) when `wickets = 0`.

### Dot balls (bowler)

Count of legal deliveries bowled where `runs_total = 0` (both batter runs and extras are
zero — a leg-bye still counts as a non-dot delivery for the bowler even though the
batter is not credited with the runs, since a run was conceded off the bowler's over
count).

## Phase 4: innings-phase analytics (implemented, supersedes the draft below)

**Status: implemented.** Phase boundaries are centralized in
`ipl_intelligence.analytics.phases.PHASE_OVER_RANGES`, expressed in Phase 1's
confirmed **0-indexed** `over_number` column (`docs/DATA_MODEL.md`) — not the
1-indexed cricket-overs numbering the Phase 0 draft below used:

| Phase | Cricket overs (1-indexed) | `over_number` range (0-indexed, inclusive) |
|---|---|---|
| Powerplay | 1-6 | 0-5 |
| Middle | 7-15 | 6-14 |
| Death | 16-20 | 15-19 |

`AnalyticsFilters.phase` (`"powerplay"`/`"middle"`/`"death"`) translates to an
`over_number BETWEEN lo AND hi` clause in `build_where` — since virtually every Phase
3/4 query already routes through `build_where`, phase filtering composes with
`get_batting_stats`, `get_bowling_stats`, `list_batting_innings`,
`list_bowling_innings`, `batting_leaderboard`, `bowling_leaderboard`, matchups, and
qualification thresholds automatically, with no separate "phase-scoped" functions.
Verified against the real dataset: a player's powerplay + middle + death figures sum
*exactly* to their unfiltered totals (runs, balls) with zero discrepancy.

**Shortened innings — no rescaling, no exclusion.** Superseding the Phase 0 draft's
"exclude non-standard-length innings" language: a shortened (rain-affected or
otherwise curtailed) innings simply contributes whatever deliveries it has to
whichever phase bucket their `over_number` falls in. An innings that ends after
`over_number` 5 contributes powerplay balls only and zero middle/death balls — this
requires no special-casing and is not a rescaled boundary, just the natural
consequence of a fixed, over-number-based definition. See `docs/DECISIONS.md` "Phase
4: shortened-innings phase policy".

**Super Over policy unchanged.** Phase filtering composes with, but does not alter,
the existing Super Over exclusion default (`AnalyticsFilters.include_super_overs =
False`) — a Super Over delivery at `over_number` 0 still falls "within" the powerplay
range mechanically, but remains excluded by the separate `is_super_over` clause unless
explicitly included, exactly as for an unfiltered query.

### Phase 0 draft (superseded by the implemented contract above)

Phase boundaries are defined by **over number**, not by legal-ball count, matching
standard T20 convention:

| Phase | Overs (1-indexed, inclusive) |
|---|---|
| Powerplay | 1-6 |
| Middle | 7-15 |
| Death | 16-20 |

This assumes a standard 20-over innings (`Match.overs_per_innings = 20`). For
rain-shortened matches with a reduced overs count, phase boundaries must be **explicitly
documented as not simply rescaled** until a decision is made (see Open Questions) —
default behavior is to exclude non-standard-length innings from phase-based leaderboards
rather than guess a rescaled boundary silently.

All batting/bowling formulas above apply identically within a phase filter — a phase
stat is the same formula applied to the delivery subset where `over_number` falls in the
phase's range.

## Phase 4: batter-vs-bowler matchups (implemented)

`ipl_intelligence.analytics.matchups.get_matchup(batter_id, bowler_id, filters=None)`
returns a `Matchup` — the head-to-head record, computed entirely from
`deliveries_resolved`/`dismissals_resolved`'s existing Phase 2 rule fields (no rule is
reimplemented): `runs`/`balls` use `batter_runs`/`counts_as_batter_ball` exactly as
Phase 3's batting stats do; `dismissals` counts only `is_bowler_wicket = true` events
(a run out while facing this bowler is correctly excluded); `dot_balls` uses the same
refined definition as Phase 3 batting (excludes only the specific delivery on which
*this batter* was dismissed, not any wicket on the delivery). A pairing that never
occurred under `filters` returns a valid all-zero `Matchup`, never an error — only an
unrecognized `player_id` raises `PlayerNotFoundError`.

**Discovery** (reverse questions, without needing both players specified) is a single
grouped SQL query per call, not a per-pair loop (`docs/DECISIONS.md`):
`batter_vs_bowlers(batter_id, metric=..., ascending=..., qualification=...)` and
`bowler_vs_batters(bowler_id, ...)` rank every opponent a player has faced/bowled to;
`most_frequent_matchups(...)` ranks every pair in the dataset (or scoped by
`filters`) by sample size. `metric` is one of `"balls"`/`"runs"`/`"dismissals"`/
`"strike_rate"`/`"dot_ball_percentage"`/`"fours"`/`"sixes"`; `ascending` (default
`False`) lets a caller ask for "lowest SR against X" as directly as "highest". Ties
break deterministically on the other player's `player_id`. No "dominance score" is
computed — every metric is exposed individually per `Matchup`, per the task brief's
explicit instruction not to hide multiple metrics behind a subjective formula.

Qualification reuses the existing `Qualification.min_balls_faced` field (no new
qualification concept was needed — a "minimum matchup balls" threshold is exactly a
minimum balls-faced threshold).

## Phase 4: player-vs-team and player-at-venue (no new functions — pure filter composition)

Both are **already fully expressible** via Phase 3's existing filters — no new
functions were added:

- Player vs. team: `get_batting_stats(AnalyticsFilters(player_id=X,
  opponent_team_id=Y))` / `get_bowling_stats(...)`.
- Player at venue: `get_batting_stats(AnalyticsFilters(player_id=X, venue_id=Y))` /
  `get_bowling_stats(...)`.
- Top scorers/wicket-takers/qualified SR/economy at a venue:
  `batting_leaderboard(metric, filters=AnalyticsFilters(venue_id=Y),
  qualification=...)` / `bowling_leaderboard(...)`.

This is deliberate, not an oversight — see the task brief's explicit instruction to
avoid API explosion when the existing filter infrastructure already expresses the
operation. Verified with real data: Kohli vs. Mumbai Indians (35 matches, 972 runs)
and Kohli at M Chinnaswamy Stadium, his home ground (96 matches, 3448 runs) — see
`tests/golden/test_analytics_reference.py`.

## Phase 4: comparison engine (implemented)

`ipl_intelligence.analytics.comparisons` composes `get_batting_stats`/
`get_bowling_stats` — it introduces no new formula. `compare_batting(player_ids,
filters)`/`compare_bowling(...)` return one stats object per player, all computed
under the *same* `filters` (so a comparison is apples-to-apples on season/phase/
opponent/venue). `batting_by_season(player_id, seasons=None, ...)` returns one
`BattingStats` per season, with `seasons` auto-discovered from the data when not
given (never hardcoded). `batting_career_vs_season(player_id, season, ...)` returns
`(career, season)` as a pair. None of these functions ever produce a verdict; they
return comparable structured facts only, per the task brief's explicit prohibition on
"Player A is better than Player B"-style conclusions.

## Phase 4: advanced qualified leaderboards (no new functions — filter composition)

Once `AnalyticsFilters.phase` existed, every combination the task brief asked for
("highest SR in death overs, min 200 balls", "lowest death economy, min 300 legal
balls", "most powerplay wickets", "most runs against a team", "highest SR at a venue",
"season-specific rankings", "phase + season + qualification combinations") was already
expressible through Phase 3's existing `batting_leaderboard`/`bowling_leaderboard`
plus `Qualification` — no new leaderboard function was written. Verified with real
data: `batting_leaderboard("strike_rate", filters=AnalyticsFilters(phase="death"),
qualification=Qualification(min_balls_faced=200))` puts AB de Villiers first — matching
his extremely well-documented real-world reputation as an elite T20 death-overs
hitter.

## Phase 4: record/performance search (implemented)

`ipl_intelligence.analytics.search` provides threshold-based search over existing
per-innings/match data: `search_batting_innings`, `search_bowling_innings`,
`search_team_innings_totals`, `search_successful_chases`, `search_match_aggregate_runs`
(the one genuinely new query — combined runs across both main innings of a match,
excluding Super Over innings). An empty list is the deterministic proof that no
matching event exists in the dataset (verified: no 200+ individual score exists in
this real dataset — `search_batting_innings(min_runs=200)` returns `[]`), never an
invented or omitted answer.

## Matchup statistics (batter vs. bowler) — Phase 0 draft (superseded by "Phase 4: batter-vs-bowler matchups" above)

A structured result, e.g.:

```json
{
  "type": "player_matchup",
  "batter": "...",
  "bowler": "...",
  "runs": 0,
  "balls": 0,
  "dismissals": 0,
  "strike_rate": null,
  "sample_size": 0
}
```

`runs`, `balls`, `strike_rate` use the batting definitions above, scoped to deliveries
where `batter` and `bowler` match the two players. `dismissals` counts dismissals in this
delivery subset regardless of `bowler_credited` (a matchup cares about "how did this
batter's innings end when facing this bowler," not just bowler-credited wickets) — this
must be exposed as two distinct fields if both meanings are needed
(`dismissals_bowler_credited` vs `dismissals_total`), not collapsed into one ambiguous
number.

`sample_size` (= `balls`) must always be included in the structured result so that any
consumer (CLI, API, AI narrative layer) can apply a minimum-sample warning without
recomputing it.

## Minimum sample size policy

Every leaderboard/ranking/"best" style analytics function must accept a configurable
minimum-sample parameter and must default to a sensible non-zero minimum rather than
defaulting to "no minimum." Suggested defaults (to be tuned once real data volumes are
seen in Phase 1, and recorded in `DECISIONS.md` if changed from these defaults):

| Stat type | Suggested minimum |
|---|---|
| Batter matchup | No hard minimum to compute, but `sample_size` always surfaced; UI/AI layer must caveat below ~6 balls. |
| Death-over batting leaderboard | 200 balls faced in the death phase |
| Economy-rate leaderboard | 300 legal balls (50 overs) bowled |
| Bowling-average leaderboard | 30 wickets |
| Situational/clutch leaderboard (e.g. "best in chases") | 10 qualifying innings |

A result below the configured minimum must not be silently omitted — the structured
result should indicate `meets_minimum_sample: false` so a caller can choose to show it
with a caveat rather than the caller having no way to know it was filtered.

## Match-level and match-intelligence statistics (Phase 8, implemented)

**Status: implemented.** This section replaces the Phase 0 outline below it (retained
for history) with the actual `ipl_intelligence.match_intelligence` contract. Every
figure here is read from `deliveries_resolved`/`dismissals_resolved`/`innings_state`'s
existing Phase 2/3 columns — no rule (legal-ball, wicket classification, runs
conceded) is reimplemented (CLAUDE.md rule 14).

### Delivery/over-state reconstruction

`match_intelligence.state.reconstruct_innings_deliveries` reads
`deliveries_resolved`'s own running-state columns directly
(`innings_runs_after_delivery`, `innings_wickets_after_delivery`,
`legal_ball_number` — see "Innings score progression" above) rather than
recomputing cumulative sums; `build_over_states` aggregates these into one `OverState`
per over actually present (a shortened innings simply has fewer overs — no rescaling,
matching the existing Phase 4 shortened-innings policy).

### Partnership

A partnership is a maximal run of consecutive deliveries sharing the same two-batter
pair (`{batter_id, non_striker_id}`), computed via a single vectorized SQL
gaps-and-islands pass over delivery order — not inferred from wicket-to-wicket
intervals, which would silently mishandle a non-striker run-out (the pair changes even
though the batter facing didn't get out). Partnership runs = the team's total runs
added during that stretch (all extras included, the standard cricket convention);
"balls" = legal deliveries only. See `match_intelligence.partnerships`.

### Collapse

A collapse is **not** one universal threshold — `match_intelligence.collapses.
CollapseCriteria` (`min_wickets`, `max_runs`, optional `max_legal_balls`) is
caller-configurable; the module's own `DEFAULT_CRITERIA` (4 wickets, 25 runs) is a
documented starting point, not a claimed cricket truth. Detection is a sliding scan
over wicket indices returning the largest non-overlapping qualifying window(s) per
criterion (see docs/DECISIONS.md "Phase 8: collapse detection is a sliding-window
scan"). Every `CollapseEvent` names the exact `criteria` it was detected under.

### Scoring swings (acceleration / slowdown / wicket cluster)

`match_intelligence.swings` compares consecutive non-overlapping over-windows
(`SwingCriteria.window_overs`, default 3) by run rate; a delta at or above
`min_run_rate_delta` (default 4.0 runs/over) reports an "acceleration" or "slowdown,"
and `>= min_cluster_wickets` (default 2) wickets in a window reports a
"wicket_cluster." No single "momentum number" is computed — every `SwingEvent` carries
the actual before/after `ScoringWindow` measurements.

### Chase pressure

`match_intelligence.pressure` reports, per over of a chase innings: target, score,
runs required, legal balls remaining, wickets remaining, current run rate, required
run rate, and a rolling "recent" scoring-rate/dot-ball/boundary/wicket window
(`RECENT_WINDOW_OVERS`, default 3). **Never a win probability or any other
manufactured percentage** (CLAUDE.md rule 17) — every field is directly measurable
from already-reconstructed over state. A revised (D/L) target's `target_overs` is
Cricsheet's own value, in cricket over-notation (see `rules.overs.
cricket_notation_value_to_legal_balls`, added this phase) — never recomputed.

### Turning-point candidates

`match_intelligence.turning_points` composes (never independently detects) the
already-evidenced outputs above into candidates of six kinds: `collapse`,
`acceleration`, `slowdown`, `wicket_cluster` (from collapses/swings),
`high_impact_partnership` (a partnership at or above `HIGH_IMPACT_PARTNERSHIP_RUNS`,
default 50), and `required_rate_spike` (required run rate rising by at least
`REQUIRED_RATE_SPIKE_DELTA`, default 2.0, between consecutive overs of a chase).
These are *candidates*, not a single subjective "the" turning point — every one
carries a `TurningPointEvidence` object and a deterministic, template-generated
`description` sentence stating the measured facts. A later AI layer (Phase 9) may
rank/explain these in prose; it may never invent a candidate not in this list
(`docs/AI_BOUNDARIES.md`).

### Biggest over

Directly derivable from `OverState.runs` (`max` over a match/innings's `over_states`)
— no dedicated function was needed; see `match_intelligence.state.build_over_states`.

### Phase 0 draft (superseded by "Phase 8" above)

These were named here so the contract shape was anticipated, not because they were
implemented in Phase 0:

- **Partnership**: runs and balls between a wicket falling and the next, attributed to
  the pair of batters at the crease.
- **Biggest over**: over (by team, by innings) with the highest `runs_total` sum.
- **Collapse**: a defined pattern (e.g. N wickets within M balls) — exact detection
  thresholds to be specified in Phase 5, not invented ad hoc in code.
- **Turning point / momentum change**: requires a defined win-probability or
  momentum model — explicitly out of scope for a formula definition until Phase 5
  designs it; must not be approximated by an LLM in the meantime (`AI_BOUNDARIES.md`).

## Investigation and evidence composition (Phase 9, implemented)

**Status: implemented.** `ipl_intelligence.investigation` never computes a cricket
statistic — every number in an `EvidenceItem`/`Finding` is read directly from an
already-built `match_intelligence.MatchIntelligence` object (CLAUDE.md rule 14). This
section documents the deterministic rankings and composition rules layered on top.

### Deterministic rankings (`investigation.rankings`)

Transparent, single-metric rankings over an existing `MatchIntelligence` — never one
unexplained composite "impact score":

- **Biggest partnership**: `max` over `mi.partnerships` by `runs` (optionally scoped
  to one innings).
- **Largest collapse**: `max` over `detect_collapses(...)` results by `wickets_lost`
  desc, then `runs_added` asc (a tie-break favoring the more concentrated collapse) —
  requires a `CollapseCriteria` the caller supplies; a criterion too coarse for the
  match's actual scale simply detects nothing (an honest empty result, not a forced
  match — see "Collapse" above for why one universal threshold isn't used).
- **Highest-scoring over**: `max` over `mi.over_states` by `runs`.
- **Largest required-rate increase**: the consecutive-over pair in `mi.chase_pressure`
  with the largest `required_run_rate` delta.
- **Most wickets in a window**: `most_wickets_in_window(mi, innings_number,
  window_overs)` scans **non-overlapping** windows starting at over 0 (matching
  `swings.SwingCriteria`'s existing convention) — two wickets one over apart but in
  different windows are NOT combined; this is a deliberate, documented choice, not an
  oversight (see the regression comment in `tests/unit/test_investigation_rankings.
  py::test_most_wickets_in_window`).
- **Phase breakdown / best-worst phase by run rate / phase comparison**: runs,
  wickets, legal balls, boundaries, dot balls, and run rate per powerplay/middle/death
  phase, summing exactly to the innings total (each delivery belongs to exactly one
  phase — no double counting).
- **`effective_winner`/`effective_loser`**: applies Phase 3's existing "a regulation
  tie resolved by a Super Over counts as a win for the eliminator_winner" policy
  (`ANALYTICS_SPEC.md` "Team match-result policy") to investigation-level questions —
  `mi.winner or mi.eliminator_winner`. This is the SAME policy, not a new one; see
  `docs/DECISIONS.md` "Phase 9: a real bug -- loss analysis didn't check for a
  Super-Over-resolved tie" for why this exists as a dedicated function rather than
  callers reading `mi.winner` directly.
- **`classify_strength(evidence_count)`**: `>=3` sources -> `"strong"`, `2` ->
  `"moderate"`, else `"limited"` — the one place evidence quantity becomes a
  qualitative label; never a fabricated confidence percentage.

### Evidence composition (`investigation.evidence.EvidenceCollector`)

Compact by construction — never a raw dump of `MatchIntelligence` or delivery-level
data (this phase's explicit "do not pass enormous raw dictionaries into the agent"
requirement). Each `add_*_evidence` function wraps an existing `match_intelligence`
result into one or more `EvidenceItem`s with a sequential `evidence_id` (`E1`, `E2`,
...): `add_chase_pressure_evidence` is deliberately the most compressed — the chase's
starting point, the single biggest required-rate jump (from `rankings.
largest_required_rate_increase`), and the ending point, not every per-over row.
`add_turning_point_evidence` wraps `mi.turning_points` candidates directly (their
`description` becomes `EvidenceItem.significance`) — it never generates a new
candidate.

### Investigation templates (`investigation.templates`)

One deterministic template function per `InvestigationType` (`match_explanation`,
`loss_analysis`, `chase_analysis`, `collapse_analysis`, `partnership_analysis`,
`turning_point_analysis`, `innings_comparison`), each producing a non-causal
conclusion and a list of `Finding`s that cite real `EvidenceItem` ids (see
`AI_BOUNDARIES.md` "Phase 9" for the causal-language rules). Two behaviors worth
naming explicitly:

- **`loss_analysis` validates `team_focus` against the real result before writing
  anything.** If `team_focus` equals `rankings.effective_winner(mi)`, the template
  returns an honest correction ("`{team}` did not lose this match — {team} won...")
  instead of fabricating a loss narrative — this is the fix for the real bug
  documented in `docs/DECISIONS.md`.
- **Turning-point clustering is per-innings, midpoint-proximity, not transitive range
  overlap.** An earlier implementation clustered candidates whose `over_range`s
  transitively overlapped across the WHOLE match, which let one wide-spanning
  partnership (e.g. overs 1-10) silently bridge unrelated events from both innings
  into one meaningless "corroborated by 8 pieces of evidence, overs 0-19" cluster.
  The fix groups candidates **within one innings only**, ordered by the midpoint of
  `over_range`, into a new cluster whenever the gap since the previous candidate's
  midpoint exceeds `CLUSTER_WINDOW_OVERS` (2.0 overs) — see `docs/DECISIONS.md`
  "Phase 9: turning-point clustering must be per-innings and midpoint-proximity, not
  transitive range overlap."

### Planner (`investigation.planner.investigate`)

The single entry point both the deterministic `nlu`/`ai` route and the AI-facing
`investigate` tool call (`QUERY_ENGINE_SPEC.md` "Phase 9"). Resolves an optional
`team_focus_text` through `query_engine.resolution.resolve_team`; an ambiguous
resolution is narrowed using the match's own `mi.teams` participant list before
raising `InvestigationError` with the real candidates — never a guess.

## Comparative intelligence and storytelling (Phase 10, implemented)

**Status: implemented.** `ipl_intelligence.story` never computes a cricket statistic
— every `DimensionResult.metric_values` entry is a direct field, or simple arithmetic
over already-computed fields, from `analytics.comparisons`/`analytics.matchups`/
`analytics.batting`/`analytics.bowling` (CLAUDE.md rule 14).

### Comparison dimensions

`story.comparison.build_comparison_story` builds these dimensions, depth-gated
(`AnswerDepth.QUICK` gets the first three only):

- **Core** (every depth): `runs`/`average`/`strike_rate` (batting) or
  `wickets`/`economy`/`average` (bowling) — direct `BattingStats`/`BowlingStats`
  fields.
- **Boundary/dot-ball control** (`ANALYSIS`+): `boundary_percentage` — derived as
  `(fours + sixes) / balls_faced * 100` from `BattingStats` fields (arithmetic over
  an existing result, not a new query); `dot_ball_percentage` — a direct field on
  both `BattingStats` and `BowlingStats`.
- **Phase performance** (`ANALYSIS`+): one dimension per powerplay/middle/death,
  built by calling `compare_batting`/`compare_bowling` again with
  `AnalyticsFilters(phase=...)` — the SAME comparison function every other dimension
  uses, just re-scoped, never a separate phase-comparison query engine.
- **Season progression** (`DEEP_DIVE` only): `batting_by_season`/`bowling_by_season`
  per player, plotted as evidence but not reduced to a single "leader" dimension
  (career trajectories aren't a single-number comparison).

Every dimension's direction (`story.directions`) is centralized and role-aware — a
bowler's `dot_ball_percentage` is `higher_better` (pressure), a batter's is
`lower_better` (more scoring); mixing these up would silently reward the wrong side,
which is exactly what `directions.py` exists to prevent (this phase's requirement 12).

### Weighting and normalization

Never applied automatically (this phase's requirement 7 — "do not force one
universal winner"). When a caller explicitly supplies a `story.models.WeightProfile`:

1. `story.weighting.validate_weight_profile` rejects an unknown dimension name, a
   negative weight, or a total that doesn't sum to 1.0 (±0.01 tolerance).
2. `story.normalization.normalize_dimension` direction-aware min-max scales each
   weighted dimension's raw values to `[0, 1]` **within the entities being
   compared** (1.0 = best in THIS comparison, not an absolute scale) — the one
   documented transformation (this phase's requirement 11).
3. `story.weighting.compute_weighted_score` sums `normalized_value * weight` per
   entity and returns `WeightedScore.contributions` — every entity's per-dimension
   contribution, individually inspectable, never folded into an opaque total (this
   phase's requirement 9's explicit "no secret universal player rating" ban).

The raw `DimensionResult`s remain on the `StoryResult` regardless of whether a
`WeightedScore` was computed — a weighted score is always presented ALONGSIDE the
per-dimension evidence, never in place of it.

### Sample size and qualification

`analytics.qualification.DEFAULT_QUALIFICATIONS` is reused directly for comparison
dimensions with a defined default (`average` -> `batting_average`, `strike_rate` ->
`strike_rate`, bowling `average`/`strike_rate`/`economy` -> their `bowling_*`/
`economy` keys) — checked independently in `story.comparison._qualifies` because
`get_batting_stats`/`get_bowling_stats` (unlike `batting_leaderboard`) never set
`meets_qualification` themselves (it's a leaderboard-specific field). A dimension
whose sample doesn't meet its qualification, or whose sample size is below 30, has
its resulting `Claim.strength` explicitly downgraded (never silently presented as
full-strength) and the shortfall named in `Claim.limitations`.

### Peak-season analysis (career stories)

`story.career`'s "best qualified rate season" (e.g. best strike-rate season) uses a
DELIBERATELY LOWER, season-scaled qualification
(`_SEASON_RATE_QUALIFICATION_BATTING`/`_BOWLING`, currently 60 balls/legal-balls)
than the career-level `DEFAULT_QUALIFICATIONS` (200/300) — one IPL season has far
fewer deliveries than a whole career, so applying the career threshold to a single
season would disqualify nearly every season. This is a documented, explicit,
consistently-applied choice (surfaced in every `PEAK_SEASON` evidence item's
`values["qualification"]`/`values["rate_qualification_threshold"]`), never a silent
invention (this phase's requirement 21: "do not silently define 'peak'"). When the
best-by-volume season and the best-qualified-rate season differ, the story states
both explicitly rather than picking one.

### Career trend

`story.career._career_trend` splits the chronologically-ordered seasons with a
defined value for the target metric into an early third and a late third and
compares their means — returns `None` (an honest "too little data" claim, never a
forced narrative) below 3 qualifying seasons. This is ONE explicit, documented
definition of "trend," not a claim to detect every possible career shape (this
phase's requirement 20: "do not force every career into the same narrative
template" — a career with too few seasons simply gets an honest limitation instead).

### Matchup stories

`story.matchup_story` requires evidence for BOTH halves of a "troubling matchup"
claim — suppressed scoring (strike rate < 100 AND dot% >= 40) AND frequent dismissals
(>= 3 dismissals at a rate of >= 0.5 per match) — before combining them into one
claim; either half alone produces a claim naming only that half (this phase's
requirement 37). Below `_SMALL_SAMPLE_BALLS` (12) balls, every claim is explicitly
weakened (`strength="limited"` plus a named limitation), matching the worked example
in this phase's brief almost verbatim.

### Match stories

`story.match_story.build_match_story` wraps Phase 9's `investigation.planner.
investigate` (`MATCH_EXPLANATION`, plus `TURNING_POINT_ANALYSIS` at `ANALYSIS`+ and
`INNINGS_COMPARISON` at `DEEP_DIVE`) — every `EvidenceItem`/`Finding` is re-presented
as a Phase 10 `Evidence`/`Claim`, never re-derived. The underlying
`InvestigationResult` is preserved as-is on `StoryResult.match_story`.

### Claim validator

`story.claims.validate_story_claims` is a practical, structural safety net (this
phase's requirement 17 — "do not attempt perfect formal natural-language
verification"): unknown evidence ids, numeric claims unsupported by their cited
evidence (with a small absolute tolerance for ordinary display rounding — see
`docs/DECISIONS.md`), unqualified superlatives (this phase's requirement 18 — "best"/
"most dangerous"/etc. require a qualifying phrase like "among qualified batters"),
and a "strong" claim resting on a small/unqualified sample. Never a hard block —
mirrors `ai.agent._grounding_warnings`'s "heuristic warning" philosophy exactly.

## Phase 13: Cricket Detective patterns (implemented)

Source of truth: `ipl_intelligence.search.patterns`. Every pattern is a deterministic
predicate over Phase 8 `MatchIntelligence` evidence -- no event detection is
reimplemented. Every threshold is a field of `PatternThresholds` (defaults below),
validated, and overridable per query (`CricketQuery.pattern_thresholds`). Over numbers
are 0-indexed; "death" = overs 15-19. Super-over innings never match. `strength` ranks
results within one pattern; it is never a probability and is not comparable across
patterns.

| Pattern | Rule (defaults) | Strength |
|---|---|---|
| collapse | >= 4 wickets for <= 25 runs (`collapse_min_wickets`, `collapse_max_runs`; Phase 8 sliding wicket-window detection) | wickets / (runs + 1) |
| recovery | a collapse, and an acceleration swing (3-over window run rate up >= 4.0, `acceleration_min_run_rate_delta`) whose later window starts after the collapse's final over | run-rate rise |
| collapse_and_recovery | exactly the recovery rule | runs added after the collapse ended |
| late_collapse | a collapse whose first wicket fell in over >= 15 | as collapse |
| slow_start_acceleration | an acceleration swing whose slow window starts by over 5 (`slow_start_max_start_over`) at <= 7.0 runs/over (`slow_start_max_run_rate`) | run-rate rise |
| partnership_rescue | a partnership >= 50 (`rescue_min_partnership_runs`) starting at/after a collapse's last wicket and within 1 over of it (`rescue_max_gap_overs`) | runs / 50 |
| successful_comeback | the chase was won, the required rate reached >= 11.0 (`comeback_min_required_rate`) and >= 2.0 above its starting value, target / scheduled overs (`comeback_min_rate_rise`) | peak required rate |
| chase_pressure_spike | two consecutive over-end chase points with required rate rising >= 3.0 (`pressure_spike_min_delta`), both <= 36 | largest rise |
| close_finish | a tie; or won by <= 5 runs; or by <= 2 wickets; or with <= 2 balls to spare | tie 1.0; runs 1 - m/10; wickets 1 - min(w/3, balls/6) |
| low_scoring_win | winning total <= 140 (`low_scoring_max_total`) in a completed, non-DLS, full 20-over match | (140 - total) / 140 |

Each match states WHY (`why_matched`: the rule with the measured values), a
`timeline` of score states (e.g. `42/0 -> 48/4 -> 168/4`), and the batting side's
`result` ("won", "lost", "tied (won super over)", "no result"). Changes from the
Phase 13 draft definitions are recorded in `docs/DECISIONS.md` "Phase 13: Detective
pattern definitions corrected".

### Universal Search condition semantics

- **Wickets before score N** (`Checkpoint.before_score`): wickets down on the last
  delivery before the score first reached N. A wicket on the delivery that reaches N
  fell AT N, not before it. If N was never reached, every wicket counts.
- **State after K overs** (`after_over = K-1`): the running state at the end of that
  over; for an innings that ended earlier, its final state.
- **Runs required after K overs**: target - score after that over (floored at 0).
  "Off the last M overs" assumes 20 scheduled overs.
- **A batter's checkpoint** (`after_balls = B`): the batter's runs/strike rate on the
  last delivery with <= B balls faced; `None` (no match) if they never faced B balls.
- **Chase successful**: innings 2 runs >= target (DLS target when applied).
- **Result**: relative to the batting side of the innings evaluated (win / loss / tie
  / no result).
- **Aggregate rate searches** (batter/bowler strike rate, average, economy) apply
  `DEFAULT_QUALIFICATIONS` unless the query sets its own volume floor; the applied
  minimum appears in the interpretation (Minimum sample size policy).

## Phase 15: Player DNA (implemented)

A data-derived profile of HOW a player plays, used to find players with a similar
style. (Numbered Phase 15 by its brief; this repository has no Phase 14 section.)
Code: `src/ipl_intelligence/dna/`.

**Source.** Every dimension is a ratio of fields of the existing `BattingStats` /
`BowlingStats` rows that `batting_leaderboard` / `bowling_leaderboard` compute for
every player in one grouped query -- overall and with `AnalyticsFilters(phase=...)`
for each phase (8 queries for both roles, Super Overs excluded, rules-derived legal
balls / bowler runs / bowler wickets, striker-or-non-striker innings). No new cricket
aggregation exists in this module (CLAUDE.md rules 1, 14, 15); golden tests cross-check
each dimension against independent per-player `get_batting_stats` / `get_bowling_stats`
calls.

**Batting DNA** (12 dimensions):

| Dimension | Definition |
|---|---|
| Strike rate | runs per 100 balls faced |
| Batting average | runs per dismissal (undefined with no dismissals) |
| Boundary frequency | (fours + sixes) per 100 balls faced |
| Six share of boundaries | sixes / (fours + sixes) x 100 -- power vs placement |
| Dot-ball rate | the existing `dot_ball_percentage` |
| 30+ score rate | `thirties_plus` (inclusive: every innings >= 30) per 100 innings |
| Conversion of starts | (fifties + hundreds) / `thirties_plus` x 100 -- undefined with no 30+ innings |
| Powerplay / middle-overs / death-over strike rate | strike rate in that phase; needs >= 60 balls faced in it |
| Powerplay usage, death-over usage | the phase's balls faced / all balls faced x 100 (an opener's / finisher's signature) |

**Bowling DNA** (10 dimensions): economy; dot-ball rate; boundaries conceded (fours +
sixes conceded per 100 legal balls); bowling strike rate (legal balls per bowler
wicket); bowling average; powerplay / middle-overs / death-over economy (each needs
>= 60 legal balls in the phase); powerplay usage and death-over usage (share of legal
balls bowled in the phase).

The raw 50+ rate was deliberately not used: average, 30+ rate and 50+ rate move
together and would triple-weight one idea; conversion captures something distinct.
"Pressure" is represented by the death-over dimensions -- the analytics filters have no
chasing / setting split, so no chasing dimension exists (see Limitations).

**Sample-size safeguards.** A DNA needs **500 balls faced** (batting) or **500 legal
balls bowled** (bowling); below that the player gets no standardized profile, no
traits, and is never in the similarity population (the response says why, with the
player's actual sample). A phase-rate dimension needs **60 balls in that phase**,
otherwise it is missing (with the reason) rather than computed from a handful of balls.
On the current dataset: 140 qualified batters, 152 qualified bowlers.

**Normalization.** Per role, over qualified players only:
- *percentile* = share of qualified players with a lower value (ties half) -- a
  position in the distribution, not a rating; shown in the dimension's own direction
  ("cheaper than 94%", "faster than 81%");
- *z* = (value - mean) / population std, clipped to +-3 (0 if the std is 0).

**Similarity.** For two qualified players of the SAME role, over the dimensions both
have (at least 75% of the role's dimensions, else no score):
- `similarity` = cosine(z_a, z_b): 1 = same shape of profile (deviating from the
  qualified average in the same directions), 0 = unrelated, -1 = opposite;
- `typical_gap` = sqrt(mean((z_a - z_b)^2)), in standard deviations -- the magnitude
  cosine ignores (a mildly and an extremely aggressive hitter point the same way).
"Most similar" ranks by similarity, ties by the smaller gap. Batters are only ever
compared with batters and bowlers with bowlers.

**Explanation (always shown with a score).** Per-dimension contribution to the cosine
is z_a x z_b / (|z_a| |z_b|). *Shared traits* = up to 3 dimensions with the largest
positive contribution where both players are >= 0.5 sd from the average on the same
side; *differences* = up to 2 dimensions with the largest |z_a - z_b| >= 1 sd. Each
is stated with both players' actual values and the qualified median. A player's own
*traits* are the dimensions with |z| >= 1, strongest first. A player whose profile is
close to average on most dimensions (RMS z < 0.5) is flagged: their matches are less
distinctive.

**Interpretation / limitations.** DNA describes style relative to other qualified IPL
players, not quality, and a similarity is a style match, never a rating or "X% as
good". Dimensions are equally weighted; tempo-related dimensions (strike rate, dot
rate, boundary frequency, the three phase strike rates) are correlated, so tempo
carries more of the batting similarity than any other idea. Careers are pooled across
seasons (a player whose style changed is summarized as one profile). No chasing split,
batting position, bowling type (spin/pace) or fielding -- none is computed or in the
data (bowling style isn't recorded at all).

## Phase 16: Player archetypes (implemented)

Code: `src/ipl_intelligence/dna/archetypes.py`. Built on the Phase 15 DNA.

**Input.** Every qualified player of the role (500+ balls), as their standardized DNA
vector (z-scores, clipped +-3). A missing phase dimension counts as 0 (the average)
for clustering only.

**Clustering.** k-means with k-means++ initialization, a fixed seed (16) and 12
restarts (lowest within-cluster sum of squares kept), for each k in 4..8; splits whose
smallest cluster holds fewer than 4% of players are discarded; the chosen k has the
highest mean silhouette (ties -> smaller k). Fewer than 4 only separates batting order
(or new ball / death / other); more than 8 leaves clusters of a handful of players.
On the current data: batting k = 5, bowling k = 4, mean silhouettes 0.20 and 0.23 --
real tendencies with overlapping edges, not hard types, which is why each player's fit
is reported (clear, or between two archetypes: the second-nearest centre is within 15%
of the nearest).

**Factors** (mean of the listed z-scores, sign-adjusted so + reads as the factor):
- batting: *scoring tempo* (strike rate, boundary frequency, the three phase strike
  rates, minus dot-ball rate); *six-hitting power* (six share); *consistency*
  (average, 30+ rate, conversion); *top-order usage* (powerplay share); *late-order
  usage* (death-over share);
- bowling: *control* (minus economy, dot-ball rate, minus boundaries conceded, minus
  the three phase economies); *wicket threat* (minus strike rate, minus average);
  *new-ball usage*; *death-over usage*.

**Naming rule** (applied to each cluster centre's factors; no cluster or player is
labelled by hand -- a golden test re-derives every name from its factors):
- noun -- batting: "opener" if top-order usage >= 0.5 (and >= late-order), "finisher"
  if late-order usage >= 0.5, else "middle-order batter"; bowling: "new-ball and
  death-overs bowler" if both usages >= 0.5, "new-ball bowler" / "death-overs bowler"
  if one is, "middle-overs bowler" if both <= -0.5, else "all-phase bowler";
- adjective -- the strongest style factor with |score| >= 0.35: tempo +/- "Explosive" /
  "Steady", power "Power-hitting" / "Placement", consistency "Consistent" / "Cameo",
  control "Economical" / "Expensive", wicket threat "Wicket-taking" / "Low-threat";
  none -> "Balanced";
- "Anchor" (batting): tempo <= -0.4 while consistency is not clearly below average
  (> -0.35) -- slow scoring not explained by failing;
- two clusters with the same name get the next-strongest adjective as well.

**Evidence per archetype:** factor scores, defining dimensions (|centre z| >= 0.5) with
the members' actual mean value vs the qualified median, the 5 members closest to the
centre, and cohesion (mean member distance to the centre).

## Phase 16: Weakness Hunter (implemented)

Code: `src/ipl_intelligence/dna/weakness.py`. Only players with a DNA for the role are
assessed; anything below these bars is not reported at all.

| Area | Rule |
|---|---|
| Profile | a quality DNA dimension in the bottom quarter (weakness) / top quarter (strength) of qualified players, in its own good direction (strike rate higher, dot rate lower, economy lower, ...). Style dimensions (six share, phase usage) are never strengths or weaknesses. |
| Phase | the same for the phase strike rate / economy, needing **120 balls in the phase** (the DNA's 60 describes; a weakness claim needs more). |
| Dismissal types (batting) | a type's share of the player's dismissals vs the pooled share for qualified batters: one-sided binomial test (normal approximation, continuity-corrected) on **30+ dismissals**, **Bonferroni-adjusted across the 6 types (p < 0.05)**, and at least 5 percentage points higher. Counts: `analytics.dismissal_patterns.dismissal_kind_counts` (team wickets by `kind`, `player_out_id`, Super Overs excluded). |
| Bowler matchups (batting) | dismissed more often by one bowler than by all bowlers: **exact one-sided Poisson test**, 30+ balls and 3+ dismissals, **Bonferroni-adjusted across every bowler faced 30+ times (p < 0.05)** -- bowler-credited dismissals, as in every matchup. |
| Batter matchups (bowling) | a batter scoring 30%+ faster off the bowler than the bowler's overall runs per 100 balls, over 36+ balls (a gap-and-sample rule: runs per ball have no simple exact test). |

Strength labels: *strong* = bottom/top 10% or adjusted p < 0.01; *moderate* otherwise.
Every finding states the player's value, its reference, the sample, and (for tests) the
adjusted p-value. Every report lists what was checked, so "no weakness" reads as
"checked, none passed". Findings describe; they never state a cause.

**Cross-feature "similar but stronger"** (`dna/crossquery.py`): target = the player's
most severe weakness that is a DNA dimension (a named area maps to one via the phase
vocabulary / area words), else -- stated in the result -- their lowest-ranked quality
dimension; pool = the 25 most similar players (Phase 15); result = those at least 0.5
standard deviations better on the target, most similar first.

**Limitations.** Opponent-team and venue splits aren't assessed (per-player filtered
queries cost ~0.5 s per team; see `docs/DECISIONS.md`). No chasing split (no such
filter). Bowling-side matchups use a gap rule rather than a test. Dismissal types
compare with qualified batters as a whole, not same-role peers (an opener faces more
new-ball lbw chances than a finisher). Archetypes are recomputed from the current data
-- adding seasons can change cluster boundaries and names.

## Phase 17: Research agent definitions (implemented)

Full design: `docs/RESEARCH_AGENT.md`. The definitions a research verdict depends on:

- **Innings in scope**: regular innings of full 20-over matches with a result (win /
  loss / tie). Rain-reduced chases (target set for fewer than 20 overs) and no-results
  are excluded. A chase is innings 2. Periods: "after Y" = from (Y+1)-01-01, "since Y" =
  from Y-01-01, "before Y" = to (Y-1)-12-31 (as Universal Search).
- **Phase run rate of an innings** = phase runs / (phase legal balls / 6), only when the
  innings has at least 6 legal balls in that phase. Phase lines come from Match
  Intelligence over states (rules-derived legal balls and team wickets).
- **Required run rate after 15 overs** = the Match Intelligence required rate at the end
  of over 15 of the chase (after over 6 for the powerplay variant).
- **Chase phase measure verdict**: *supported* if the team is worse than other teams'
  chases (permutation test, Holm-adjusted across the six measures, p < 0.05) **and**
  worse in its lost than its won chases (permutation test, p < 0.05, each group >= 5);
  *mixed* if exactly one holds; otherwise *not supported*. Fewer than 10 chases: every
  hypothesis *inconclusive*.
- **Recovered after N early wickets** = the batting side lost at least N wickets inside
  the phase (default 3 in the powerplay) and won the match. Per team: exact two-sided
  binomial test against the league rate, Holm-adjusted across teams with at least 8
  such innings.
- **On course after 15 overs** = a chase at most 4 wickets down with a required rate of
  at most 10 runs per over. **Late collapse** = the Cricket Detective `late_collapse`
  pattern in that chase. Per team: binomial test against the league rate, Holm-adjusted.
- **Player phase change**: strike rate = 100 x runs / balls in the phase for each period;
  significance by a permutation test that resamples whole innings; league adjustment
  multiplies each earlier innings' runs by (league later-period rate / league
  earlier-period rate) and re-tests. Default split: the first of the player's last
  three seasons with data.
- **Team phase weakness**: the team's per-innings phase run rate vs other teams'
  (permutation test). Candidate players: Phase 16 "similar but stronger" searches for the
  team's two main batters in the phase (>= 60 balls), squad members excluded.
- Permutation tests: 4,000 resamples, seed 17, two-sided, p = (count + 1) / (4,000 + 1).

## Phase 18: international formats (implemented)

Full design: `docs/MATCH_CENTRE.md`.

**Dismissal kinds** (rules additions; none occur in the IPL data, so no IPL number moves):
`retired not out` is NOT a team wicket (like `retired hurt` -- before this, an unrecognized
kind defaulted to a team wicket, which would have cost a Test side a wicket); `handled the
ball` and `hit the ball twice` are team wickets not credited to the bowler (Laws 33/34
before 2017 / Law 34); `timed out` was already classified and is now observed.

**Maiden over** (`rules.overs.is_maiden_over`): a complete over of `balls_per_over` legal
balls, bowled by one bowler, with zero bowler runs (byes / leg-byes don't spoil it; wides
and no-balls do). An over shared by two bowlers is nobody's maiden.

**Format phases** (`matchcentre.formats`, overs 1-based here):
- T20I: powerplay = the first powerplay the source records for the innings (fallback
  overs 1-6), middle = to over 15, death = 16-20.
- ODI: powerplay = the first recorded powerplay (fallback overs 1-10), middle = to over 40,
  death = 41-50. Old ODIs' batting / fielding powerplays don't change these labels.
- Test: overs 1-20 (new ball), 21-80, 81+ ("second new ball due" -- not recorded when
  taken). A Super Over is one phase.

**Targets**: limited overs use the source's (DLS-revised) target and its overs; a Test's
4th innings needs (opponent's total in innings 1-3 − own total in innings 1-3 + 1), totals
including penalty runs. Follow-on = the same side batting in innings 2 and 3 of a Test.

**Partnerships**: a stand ends at a team wicket or a change of the batting pair; a stand
interrupted by a retirement keeps the wicket number it was for.

## Phase 18: comparables (implemented)

At the end of each over (limited overs) or every 10 overs of a Test's 4th innings, from
`ball_states` (state after each legal ball), same format and gender, matches with
`start_date` < this match's, each past innings counted once (its nearest state):

- **Chase** (limited overs, innings 2 with a target; pool excludes DLS-affected matches,
  no-results and non-regulation lengths): same wickets in hand, runs needed within ±r and
  balls left within ±b, windows (5, 6), (10, 12), (15, 18), (25, 30), (40, 48), the first
  with ≥ 30 innings. Reported: won / lost / tied, win share with a Wilson 95% interval.
- **Total** (limited overs, innings 1; not for DLS matches): same balls bowled and wickets,
  score within ±5, 10, 15, 25, 40; the 10th / 50th / 90th percentile of runs added,
  added to the current score.
- **Test 4th innings**: same wickets in hand, runs needed within ±r, overs bowled in the
  match within ±o, windows (15, 30), (30, 60), (50, 90), (80, 120); won / drawn / lost.

Validation (`matchcentre.comparables.backtest`; results in docs/MATCH_CENTRE.md §6): Brier
score against the base-rate baseline, reliability by 20-point bins, and the share of final
totals inside the 10th-90th range.

## Non-negotiable behaviors

- Every function above returns a structured (Pydantic) result, never a formatted string.
- Division-by-zero cases return an explicit null/undefined marker with the reason
  (e.g. `"reason": "no_balls_faced"`), never 0, never infinity, never a silently omitted
  field.
- No formula here may be changed without updating this document and recording the change
  and its impact in `DECISIONS.md` (`CLAUDE.md` rule 11).
