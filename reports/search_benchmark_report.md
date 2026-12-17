# IPL Intelligence Engine -- Phase 13 Search Benchmark

Generated: 2026-09-28T02:57:12.641587+00:00
Dataset: 1243 matches, seasons 2007/08-2026

Reproduce with: `python -m ipl_intelligence.benchmarks.search` (add `--ai` for the live AI sample).

Expected values are independent SQL over the raw tables, an expected error code, or a floor for open-ended Detective searches (whose every returned item is then independently re-checked against the raw tables).

## Summary

- **Accuracy**: 100.0% (54/54)
- **Deterministic parse success** (answerable, non-AI cases): 100.0% (43/43)
- **AST validity** (of parsed): 100.0% (43/43)
- **Execution success**: 100.0% (51/51)
- **False positives**: 0 of 266 returned items independently checked
- **Latency (warm)**: p50 84.2 ms, p95 375.1 ms
- **Deterministic vs AI-required**: 93.5% (43/46) deterministic, 6.5% (3/46) AI-required
- **Cold Detective warm-up (whole dataset, once per process)**: 16.21 s

| Category | Accurate | Cases | p50 ms | p95 ms |
|---|---|---|---|---|
| simple | 7 | 7 | 277.5 | 375.1 |
| multi_condition | 4 | 4 | 208.5 | 398.7 |
| entity_filter | 4 | 4 | 47.5 | 48.5 |
| phase_filter | 3 | 3 | 39.2 | 178.6 |
| temporal | 7 | 7 | 94.9 | 521.6 |
| detective | 9 | 9 | 72.2 | 125.7 |
| pattern_filter | 5 | 5 | 90.1 | 153.4 |
| follow_up | 4 | 4 | 58.3 | 60.5 |
| ambiguous | 3 | 3 | 0.7 | 3.4 |
| unsupported | 5 | 5 | 0.1 | 0.1 |
| ai_required | 3 | 3 | 0.7 | 1.0 |

## Cases

