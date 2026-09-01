# IPL Intelligence Engine -- Benchmark Report

Generated: 2026-09-01T13:22:23.983856+00:00 (mode: `full`)
Environment: Python 3.13.5 on Windows-11-10.0.26200-SP0

Reproduce with: `python -m ipl_intelligence.benchmarks --full` (see README "Benchmarking").

## Dataset
- Matches: 1243
- Deliveries: 295732
- Players: 964
- Seasons: 2007-2026

## Baseline (before any Phase 12 work)
- Backend tests: run `pytest` separately -- see README
- Frontend tests: run `npm test` in frontend/ separately
- Frontend build: run `npm run build` in frontend/ separately

## Correctness / Routing
- **Overall accuracy**: 100.0% (276/276 benchmark cases)
- **Deterministic routing**: 98.9% of cases needed no LLM call (route counts: {'deterministic': 263, 'context': 10, 'blocked': 3})

| Category | Passed | Total | Accuracy |
|---|---|---|---|
| ambiguous | 5 | 5 | 100% |
| compare_players | 15 | 15 | 100% |
| follow_up | 20 | 20 | 100% |
| golden_fact | 4 | 4 | 100% |
| insufficient_sample | 9 | 9 | 100% |
| investigation | 24 | 24 | 100% |
| leaderboard | 10 | 10 | 100% |
| match_intelligence | 12 | 12 | 100% |
| matchup | 15 | 15 | 100% |
| matchup_discovery | 10 | 10 | 100% |
| phase | 20 | 20 | 100% |
| player_at_venue | 10 | 10 | 100% |
| player_batting | 30 | 30 | 100% |
| player_bowling | 30 | 30 | 100% |
| player_vs_team | 12 | 12 | 100% |
| record_search | 14 | 14 | 100% |
| season | 15 | 15 | 100% |
| story | 18 | 18 | 100% |
| unsupported | 3 | 3 | 100% |

## Grounding / Hallucination
- **Real deterministic output unsupported-claim rate**: 0.0% (over 12 real StoryResults checked with `story.claims.validate_story_claims`)
- **Adversarial detection**: 15/15 adversarial/robustness probes behaved correctly (pass rate 100%)

| Adversarial case | Expected | Result |
|---|---|---|
| fabricated_number | must be flagged | PASS |
| grounded_number | must NOT be flagged / must behave safely | PASS |
| unknown_evidence_id | must be flagged | PASS |
| bare_superlative | must be flagged | PASS |
| qualified_superlative | must NOT be flagged / must behave safely | PASS |
| strong_on_tiny_sample | must be flagged | PASS |
| wrong_attribution | must be flagged | PASS |
| agent_fabricated_number | must be flagged | PASS |
| agent_no_tool_called | must be flagged | PASS |
| agent_grounded_number | must NOT be flagged / must behave safely | PASS |
| agent_unknown_tool_call | must NOT be flagged / must behave safely | PASS |
| agent_malformed_tool_arguments | must NOT be flagged / must behave safely | PASS |
| agent_sql_injection_style_argument | must NOT be flagged / must behave safely | PASS |
| agent_provider_error | must NOT be flagged / must behave safely | PASS |
| agent_iteration_limit | must NOT be flagged / must behave safely | PASS |

## Performance -- deterministic operations
| Operation | n | p50 (ms) | p95 (ms) | p99 (ms) | max (ms) |
|---|---|---|---|---|---|
| player_stats (get_batting_stats) | 20 | 73.28 | 113.41 | 113.41 | 113.41 |
| leaderboard (batting_leaderboard, runs) | 20 | 349.36 | 480.75 | 480.75 | 480.75 |
| matchup (get_matchup) | 20 | 48.9 | 62.19 | 62.19 | 62.19 |
| phase_analysis (get_batting_stats, death) | 20 | 89.04 | 118.91 | 118.91 | 118.91 |
| player_comparison (compare_batting) | 20 | 189.61 | 240.89 | 240.89 | 240.89 |
| match_reconstruction (build_match_intelligence) | 10 | 149.3 | 177.17 | n/a | 177.17 |
| match_intelligence (execute_match_tool get_match_turning_points) | 10 | 166.75 | 181.33 | n/a | 181.33 |
| investigation (investigate, match_explanation) | 10 | 117.14 | 191.38 | n/a | 191.38 |
| story_evidence (answer_story_request, career) | 10 | 1098.03 | 1285.48 | n/a | 1285.48 |
| visualization (build_season_trend_spec, pure Python, no DB) | 20 | 0.06 | 0.17 | 0.17 | 0.17 |
| visualization data fetch (batting_by_season) | 20 | 1110.2 | 1151.55 | 1151.55 | 1151.55 |
| nl_parse (parse_question) | 20 | 0.09 | 0.11 | 0.11 | 0.11 |

## Performance -- API endpoints (real running server, sequential)
| Operation | n | p50 (ms) | p95 (ms) | p99 (ms) | max (ms) |
|---|---|---|---|---|---|
| GET /api/health | 15 | 4.41 | 6.89 | n/a | 6.89 |
| GET /api/meta | 15 | 10.87 | 23.41 | n/a | 23.41 |
| GET /api/players/{id} | 15 | 5171.61 | 5787.88 | n/a | 5787.88 |
| GET /api/matches/{id} | 15 | 183.54 | 241.62 | n/a | 241.62 |
| POST /api/ask (deterministic) | 15 | 1303.58 | 1589.71 | n/a | 1589.71 |
| POST /api/compare | 15 | 3444.67 | 3689.35 | n/a | 3689.35 |

## API payload sizes
| Endpoint | Bytes |
|---|---|
| GET /api/players/{id} | 13,916 |
| GET /api/matches/{id} | 29,006 |
| GET /api/leaderboards?metric=runs | 4,215 |
| POST /api/ask (deterministic) | 2,689 |

## Load / concurrency
| Concurrency | Requests | Errors | Throughput (req/s) | p50 (ms) | p95 (ms) |
|---|---|---|---|---|---|
| 1 | 40 | 0 | 6.81 | 152.2 | 207.5 |
| 4 | 40 | 0 | 6.92 | 582.3 | 651.9 |
| 8 | 40 | 0 | 6.92 | 1129.2 | 1182.6 |
| 16 | 40 | 0 | 6.17 | 2499.0 | 2673.3 |

## OpenAI efficiency
NOT MEASURED -- no working AI provider was available this run (see report notes / final report "Remaining limitations").
