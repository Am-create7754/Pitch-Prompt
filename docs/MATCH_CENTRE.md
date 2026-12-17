# Match Centre — Daily Matches (Phase 18)

Every international Test, ODI and T20I in Cricsheet (men's and women's), analysed ball by
ball after the match ends, presented in its own section of the app ("The Match Wire",
`/daily`). Code: `src/ipl_intelligence/matchcentre/`, `api/routers/matchcentre.py`,
`frontend/src/pages/Daily*.jsx`, `frontend/src/components/daily/`.

## 1. Data freshness — post-match, not live

The project's chosen source is Cricsheet (no paid live API). Cricsheet publishes a match
after it ends, usually within a day or two, so the section is honest about being
**post-match analysis, not a live feed** (it says so on the page). The "replay" re-plays
the recorded match ball by ball; nothing is streamed.

## 2. Dataset

| Format | Matches | Deliveries | Build time (measured) |
|---|---|---|---|
| Test | 921 | 1,773,275 | 177 s |
| ODI | 3,226 | 1,707,795 | 182 s |
| T20I | 5,845 | 1,319,691 | 170 s |

Raw files: Cricsheet's `tests_json.zip`, `odis_json.zip`, `t20s_json.zip` (17 + 22 + 23 MB),
extracted under `data/raw/intl/{tests,odis,t20s}` (git-ignored).

Each format goes through the **existing** pipelines — ingestion (Phase 1), rules
(Phase 2), resolved tables (Phase 3) — into `data/processed/world/<format>/`, because 4.8M
deliveries as Pydantic models don't fit in memory in one pass (15.7 GB machine). `combine`
then writes one DuckDB file with a `format` column on every table plus `ball_states`
(one row per legal ball, for the projections), as `cricket_<timestamp>.duckdb`, and
atomically swaps a `CURRENT` pointer. The API reopens on its next request after a swap, so
a daily sync never needs a restart and never replaces a file the server has open (which
Windows forbids).

Coverage is Cricsheet's: e.g. V Kohli's Test record matches exactly (9,230 runs at 46.85,
30 hundreds) but Cricsheet has 112 of his T20Is (3,963 runs), not all of them. Every page
states the coverage start ("records of men's T20 internationals from 2005-02-17, up to the
day before this match").

Schema findings (inspected, not assumed — CLAUDE.md rule 3) and their handling are in
`docs/DATA_MODEL.md` "Phase 18".

## 3. Commands

```
python -m ipl_intelligence.matchcentre build --download    # all three formats, then combine
python -m ipl_intelligence.matchcentre combine             # rebuild only the combined database
python -m ipl_intelligence.matchcentre sync --days 7       # recently added matches -> rebuild -> store analyses
python -m ipl_intelligence.matchcentre precompute --days 14
python -m ipl_intelligence.matchcentre backtest --format T20 [--gender female] [--since 2023-01-01]
```

`sync` downloads Cricsheet's `recently_added_{2,7,30}_json.zip` (all competitions), keeps
only international Tests / ODIs / T20Is, writes new or revised files, rebuilds only the
changed formats, combines, and builds + stores the analysis of every new match. Measured on
2026-11-02: 61 files checked, 12 other competitions skipped, 49 internationals already
present.

Every sync attempt (new matches, nothing new, or a failure) writes
`data/processed/world/sync_status.json`: when it checked, what it added, and the newest
match date Cricsheet had published **in any competition**. `/api/matchcentre/coverage`
returns it and the page shows "Checked Cricsheet <time> · Cricsheet's newest upload
<date>". When Cricsheet's newest upload is not newer than our newest match and is 2+ days
old, the page says Cricsheet hasn't published newer matches yet — so a gap (on 2 Nov 2026,
nothing after 25 Oct in any competition, the 2- and 7-day archives identical) is never
mistaken for missing data. A failed check keeps the last good facts and says so.

**Daily schedule** (Windows): `scripts\daily_sync.cmd` runs the sync and appends to
`data\processed\world\sync.log`. Register it once (from a PowerShell window):

