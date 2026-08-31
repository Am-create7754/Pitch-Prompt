"""CLI entry point: `python -m ipl_intelligence.analytics [build|player NAME]`.

`build` (re)builds the Phase 3 analytics fact tables (`deliveries_resolved`,
`dismissals_resolved`) from the Phase 1/2 canonical tables. `player NAME` prints a
player's career batting + bowling stats end to end, for manual verification (see
docs/ROADMAP.md Phase 3 completion criteria).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ipl_intelligence.analytics.batting import PlayerNotFoundError, get_batting_stats
from ipl_intelligence.analytics.bowling import get_bowling_stats
from ipl_intelligence.analytics.build import AnalyticsBuildError, audit_resolved_tables, build_resolved_tables
from ipl_intelligence.analytics.db import connect
from ipl_intelligence.analytics.filters import AnalyticsFilters

DEFAULT_PROCESSED_DIR = Path("data/processed")


def _cmd_build(processed_dir: Path) -> int:
    try:
        parquet_paths = build_resolved_tables(processed_dir)
    except AnalyticsBuildError as exc:
        print(f"ANALYTICS BUILD FAILED: {exc}", file=sys.stderr)
        return 1

    audit = audit_resolved_tables(processed_dir)
    print("IPL Intelligence Engine — Phase 3 analytics fact-table build")
    print("=" * 62)
    for key, value in audit.items():
        print(f"{key:30s} {value}")
    print(f"\nParquet files written: {', '.join(str(p) for p in parquet_paths.values())}")
    return 0


def _cmd_player(processed_dir: Path, name: str) -> int:
    with connect(processed_dir) as con:
        rows = con.execute(
            "SELECT player_id, display_name FROM players WHERE display_name = ? OR list_contains(known_aliases, ?)",
            [name, name],
        ).fetchall()
        if not rows:
            print(f"No player found matching display name {name!r}", file=sys.stderr)
            return 1
        if len(rows) > 1:
            print(f"Multiple players match {name!r}: {rows}. Use --player-id instead.", file=sys.stderr)
            return 1
        player_id, display_name = rows[0]

        try:
            batting = get_batting_stats(AnalyticsFilters(player_id=player_id), connection=con)
        except PlayerNotFoundError:
            batting = None
        try:
            bowling = get_bowling_stats(AnalyticsFilters(player_id=player_id), connection=con)
        except PlayerNotFoundError:
            bowling = None

    print(f"{display_name} (player_id={player_id}) — career stats")
    print("=" * 62)
    if batting:
        print(
            f"Batting: {batting.matches} M, {batting.innings} Inn, {batting.runs} runs, "
            f"avg {batting.average}, SR {batting.strike_rate}, HS {batting.highest_score}"
            f"{'*' if batting.highest_score_is_not_out else ''}, "
            f"{batting.fifties} fifties, {batting.hundreds} hundreds"
        )
    if bowling and bowling.innings_bowled > 0:
        print(
            f"Bowling: {bowling.matches} M, {bowling.innings_bowled} Inn, {bowling.wickets} wkts, "
            f"econ {bowling.economy}, avg {bowling.average}, best {bowling.best_bowling_figures_display}"
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ipl_intelligence.analytics")
    parser.add_argument(
        "--processed-dir", type=Path, default=DEFAULT_PROCESSED_DIR, help=f"default: {DEFAULT_PROCESSED_DIR}"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("build", help="Build the Phase 3 analytics fact tables")
    player_parser = subparsers.add_parser("player", help="Print a player's career stats")
    player_parser.add_argument("name", help="Player display name (e.g. 'V Kohli')")

    args = parser.parse_args(argv)
    if args.command == "build":
        return _cmd_build(args.processed_dir)
    if args.command == "player":
        return _cmd_player(args.processed_dir, args.name)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