| id | question | expected | got | accurate | FP | ms | source |
|---|---|---|---|---|---|---|---|
| s1 | Find successful 180+ chases | 145 | 145 | yes | 0 | 66.7 | deterministic |
| s2 | find successful chases above 200 | 51 | 51 | yes | 0 | 84.2 | deterministic |
| s3 | find innings with at least 100 runs | 125 | 125 | yes | 0 | 351.1 | deterministic |
| s4 | list centuries | 125 | 125 | yes | 0 | 375.1 | deterministic |
| s5 | find knocks with 10+ sixes | 25 | 25 | yes | 0 | 368.4 | deterministic |
| s6 | find 220+ totals | 106 | 106 | yes | 0 | 76.1 | deterministic |
| s7 | find bowlers who dismissed virat kohli 5 or more times | 4 | 4 | yes | 0 | 277.5 | deterministic |
| m1 | find batters with strike rate above 200 and at least 50 runs | 3 | 3 | yes | 0 | 117.0 | deterministic |
| m2 | find innings with a strike rate of 250+ and at least 20 balls | 63 | 63 | yes | 0 | 398.7 | deterministic |
| m3 | find successful chases where 3 wickets fell before 50 | 68 | 68 | yes | 0 | 176.9 | deterministic |
| m4 | find innings with between 50 and 99 runs off fewer than 25 balls | 67 | 67 | yes | 0 | 208.5 | deterministic |
| e1 | find successful 180+ chases for rcb | 13 | 13 | yes | 0 | 48.5 | deterministic |
| e2 | find 200+ totals by csk | 40 | 40 | yes | 0 | 47.5 | deterministic |
| e3 | find successful 180+ chases against mumbai | 11 | 11 | yes | 0 | 38.9 | deterministic |
| e4 | find centuries by virat kohli | 9 | 9 | yes | 0 | 22.1 | deterministic |
| p1 | find death bowlers with economy below 8 | 2 | 2 | yes | 0 | 39.2 | deterministic |
| p2 | find death bowlers with economy below 8.5 | 5 | 5 | yes | 0 | 36.3 | deterministic |
| p3 | find teams that lost 4 wickets in the powerplay and won | >= 1 | 20 | yes | 0 | 178.6 | deterministic |
| t1 | find matches where 4 wickets fell before 50 | 211 | 211 | yes | 0 | 521.6 | deterministic |
| t2 | find matches where 5 wickets fell before 60 | 127 | 127 | yes | 0 | 357.8 | deterministic |
| t3 | find successful 180+ chases in 2020 | 4 | 4 | yes | 0 | 19.1 | deterministic |
| t4 | find successful 180+ chases after 2020 | 78 | 78 | yes | 0 | 34.3 | deterministic |
| t5 | find chases that needed 50+ off the last 4 overs and won | >= 1 | 46 | yes | 0 | 213.4 | deterministic |
| t6 | find virat kohli innings where he was below 100 strike rate after 20 balls but finished above 150 | 0 | 0 | yes | 0 | 72.5 | deterministic |
| t7 | find virat kohli innings where he was below 100 strike rate after 20 balls but finished above 130 | 1 | 1 | yes | 0 | 94.9 | deterministic |
| d1 | find matches with a collapse | >= 500 | 765 | yes | 0 | 100.2 | deterministic |
| d2 | find matches with a late collapse | >= 100 | 268 | yes | 0 | 57.5 | deterministic |
| d3 | find close finishes after 2020 | 73 | 73 | yes | 0 | 66.3 | deterministic |
| d4 | find low-scoring wins | 196 | 196 | yes | 0 | 67.4 | deterministic |
| d5 | find matches where a team collapsed but recovered | >= 100 | 197 | yes | 0 | 72.2 | deterministic |
| d6 | find partnership rescues | >= 20 | 50 | yes | 0 | 103.8 | deterministic |
| d7 | find comeback wins | >= 50 | 134 | yes | 0 | 111.6 | deterministic |
| d8 | find chase pressure spikes | >= 100 | 529 | yes | 0 | 125.7 | deterministic |
| d9 | find slow starts | >= 100 | 606 | yes | 0 | 46.9 | deterministic |
| pf1 | find chases with a partnership rescue | >= 5 | 21 | yes | 0 | 46.4 | deterministic |
| pf2 | find matches where a team collapsed but recovered and won | >= 20 | 52 | yes | 0 | 90.3 | deterministic |
| pf3 | find rcb collapses in 2019 | >= 1 | 6 | yes | 0 | 90.1 | deterministic |
| pf4 | find close finishes involving kkr since 2018 | >= 1 | 27 | yes | 0 | 153.4 | deterministic |
| pf5 | find successful chases with a collapse | >= 1 | 39 | yes | 0 | 86.4 | deterministic |
| f1 | Find successful 180+ chases → Only after 2020 | 78 | 78 | yes | 0 | 33.8 | deterministic |
| f2 | Find successful 180+ chases → Only after 2020 → Only RCB | 6 | 6 | yes | 0 | 60.5 | deterministic |
| f3 | Find successful 180+ chases → Only after 2020 → Only RCB → Where 3 wickets fell before 50 | 0 | 0 | yes | 0 | 46.1 | deterministic |
| f4 | find 220+ totals → in 2024 | 21 | 21 | yes | 0 | 58.3 | deterministic |
| a1 | find kohli innings with at least 50 runs | ambiguous_entity | error: 'kohli' is ambiguous (player): T Kohli, V Kohli | yes | 0 | 3.4 | deterministic |
| a2 | find successful chases for dc | ambiguous_entity | error: 'dc' is ambiguous (team): Deccan Chargers, Delhi Capitals | yes | 0 | 0.6 | deterministic |
| a3 | find batters with an average above 40 for rcb | ambiguous_entity | error: 'rcb' is ambiguous (team): Royal Challengers Bangalore, Roya | yes | 0 | 0.7 | deterministic |
| u1 | find spinners with economy below 7 | unsupported_condition | error: Not searchable: the dataset has no bowling-style data, so sp | yes | 0 | 0.1 | deterministic |
| u2 | find left-handed batters with 500 runs | unsupported_condition | error: Not searchable: the dataset has no batting/bowling handednes | yes | 0 | 0.1 | deterministic |
| u3 | show matches where win probability dropped below 10% | unsupported_condition | error: Not searchable: win probability isn't computed -- only measu | yes | 0 | 0.1 | deterministic |
| u4 | find the most clutch finishers | unsupported_condition | error: Not searchable: subjective judgments have no deterministic d | yes | 0 | 0.0 | deterministic |
| u5 | find matches in the death overs with 200 runs | unsupported_condition | error: A phase filter isn't supported for 'match' searches (support | yes | 0 | 0.0 | deterministic |
| ai1 | games where the side batting second got home against a target north of 200 | 51 | error: Could not interpret this as a search. (AI-assisted parsing i | yes | 0 | 1.0 | deterministic |
| ai2 | which kkr games went right down to the wire after 2020 | >= 1 | error: Could not interpret this as a search. (AI-assisted parsing i | yes | 0 | 0.7 | deterministic |
| ai3 | innings where somebody smashed a hundred off the bat | 125 | error: Could not interpret this as a search. (AI-assisted parsing i | yes | 0 | 0.6 | deterministic |

Live AI-assisted parsing: NOT MEASURED in this run (pass `--ai` with a configured provider).
