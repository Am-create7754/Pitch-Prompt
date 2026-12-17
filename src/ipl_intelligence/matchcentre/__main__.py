"""`python -m ipl_intelligence.matchcentre build [--download] [--format Test|ODI|T20 ...]`"""

from __future__ import annotations

import argparse
import sys

from ipl_intelligence.matchcentre.build import FORMATS, build_format, combine, download_format


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ipl_intelligence.matchcentre")
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build", help="build the all-format international dataset")
    b.add_argument("--download", action="store_true", help="refresh the Cricsheet archives first")
    b.add_argument("--format", action="append", choices=list(FORMATS), help="only these formats (default: all)")
    sub.add_parser("combine", help="rebuild only the combined database from the built formats")
    sy = sub.add_parser("sync", help="add matches from Cricsheet's recently-added archive, rebuild, store analyses")
    sy.add_argument("--days", type=int, default=7, choices=[2, 7, 30])
    pc = sub.add_parser("precompute", help="build and store the analysis of every match in the last N match days")
    pc.add_argument("--days", type=int, default=14)
    bt = sub.add_parser("backtest", help="calibration of the comparables projections")
    bt.add_argument("--format", required=True, choices=list(FORMATS))
    bt.add_argument("--gender", default="male", choices=["male", "female"])
    bt.add_argument("--since", default="2023-01-01")
    bt.add_argument("--limit", type=int, default=150)
    args = parser.parse_args(argv)

    if args.command == "sync":
        from ipl_intelligence.matchcentre.sync import sync

        r = sync(days=args.days)
        print(f"Checked {r.checked} files; added {sum(map(len, r.added.values()))}, revised {sum(map(len, r.revised.values()))}, "
              f"other competitions skipped {r.skipped_other}; analysed {len(r.analysed)}; failed {len(r.failed)} {r.failed}")
        return 0
    if args.command == "precompute":
        import duckdb

        from ipl_intelligence.matchcentre.build import current_db
        from ipl_intelligence.matchcentre.service import feed, full_analysis

        con = duckdb.connect(str(current_db()), read_only=True)
        ids = [m.match_id for d in feed(con, days=args.days, limit=2000).days for m in d.matches]
        for n, mid in enumerate(ids, 1):
            full_analysis(mid, con)
            print(f"  {n}/{len(ids)} {mid}", flush=True)
        return 0
    if args.command == "backtest":
        import json

        import duckdb

        from ipl_intelligence.matchcentre.build import current_db
        from ipl_intelligence.matchcentre.comparables import backtest

        con = duckdb.connect(str(current_db()), read_only=True)
        print(json.dumps(backtest(con, args.format, args.gender, args.since, limit=args.limit), indent=1))
        return 0

    if args.command == "combine":
        print(f"Combined database: {combine()}")
        return 0

    formats = tuple(args.format or FORMATS)
    for fmt in formats:
        if args.download:
            print(f"Downloading {fmt} archive ...")
            print(f"  {download_format(fmt)} match files")
        print(f"Building {fmt} ...", flush=True)
        r = build_format(fmt)
        print(f"  {r.matches} matches, {r.deliveries} deliveries in {r.seconds:.0f}s", flush=True)
    print(f"Combined database: {combine()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
