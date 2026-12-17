"""CLI entry point: `python -m ipl_intelligence.rules [--processed-dir DIR]`.

Applies the Phase 2 cricket-rules engine across the canonical Phase 1 dataset, writes
the enriched Parquet files, updates `ipl.duckdb` with the new tables, and prints a
dataset-wide audit summary (see README.md).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ipl_intelligence.rules.pipeline import RulesPipelineError, format_audit_summary, run_rules_pipeline

DEFAULT_PROCESSED_DIR = Path("data/processed")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m ipl_intelligence.rules",
        description="Apply the cricket-rules engine to the canonical IPL dataset and audit the full dataset.",
    )
    parser.add_argument(
        "--processed-dir",
        type=Path,
        default=DEFAULT_PROCESSED_DIR,
        help=f"Directory containing Phase 1's canonical Parquet + ipl.duckdb (default: {DEFAULT_PROCESSED_DIR})",
    )
    args = parser.parse_args(argv)

    try:
        result = run_rules_pipeline(args.processed_dir)
    except RulesPipelineError as exc:
        print(f"RULES PIPELINE FAILED: {exc}", file=sys.stderr)
        return 1

    print(format_audit_summary(result.profile))

    if result.validation_report.warnings:
        warnings = result.validation_report.warnings
        print(f"\n{len(warnings)} validation warning(s):")
        for w in warnings[:20]:
            print(f"  - [{w.check}] {w.message}")

    print(f"\nEnriched Parquet files written to: {args.processed_dir}")
    print(f"Tables added to DuckDB: {', '.join(result.parquet_paths)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