```
$a = New-ScheduledTaskAction -Execute "cmd.exe" -Argument '/c "C:\Users\amber\OneDrive\Desktop\PitchPrompt\scripts\daily_sync.cmd"'
$t = New-ScheduledTaskTrigger -Daily -At 8:00AM
$s = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName "PitchPrompt Daily Match Sync" -Action $a -Trigger $t -Settings $s
```

`-StartWhenAvailable` runs a missed 08:00 check as soon as the machine is on. Remove with
`Unregister-ScheduledTask -TaskName "PitchPrompt Daily Match Sync"`. The API needs no
restart after a sync (pointer publish, §2).

## 4. What one match's analysis contains (`MatchAnalysis`)

- **Header**: format, gender, event, venue, dates, toss, result line (innings victories,
  DLS, ties with Super Over winner, draws, awarded matches), player of the match.
- **Per innings**: total (including innings-level penalty runs), overs, run rate,
  declared / follow-on, target (DLS-revised for chases; for a Test's 4th innings,
  opponent total − own earlier total + 1), extras breakdown, batting card (with arrival
  order, rule 15), bowling card (overs, maidens, dots, wides, no-balls), fall of wickets,
  partnerships (a stand interrupted by a retirement keeps its wicket number), format
  phases, every over (runs, wickets, cumulative, bowlers), scoring breakdown.
- **Timeline**: every delivery with the state after it — score, overs, both batters'
  runs/balls, the bowler's figures, the partnership, the chase equation — and events
  (four, six, wicket, 50/100/…, new batter, new bowler, partnership and team milestones).
- **Player cards**: each player's career in this format **as of the day before the
  match** — from the existing `analytics.batting` / `analytics.bowling` functions with a
  format + date filter, never a new aggregate query.
- **Venue profile**: earlier matches at the ground in this format and gender — average
  first-innings score, highest total, wins batting second (limited overs) or draws (Tests).
- **Projections**: "what history says" (§6).
- **Notes**: what the data can't show (no shot direction → no wagon wheel, rule 16; no
  session/day per ball in Tests), DLS, coverage.

Stored once as gzip JSON (`data/processed/world/analysis/<id>.json.gz`, ~30-60 KB for a
limited-overs match), rebuilt when `ANALYSIS_VERSION` changes. Measured: a full ODI
analysis builds in about 2 s; loading a stored one takes 48 ms.

## 5. Format phases

