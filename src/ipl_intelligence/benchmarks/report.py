"""Assembles every benchmark module's results into a reproducible Markdown report
(`reports/benchmark_report.md`) plus a machine-readable JSON sibling
(`reports/benchmark_report.json`) -- Phase 12 requirement 23. Every number in the
Markdown is generated from the JSON structure built here, never hand-typed.
"""

from __future__ import annotations

import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path

from ipl_intelligence.benchmarks.grounding import GroundingCheck
from ipl_intelligence.benchmarks.load import LoadLevelResult
from ipl_intelligence.benchmarks.performance import PayloadSize, Timing
from ipl_intelligence.benchmarks.runner import RunSummary


def _timing_row(t: Timing) -> dict:
    return {"label": t.label, "n": t.n, "min_ms": round(t.min_ms, 2), "p50_ms": round(t.p50_ms, 2), "p95_ms": round(t.p95_ms, 2), "p99_ms": (round(t.p99_ms, 2) if t.p99_ms is not None else None), "max_ms": round(t.max_ms, 2)}


def build_report_data(
    *,
    dataset_stats: dict,
    baseline: dict,
    correctness: RunSummary,
    grounding_checks: list[GroundingCheck],
    adversarial_checks: list[GroundingCheck],
    deterministic_timings: list[Timing],
    api_timings: list[Timing] | None,
    payload_sizes: list[PayloadSize] | None,
    load_results: list[LoadLevelResult] | None,
    ai_efficiency: dict | None,
    mode: str,
) -> dict:
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "environment": {"python": sys.version.split()[0], "platform": platform.platform()},
        "dataset": dataset_stats,
        "baseline": baseline,
        "correctness": {
            "total_cases": correctness.total,
            "passed": correctness.passed,
            "accuracy": round(correctness.accuracy, 4),
            "route_counts": correctness.route_counts,
            "deterministic_route_percentage": round(correctness.deterministic_route_percentage, 4),
            "by_category": [
                {"category": c.category, "total": c.total, "passed": c.passed, "accuracy": round(c.accuracy, 4)}
                for c in correctness.category_summaries
            ],
            "failures": [
                {"id": r.id, "category": r.category, "route": r.route, "problems": r.problems}
                for r in correctness.results if not r.passed
            ],
        },
        "grounding": {
            "real_output_checks": len(grounding_checks),
            "real_output_unsupported_claim_rate": round(sum(1 for c in grounding_checks if c.warnings) / len(grounding_checks), 4) if grounding_checks else None,
            "adversarial_checks": [
                {"id": c.id, "description": c.description, "expected_flagged": c.expected_flagged, "passed": c.passed, "warnings": c.warnings}
                for c in adversarial_checks
            ],
            "adversarial_pass_rate": round(sum(1 for c in adversarial_checks if c.passed) / len(adversarial_checks), 4) if adversarial_checks else None,
        },
        "performance": {
            "deterministic_operations": [_timing_row(t) for t in deterministic_timings],
            "api_endpoints": [_timing_row(t) for t in api_timings] if api_timings else None,
        },
        "payload_sizes": [{"label": p.label, "bytes": p.bytes} for p in payload_sizes] if payload_sizes else None,
        "load_test": [
            {
                "concurrency": lr.concurrency, "total_requests": lr.total_requests, "errors": lr.errors,
                "throughput_rps": round(lr.throughput_rps, 2), "p50_ms": round(lr.p50_ms, 1), "p95_ms": round(lr.p95_ms, 1),
            }
            for lr in load_results
        ] if load_results else None,
        "ai_efficiency": ai_efficiency,
    }


