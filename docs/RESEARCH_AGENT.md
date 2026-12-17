# Research Agent (Phase 17)

A bounded, evidence-first research workflow for multi-part cricket questions ("Why did
CSK struggle in away chases after 2020?"). It plans a study, runs existing deterministic
tools under a hard budget, tests each hypothesis, looks for counter-evidence, and
returns a structured report. Code: `src/ipl_intelligence/research/`.

## 1. Architecture

```
question
  -> planner.plan_question        (deterministic: cue words + understanding/entities)
       [only if no study fits, and AI is allowed: planner.plan_with_ai -> one call that
        CHOOSES a study + parameters from an enum schema -> re-planned deterministically]
  -> ResearchPlan                 (scope, hypotheses + evidence required, steps, budget,
                                   stopping conditions)
  -> executor.run_steps           (allowlisted tools only, budget checked before every call)
  -> study.followup               (at most one round of extra steps, e.g. a worked example)
  -> study.evaluate               (statistics -> Evidence -> verdicts -> synthesis, charts)
  -> service.run_research         (status, limitations, optional grounded AI summary,
                                   measured metrics) -> ResearchReport + chart specs
```

Modules:

| File | Role |
|---|---|
| `model.py` | Pydantic contracts: `ResearchBudget`, `Scope`, `Hypothesis`, `PlanStep`, `ResearchPlan`, `Evidence`, `Test`, `HypothesisFinding`, `Verdict`, `Statement`, `Example`, `ResearchMetrics`, `ResearchReport`. |
| `planner.py` | Deterministic planner, period parsing, `detect()` (database-free pre-check for the Ask route), AI study chooser. |
| `tools.py` | The allowlisted adapter layer (below). |
| `executor.py` | Runs steps: reference resolution, dependency skipping, budget enforcement. |
| `studies.py` | The five research designs: hypotheses, steps, stopping conditions, evaluation. |
| `stats.py` | Seeded permutation tests, two-proportion z, exact binomial, Wilson interval, Holm correction. |
| `service.py` | `run_research(question, connection, provider=None, budget=None, allow_ai_planning=True)`. |

Entry points: `POST /api/research` (`api/routers/research.py`) and `POST /api/ask` (the
agent routes research questions before the Phase 6 parser; see §8). The browser renders
the report with `frontend/src/components/research/ResearchReportView.jsx`.

No new infrastructure: no vector store, no agent framework, no queue. numpy (already
installed through pandas) is the only numerical library used.

## 2. Planner

The deterministic planner picks one of five studies from cue words plus resolved entities
(`understanding.interpret.analyze`, `search.executor._resolve_team` with franchise
renames merged, the understanding layer's dominant player candidate):

| Study | Chosen when | Needs |
|---|---|---|
| `weakness_candidates` | "solve/fix/replace" + "weakness" | a team and a phase |
| `recovery_frequency` | "recover/bounce back" + "N wickets" | — (default 3 wickets, powerplay) |
| `late_collapse` | "collapse" + "late" | — |
| `player_phase_change` | a player + "improve/decline/change/significant" | a player |
| `chase_diagnosis` | "chase" + (a team or "struggle") | a team |

Periods follow Universal Search: "after 2020" = from 2021-01-01, "since 2020" = from
2020-01-01, "before 2024" = to 2023-12-31, "between 2019 and 2022", "in 2016". For a
player study the year becomes the split between the earlier and later periods; with no
year, the later period is the player's last three seasons with data.

Outcomes: `planned`, `needs_input` (e.g. "Team X" -> "Which team?" with the same question
filled in with real team names), or `unsupported` (with example questions). Nothing runs
until a plan exists.

Every plan carries: the question, scope (team/player/phase/period/parameters and notes
such as "home grounds aren't recorded"), hypotheses (statement, metric, evidence
required, counter-checks, tools), ordered steps with dependencies, the budget and the
stopping conditions.

**AI planning** (only when the rules find no study, AI is enabled and the provider is
usable): one call with a single tool, `choose_research_study`, whose schema is an enum of
the five studies plus typed parameters (team/player names as written, phase enum, years
2007-2030, wickets 1-6). The choice is turned into a canonical question and planned by the
same deterministic planner (`planned_by = "ai"`), so the model's words never reach a tool.
Invalid choices, no tool call, provider errors and timeouts all become `unsupported`.

## 3. Tools (the adapter layer)

A fixed allowlist in `tools.TOOLS`. Each tool validates its arguments with a Pydantic
model, takes no SQL, table or column names, and wraps an existing capability:

| Tool | Wraps | Expensive |
|---|---|---|
| `innings_scan` | Universal Search `candidate_innings_rows` (full 20-over matches with a result) | no |
| `phase_profiles` | Detective fact cache `get_match_facts` -> per-innings phase lines, required rates, batters' runs | yes |
| `detective_scan` | Cricket Detective `scan_patterns` (collapse, late_collapse, partnership_rescue, recovery, chase_pressure_spike, successful_comeback) | yes |
| `player_phase_innings` | `analytics.batting.list_batting_innings` | no |
| `player_season_trend` | `analytics.comparisons.batting_by_season` | no |
| `league_phase_rate` | `analytics.batting.batting_leaderboard` (no qualification) | no |
| `team_phase_batters` | `batting_leaderboard` with a team filter (rename ids merged) | no |
| `similar_stronger` | Phase 16 `dna.crossquery.stronger_search` | no |
| `match_investigation` | Phase 9 `investigation.planner.investigate` (loss analysis) | no |

The one additive change outside `research/` is `search.patterns.InningsProfile` (phase
lines per innings, built from the Match Intelligence over states already computed for the
Detective cache) plus `uncached_match_count`, so the agent never rebuilds match analysis
it already has.

## 4. Workflow and limits

`ResearchBudget` (defaults): 16 tool calls, 60 s, 1,500 match rebuilds, 2 AI calls, 8 s
per AI call. The executor checks the call count and elapsed time before every step, and
for expensive tools, how many matches would have to be rebuilt. A step past a limit is
marked `skipped_budget`; a step whose dependency failed or was skipped is
`skipped_dependency`; a tool exception becomes `failed` with a short error (never a raw
traceback). Plans are never silently truncated: every planned step appears with its
status, and any step not `done` makes the report `partial` and adds a limitation naming it.

Follow-ups run once (never a loop): the chase study investigates the heaviest failed
chase; the player study adds the period splits and league baselines; the weakness study
searches for similar-but-stronger players for the team's two main batters in the phase.

## 5. Evidence model

Every `Evidence` item carries: id, hypothesis, direction (`supports` / `contradicts` /
`context`), a plain statement, metric, value and comparison value with unit, sample and
sample unit, the filters applied (team, period, innings type, phase ...), the source tool
and the plan steps it came from, the entities involved, and the statistical test used
(name, statistic, p-value, Holm-adjusted p-value where several were compared). A golden
test asserts that every evidence item points at a real tool and at steps that actually
ran, and re-derives the headline numbers from independent tool calls.

## 6. Tests, verdicts and counter-evidence

Tests (all in `stats.py`, seeded, innings as the resampling unit):

- rates per innings: two-sided permutation test on the difference in means (4,000 resamples, seed 17);
- strike rates: permutation test resampling whole innings (runs and balls together);
- proportions: two-proportion z-test; one team vs the league: exact two-sided binomial;
- intervals: Wilson 95%; several comparisons in one study: Holm correction.

Verdicts (`alpha = 0.05`):

| Verdict | Meaning |
|---|---|
| `supported` | the evidence clears the test (for chase phase measures: worse than other teams after Holm correction **and** different between the team's lost and won chases) |
| `mixed` | exactly one of those two holds — reported as mixed, never rounded up |
| `not_supported` | neither holds; the finding lists the contradicting evidence |
| `inconclusive` | below the minimum sample (chases < 10, groups < 5, a team's innings < 8) or the data couldn't be collected |

Counter-evidence is checked by design, not only when convenient:

- the premise itself is a hypothesis (H0 "did they actually struggle?");
- each phase measure is tested both against other teams and between the team's own wins and losses;
- the chase study always tests an alternative explanation (bigger targets);
- the player study scales the change by the league-wide change over the same periods, and checks whether it held across the later seasons;
- the weakness study first tests whether the weakness exists at all.

## 7. Report

`ResearchReport`, rendered in this order: question -> executive finding -> plan (scope,
hypotheses, steps with tool, status and time, stopping conditions) -> findings by
hypothesis (verdict, summary, evidence ids) -> supporting metrics -> counter-evidence ->
charts -> player/team/match examples -> limitations -> synthesis. Synthesis statements
are tagged **OBSERVED** (cites evidence ids), **INTERPRETATION** or **LIMITATION**.

Charts use the existing `VisualizationSpec` contract and only plot numbers already in
the evidence: chase phase run rates and wickets vs other teams, chase win rate by season,
team rates with a league reference line, a player's season trend with the earlier-period
level, a team's phase run rates vs other teams. No decorative charts.

## 8. AI boundaries

The LLM may: choose a study from the enum (only when the rules find none), and write an
optional plain-English summary of the finished report. It may not: write SQL, pick tools
or arguments, compute or estimate a number, add evidence, change a verdict, or claim
causation. The summary receives only the executive finding, verdicts, summaries and
limitations; it is **withheld** (and a limitation says so) if it contains any number
that doesn't appear in the report's own evidence. Every AI call is capped at 8 s; a slow
or failing provider leaves a complete deterministic report and a limitation line. With
no provider at all the agent is fully functional (only the AI study chooser and the
summary are absent). On `/api/ask`, research questions are planned deterministically
only (`allow_ai_planning=False`); `/api/research` allows AI planning when `ai_enabled`.

Language rules (CLAUDE.md 16-19) are enforced by construction and pinned by a golden test
that scans every hypothesis, finding, evidence statement and synthesis line: no "caused",
"led to", "would have", "win probability" or "% better". Counterfactual questions
("could have solved") are answered with measured profile matches plus an explicit
limitation that how a player would have performed elsewhere can't be established.

## 9. Failure behaviour

| Situation | Result |
|---|---|
| Not a research question | `unsupported` + example questions (Ask falls through to the normal pipeline) |
| Missing team / phase | `needs_input` (Ask: a clarification with concrete options) |
| Tool raises | step `failed`; dependants `skipped_dependency`; affected hypotheses `inconclusive`; report `partial` |
| Budget reached | remaining steps `skipped_budget`; `metrics.budget_exhausted`; report `partial` |
| Too few matches | every hypothesis `inconclusive`, executive finding says why |
| AI unavailable / slow / ungrounded | deterministic report unchanged; summary absent; limitation added |

## 10. Real examples (real dataset, measured 2026-09-30)

These are outputs, not fixtures. Nothing in the code refers to these questions.

- **"Why did CSK struggle in away chases after 2020?"** — premise not supported: CSK won
  54.3% of 35 chases vs 53.4% for other teams (p = 0.922). Two phase measures are *mixed*
  (powerplay wickets lost, required rate after 15 overs: different between CSK's won and
  lost chases, not worse than other teams). CSK's chases had *fewer* collapses than other
  teams' (11.4% vs 27.4%, p = 0.040) -- counter-evidence to the premise. Targets were not bigger. "Away" can't be
  derived (home grounds aren't in the dataset) and the report says so. 6 tool calls.
- **"Which teams recovered most often after losing 3 wickets inside the powerplay?"** —
  league rate 24.1%; highest Delhi Capitals (42.3% of 26), not significant after Holm
  correction across 14 teams. 3 tool calls.
- **"Was Kohli's improvement in the death overs actually significant ...?"** — later
  period 2024-2026: 186.92 -> 199.01 (+12.09, p = 0.607); the league death strike rate rose
  154.69 -> 171.61 over the same periods, so the league-scaled change is -8.35. Not
  supported. 5 tool calls.
- **"Find teams that looked strong initially but frequently collapsed late ..."** — on
  course after 15 overs = required rate <= 10 with at most 4 wickets down; league
  late-collapse rate 6.3%, highest Deccan Chargers (33.3% of 12), no team stands out after
  correction; chases with a late collapse were lost 80.6% of the time vs 6.7% without
  (p < 0.001, an association). 3 tool calls.
- **"Which players could have solved Mumbai Indians' middle-over weakness ...?"** — the
  weakness itself isn't supported (difference -0.02 runs per over); profile matches with
  stronger middle-overs numbers: DA Warner, RD Gaikwad, PD Salt, TM Head, P Simran Singh
  (squad members excluded). 5 tool calls.

## 11. Performance (measured, same machine, 2026-09-30)

| Question | Tool calls | Cold (no warm-up) | Warm (API after start-up) |
|---|---|---|---|
| CSK chases | 6 | 7.3 s (415 matches built) | 1.4 s |
| Recovery | 3 | 8.8 s (786 matches built) | 0.13 s |
| Kohli death | 5 | 1.3 s | 1.0 s |
| Late collapse | 3 | 0.4 s | 0.3 s |
| MI weakness | 5 | 2.4 s | 1.9 s |

The API warms the Detective fact cache at start-up, so match rebuilds are 0 in normal
use; the uncached-match budget protects every other caller. The vectorized permutation
tests cut the warm chase study from 2.8 s to 1.4 s. An optional AI summary adds at most
the 8 s cap. LLM calls: 0 on the deterministic path; at most 2 (study chooser + summary).

## 12. Limitations

- Five research designs. A question outside them is `unsupported`, never improvised.
- Associations only; the report never claims causation or a counterfactual.
- Home/away, weather, pitch and toss-intent aren't in the dataset.
- Rain-reduced chases and no-results are excluded from phase comparisons.
- Batting-side studies only (phase run rates, collapses, strike rates); bowling-side
  research designs are not implemented.