See `docs/ANALYTICS_SPEC.md` "Phase 18: format phases". Limited overs use the powerplay
span the source **records** for that innings; Tests are split by ball age (overs 1-20,
21-80, 81+ "second new ball due" — the source doesn't record when it was taken).

## 6. "What history says" — historical comparables

At the end of every over (every 10 overs of a Test's 4th innings) the analysis finds past
innings of the same format and gender, **from matches that started before this one**,
that passed through a similar state, and reports what happened next: wins / losses / ties
(or draws) of comparable chases, or the 10th / 50th / 90th percentile of what comparable
first innings went on to make. Definitions in `docs/ANALYTICS_SPEC.md` "Phase 18:
comparables". It is a count of real matches, shown as counts with a Wilson interval and
labelled "not a forecast" — CLAUDE.md rule 17 allows a probability-shaped number only as a
documented, validated model, so it was backtested:

| Backtest (matches since 2023; Tests since 2020) | Chase points | Brier | Base-rate Brier | Skill | 10th–90th range coverage |
|---|---|---|---|---|---|
| T20I men (150 matches) | 390 | 0.111 | 0.250 | 0.56 | 79.5% |
| T20I women (120) | 319 | 0.106 | 0.246 | 0.57 | 80.8% |
| ODI men (150) | 1,119 | 0.125 | 0.249 | 0.50 | 74.6% |
| ODI women (120) | 735 | 0.130 | 0.252 | 0.48 | 70.0% |
| Test men, 4th innings (80) | 615 | 0.089 | 0.181 | 0.51 | — |

Reliability bins track closely (e.g. ODI men: projected 6% / 30% / 50% / 70% / 94% vs actual
10% / 33% / 52% / 72% / 94%). The ODI total range is **narrower than its label**: 8 in 10 of
the comparable innings fall inside it, but only 70-75% of actual totals did — the page
words it as "8 in 10 of them (the comparables)", never as a claim about this innings.
The first backtest version excluded drawn Tests and so overstated wins; fixed (draws count
as not won) before the numbers above.

## 7. Feed and tags

`GET /api/matchcentre/feed?days=&format=&gender=` — matches of the newest N match days in
the dataset, grouped by day, each with innings scores, per-over sparkline points and
deterministic **tags** (rules in `service.match_tags`): Super Over, Tied, Rain-affected
(DLS), Innings victory, Follow-on, Last-over finish (chase won with ≤ 6 balls left), Narrow
win (≤ 2 wickets; ≤ 5 / 10 / 25 runs in T20I / ODI / Test), Big margin (≥ 70 / 150 / 300
runs, or ≥ 9 wickets), 200+ / 350+ / 550+ total, Collapse to under 80 / 120 / 100 (all
out), Big chase (won chasing 190+ / 320+). The "pick of the day" is the newest day's match
with the strongest tags. Feed measured at 72-77 ms warm.

Other endpoints: `GET /api/matchcentre/coverage`, `GET /api/matchcentre/matches/{id}`
(gzip; 404 `not_found`, 503 `data_not_ready` when the dataset isn't built).

## 8. The section's design

A separate section, deliberately not the usual sidebar + navbar + grid:

- **Masthead** with the section tag ("● Daily match analysis") and one sentence defining
  what the section does, plus three scoreboard stats (newest match, matches in 21 days,
  internationals on record) and the source line.
- **Format / gender dials** and a horizontal **day rail** (each day with a dot per match,
  coloured by format).
- **Pick of the day**, then every match as a **scoreboard ticket**: a stub (format, gender,
  date), the two sides with badge, score and overs, a run-progress sparkline (one colour
  per team, matching its badge), the result and tag stamps.
- **Match page — broadcast replay**: a floodlit scoreboard hero; a replay deck with
  play / speed / wicket / innings jumps and the **match strip** (every delivery a tick:
  height = runs, colour = dot / runs / four / six / wicket) that is also the scrubber
  (pointer and keyboard); an event flash; the crease panel (both batters with photo or
  initials, the bowler, the stand, the chase equation, this over's balls); "what history
  says"; and a **new-batter / new-bowler card** that slides in during playback.
- Synced charts drawn in SVG up to the cursor: run progress (full width), runs per over
  with phase dividers and wicket caps, and the projection track.
- Scorecards per innings (tabs), partnership ladder, fall of wickets, how the runs came,
  the ground, and the data notes.

Responsive down to 375 px with no horizontal scroll (checked in the browser).

## 9. Tests

- `tests/unit/test_world_ingestion.py`, `test_rules_dismissals.py` / `test_rules_overs.py`
  additions — Test/ODI parsing, new dismissal kinds, maiden overs.
- `tests/unit/test_matchcentre.py` — phases, dismissal text, result lines, tags, sync
  filter, store safety.
- `tests/golden/test_matchcentre_reference.py` — the real Perth 2016 Test scorecard, the
  DLS India v Pakistan 2017 ODI, a tied T20I with a Super Over, invariants on 36 random
  matches, no leakage in cards / venue / projections, feed + store round trip, backtest.
- `tests/unit/test_api_matchcentre.py` — endpoints, errors, the not-built 503.
- `frontend/src/components/daily/daily.test.jsx` — section tag, tickets, filters, lead
  story, replay scrubbing, wicket/innings jumps, scorecards, arrival card (fixtures
  captured from the real API).

## 10. Limitations

- Post-match only (Cricsheet). A paid live API would need its own adapter.
- No wagon wheel / pitch map / ball speed: not in the data (rule 16).
- Tests: no session or day per ball; the second new ball's timing isn't recorded.
- Coverage starts in the 2000s and misses some early matches.
- Projections are counts of comparable past matches, calibrated by backtest; the ODI
  total range is narrower than 80%.
- A daily sync rebuilds a whole format (~3 min); incremental rebuilds are future work.