def write_report(data: dict, out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "benchmark_report.json"
    md_path = out_dir / "benchmark_report.md"
    json_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    md_path.write_text(_render_markdown(data), encoding="utf-8")
    return md_path, json_path


def _timing_table(rows: list[dict]) -> str:
    lines = ["| Operation | n | p50 (ms) | p95 (ms) | p99 (ms) | max (ms) |", "|---|---|---|---|---|---|"]
    for r in rows:
        p99 = r["p99_ms"] if r["p99_ms"] is not None else "n/a"
        lines.append(f"| {r['label']} | {r['n']} | {r['p50_ms']} | {r['p95_ms']} | {p99} | {r['max_ms']} |")
    return "\n".join(lines)


def _render_markdown(d: dict) -> str:
    lines: list[str] = []
    lines.append("# IPL Intelligence Engine -- Benchmark Report")
    lines.append("")
    lines.append(f"Generated: {d['generated_at']} (mode: `{d['mode']}`)")
    lines.append(f"Environment: Python {d['environment']['python']} on {d['environment']['platform']}")
    lines.append("")
    lines.append("Reproduce with: `python -m ipl_intelligence.benchmarks --" + d["mode"] + "` (see README \"Benchmarking\").")
    lines.append("")

    lines.append("## Dataset")
    ds = d["dataset"]
    lines.append(f"- Matches: {ds.get('matches')}")
    lines.append(f"- Deliveries: {ds.get('deliveries')}")
    lines.append(f"- Players: {ds.get('players')}")
    lines.append(f"- Seasons: {ds.get('season_min')}-{ds.get('season_max')}")
    lines.append("")

    lines.append("## Baseline (before any Phase 12 work)")
    lines.append(f"- Backend tests: {d['baseline'].get('backend_tests')}")
    lines.append(f"- Frontend tests: {d['baseline'].get('frontend_tests')}")
    lines.append(f"- Frontend build: {d['baseline'].get('frontend_build')}")
    lines.append("")

    c = d["correctness"]
    lines.append("## Correctness / Routing")
    lines.append(f"- **Overall accuracy**: {c['accuracy'] * 100:.1f}% ({c['passed']}/{c['total_cases']} benchmark cases)")
    lines.append(f"- **Deterministic routing**: {c['deterministic_route_percentage'] * 100:.1f}% of cases needed no LLM call (route counts: {c['route_counts']})")
    lines.append("")
    lines.append("| Category | Passed | Total | Accuracy |")
    lines.append("|---|---|---|---|")
    for cat in c["by_category"]:
        lines.append(f"| {cat['category']} | {cat['passed']} | {cat['total']} | {cat['accuracy'] * 100:.0f}% |")
    if c["failures"]:
        lines.append("")
        lines.append("### Remaining failures")
        for f in c["failures"]:
            lines.append(f"- `{f['id']}` ({f['category']}, route={f['route']}): {f['problems']}")
    lines.append("")

    g = d["grounding"]
    lines.append("## Grounding / Hallucination")
    if g["real_output_unsupported_claim_rate"] is not None:
        lines.append(f"- **Real deterministic output unsupported-claim rate**: {g['real_output_unsupported_claim_rate'] * 100:.1f}% (over {g['real_output_checks']} real StoryResults checked with `story.claims.validate_story_claims`)")
    lines.append(f"- **Adversarial detection**: {sum(1 for a in g['adversarial_checks'] if a['passed'])}/{len(g['adversarial_checks'])} adversarial/robustness probes behaved correctly (pass rate {g['adversarial_pass_rate'] * 100:.0f}%)")
    lines.append("")
    lines.append("| Adversarial case | Expected | Result |")
    lines.append("|---|---|---|")
    for a in g["adversarial_checks"]:
        lines.append(f"| {a['id']} | {'must be flagged' if a['expected_flagged'] else 'must NOT be flagged / must behave safely'} | {'PASS' if a['passed'] else 'FAIL'} |")
    lines.append("")

    lines.append("## Performance -- deterministic operations")
    lines.append(_timing_table(d["performance"]["deterministic_operations"]))
    lines.append("")

    if d["performance"]["api_endpoints"]:
        lines.append("## Performance -- API endpoints (real running server, sequential)")
        lines.append(_timing_table(d["performance"]["api_endpoints"]))
        lines.append("")

    if d["payload_sizes"]:
        lines.append("## API payload sizes")
        lines.append("| Endpoint | Bytes |")
        lines.append("|---|---|")
        for p in d["payload_sizes"]:
            lines.append(f"| {p['label']} | {p['bytes']:,} |")
        lines.append("")

    if d["load_test"]:
        lines.append("## Load / concurrency")
        lines.append("| Concurrency | Requests | Errors | Throughput (req/s) | p50 (ms) | p95 (ms) |")
        lines.append("|---|---|---|---|---|---|")
        for lr in d["load_test"]:
            lines.append(f"| {lr['concurrency']} | {lr['total_requests']} | {lr['errors']} | {lr['throughput_rps']} | {lr['p50_ms']} | {lr['p95_ms']} |")
        lines.append("")

    if d["ai_efficiency"] is not None:
        lines.append("## OpenAI efficiency")
        for k, v in d["ai_efficiency"].items():
            lines.append(f"- {k}: {v}")
    else:
        lines.append("## OpenAI efficiency")
        lines.append("NOT MEASURED -- no working AI provider was available this run (see report notes / final report \"Remaining limitations\").")
    lines.append("")

    return "\n".join(lines)
