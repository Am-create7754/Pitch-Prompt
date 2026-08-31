"""CLI entry point: `python -m ipl_intelligence.ingestion [--download] [--raw-dir DIR] [--out-dir DIR]`.

Rebuilds the canonical Parquet + DuckDB dataset from raw Cricsheet IPL data in one
documented command (see README.md).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ipl_intelligence.ingestion.build import format_summary
from ipl_intelligence.ingestion.pipeline import PipelineError, run_pipeline
from ipl_intelligence.ingestion.source import download_and_extract

DEFAULT_RAW_DIR = Path("data/raw/ipl_json")
DEFAULT_PROCESSED_DIR = Path("data/processed")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m ipl_intelligence.ingestion",
        description="Build the canonical IPL Parquet/DuckDB dataset from raw Cricsheet data.",
    )
    parser.add_argument(
        "--raw-dir",
        type=Path,
        default=DEFAULT_RAW_DIR,
        help=f"Directory of raw Cricsheet match JSON files (default: {DEFAULT_RAW_DIR})",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_PROCESSED_DIR,
        help=f"Output directory for Parquet + DuckDB (default: {DEFAULT_PROCESSED_DIR})",
    )
    parser.add_argument(
        "--download",
        action="store_true",
        help="Download the official Cricsheet IPL dataset into --raw-dir before building",
    )
    args = parser.parse_args(argv)

    if args.download:
        print(f"Downloading Cricsheet IPL dataset into {args.raw_dir} ...")
        download_result = download_and_extract(args.raw_dir)
        print(f"Downloaded and extracted {download_result.file_count} match files.")

    try:
        result = run_pipeline(args.raw_dir, args.out_dir)
    except PipelineError as exc:
        print(f"INGESTION FAILED: {exc}", file=sys.stderr)
        return 1

    print(format_summary(result.profile))

    if result.validation_report.warnings:
        warnings = result.validation_report.warnings
        print(f"\n{len(warnings)} validation warning(s):")
        for w in warnings[:20]:
            print(f"  - [{w.check}] {w.message}")
        if len(warnings) > 20:
            print(f"  ... and {len(warnings) - 20} more")

    print(f"\nParquet files written to: {args.out_dir}")
    print(f"DuckDB database:          {result.duckdb_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
