"""`python -m ipl_intelligence.benchmarks [--quick | --full] [--ai] [--no-load]`

The single reproducible entry point for Phase 12's benchmark suite (requirement 26).
Connects to the real local dataset (skips cleanly, same convention as every golden
test, if it isn't built yet) and runs:

  1. the systematic correctness/routing benchmark (`cases`/`runner`)
  2. grounding/hallucination checks on real output + adversarial probes (`grounding`)
  3. deterministic-operation performance timings (`performance`)
  4. (unless `--no-load`) real-server API latency, payload sizes, and a lightweight
     concurrency/load test (`server`/`performance`/`load`)
  5. (only with `--ai`, and only if a real provider is actually configured) a SMALL
     live AI-efficiency sample -- never required, never run by default

...then writes `reports/benchmark_report.md` and `reports/benchmark_report.json`.

`--quick` uses a ~90-case subset of the benchmark suite and skips the load test, for
fast iteration. `--full` (the default) runs the complete ~270-case suite plus the load
test -- this is what a real report should be generated from.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import duckdb


def _dataset_stats(connection: duckdb.DuckDBPyConnection) -> dict:
    matches = connection.execute("SELECT COUNT(*) FROM matches").fetchone()[0]
    deliveries = connection.execute("SELECT COUNT(*) FROM deliveries_resolved").fetchone()[0]
    players = connection.execute("SELECT COUNT(*) FROM players").fetchone()[0]
    season_min, season_max = connection.execute("SELECT MIN(season_start_year), MAX(season_start_year) FROM matches").fetchone()
    return {"matches": matches, "deliveries": deliveries, "players": players, "season_min": season_min, "season_max": season_max}


def _try_ai_efficiency(connection: duckdb.DuckDBPyConnection, sample_questions: list[str]) -> dict | None:
    """Attempts a SMALL live AI sample -- only if a real provider is actually
    configured AND actually works. Never raises; returns `None` (rendered as "NOT
    MEASURED") on any failure (no key, no SDK, quota exhausted, network error, ...)."""
    from ipl_intelligence.ai.agent import create_agent

    try:
        agent = create_agent(connection, use_ai=True)
    except Exception as exc:
        print(f"  [ai] no usable provider configured ({exc}) -- AI efficiency NOT MEASURED", file=sys.stderr)
        return None
    if agent.provider is None:
        print("  [ai] no AI provider configured -- AI efficiency NOT MEASURED", file=sys.stderr)
        return None
    total_calls = 0
    total_input_tokens = 0
    total_output_tokens = 0
    have_tokens = False
    durations = []
    errored = 0
    for q in sample_questions:
        try:
            resp = agent.ask(q)
        except Exception as exc:
            print(f"  [ai] sample question failed ({exc}) -- AI efficiency NOT MEASURED", file=sys.stderr)
            return None
        if resp.route.value != "ai":
            errored += 1
            continue
        total_calls += resp.model_calls
        durations.append(resp.duration_seconds)
        if resp.input_tokens is not None:
            have_tokens = True
            total_input_tokens += resp.input_tokens
            total_output_tokens += resp.output_tokens or 0

    answered = len(sample_questions) - errored
    if answered == 0:
        print("  [ai] provider configured but no sample question reached the AI route -- NOT MEASURED", file=sys.stderr)
        return None
    return {
        "sample_size": answered,
        "avg_model_calls_per_query": round(total_calls / answered, 2),
        "avg_duration_seconds": round(sum(durations) / len(durations), 2) if durations else None,
        "total_input_tokens": total_input_tokens if have_tokens else "NOT MEASURED (provider did not report usage)",
        "total_output_tokens": total_output_tokens if have_tokens else "NOT MEASURED (provider did not report usage)",
        "note": "small representative sample; never required for this benchmark suite to run",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ipl_intelligence.benchmarks")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--quick", action="store_true", help="fast subset (~90 cases), skips the load test")
    mode.add_argument("--full", action="store_true", help="complete suite (~270 cases) plus the load test (default)")
    parser.add_argument("--ai", action="store_true", help="also run a SMALL live AI-efficiency sample if a provider is configured (never required)")
    parser.add_argument("--no-load", action="store_true", help="skip the API-latency/payload/load-test section (still runs everything else)")
    parser.add_argument("--processed-dir", default="data/processed", help="directory containing ipl.duckdb (default: data/processed)")
    parser.add_argument("--out-dir", default="reports", help="where to write benchmark_report.md/.json (default: reports/)")
    args = parser.parse_args(argv)

    quick = args.quick or not args.full
    db_path = Path(args.processed_dir) / "ipl.duckdb"
    if not db_path.exists():
        print(f"No processed dataset at {db_path} -- run the ingestion/rules/analytics build pipeline first (see README).", file=sys.stderr)
        return 1

    connection = duckdb.connect(str(db_path), read_only=True)
    if not connection.execute(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = 'deliveries_resolved'"
    ).fetchone()[0]:
        print(f"{db_path} exists but the analytics build hasn't run (no deliveries_resolved table) -- see README.", file=sys.stderr)
        return 1

    print(f"Mode: {'quick' if quick else 'full'}")
    dataset = _dataset_stats(connection)
    print(f"Dataset: {dataset['matches']} matches, {dataset['deliveries']} deliveries, {dataset['players']} players, seasons {dataset['season_min']}-{dataset['season_max']}")

    from ipl_intelligence.benchmarks.cases import generate_cases
    from ipl_intelligence.benchmarks.runner import run_cases

    print("\n[1/4] Correctness / routing benchmark...")
    t0 = time.time()
    cases = generate_cases(connection, quick=quick)
    correctness = run_cases(cases, connection)
    print(f"  {correctness.passed}/{correctness.total} passed ({correctness.accuracy * 100:.1f}%), deterministic routing {correctness.deterministic_route_percentage * 100:.1f}%, {time.time() - t0:.1f}s")

    from ipl_intelligence.benchmarks.grounding import (
        check_real_outputs, collect_real_story_results, run_adversarial_agent_scripts, run_adversarial_claims,
    )

    print("\n[2/4] Grounding / adversarial checks...")
    t0 = time.time()
    stories = collect_real_story_results(connection, limit=6 if quick else 12)
    real_output_checks = check_real_outputs(stories)
    adversarial_checks = run_adversarial_claims() + run_adversarial_agent_scripts(connection)
    passed = sum(1 for c in adversarial_checks if c.passed)
    print(f"  real output: {len(real_output_checks)} StoryResults checked, adversarial: {passed}/{len(adversarial_checks)} passed, {time.time() - t0:.1f}s")

    from ipl_intelligence.benchmarks.performance import run_deterministic_operations

    print("\n[3/4] Deterministic performance...")
    t0 = time.time()
    deterministic_timings = run_deterministic_operations(connection, iterations=10 if quick else 20)
    print(f"  {len(deterministic_timings)} operations timed, {time.time() - t0:.1f}s")

    api_timings = payload_sizes = load_results = None
    if not args.no_load:
        print("\n[4/4] API latency / payload / load test (real running server)...")
        t0 = time.time()
        from ipl_intelligence.benchmarks.load import run_load_test
        from ipl_intelligence.benchmarks.performance import measure_payload_sizes, run_api_latency
        from ipl_intelligence.benchmarks.server import real_server
        from ipl_intelligence.query_engine.resolution import resolve_player

        kohli_id = resolve_player("V Kohli", connection).resolved.id
        match_id = connection.execute("SELECT match_id FROM matches WHERE winner IS NOT NULL ORDER BY start_date LIMIT 1 OFFSET 500").fetchone()[0]
        import httpx

        with real_server(connection) as base_url:
            with httpx.Client(timeout=30.0) as client:
                api_timings = run_api_latency(base_url, client, kohli_id, match_id, iterations=5 if quick else 15)
                payload_sizes = measure_payload_sizes(base_url, client, kohli_id, match_id)
            if not quick:
                load_results = run_load_test(base_url, match_id)
        print(f"  done, {time.time() - t0:.1f}s")
    else:
        print("\n[4/4] Skipped (--no-load)")

    ai_efficiency = None
    if args.ai:
        print("\n[optional] Live AI-efficiency sample...")
        ai_efficiency = _try_ai_efficiency(connection, [
            "Compare Virat Kohli and Rohit Sharma deeply and prove your conclusions.",
            "Why did the chase fail in match " + str(connection.execute("SELECT match_id FROM matches WHERE winner IS NOT NULL LIMIT 1 OFFSET 500").fetchone()[0]) + "?",
            "Tell me MS Dhoni's IPL career story.",
        ])

    from ipl_intelligence.benchmarks.report import build_report_data, write_report

    data = build_report_data(
        dataset_stats=dataset,
        baseline={"backend_tests": "run `pytest` separately -- see README", "frontend_tests": "run `npm test` in frontend/ separately", "frontend_build": "run `npm run build` in frontend/ separately"},
        correctness=correctness,
        grounding_checks=real_output_checks,
        adversarial_checks=adversarial_checks,
        deterministic_timings=deterministic_timings,
        api_timings=api_timings,
        payload_sizes=payload_sizes,
        load_results=load_results,
        ai_efficiency=ai_efficiency,
        mode="quick" if quick else "full",
    )
    md_path, json_path = write_report(data, Path(args.out_dir))
    print(f"\nReport written: {md_path} / {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
