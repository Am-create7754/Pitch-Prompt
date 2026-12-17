"""Developer CLI: `python -m ipl_intelligence.visualization match <match_id>` (the
mini HTML report) or `python -m ipl_intelligence.visualization chart <match_id>
<chart_type> [--open]` (one standalone interactive chart) -- so Phase 8's results are
inspectable now, before a React frontend exists (this phase's requirement 28). Never
starts a web server; every output is a static HTML file, optionally opened in the
default browser via the standard library `webbrowser` module.
"""

from __future__ import annotations

import argparse
import sys
import webbrowser
from pathlib import Path

from ipl_intelligence.analytics.db import connect
from ipl_intelligence.match_intelligence.match import build_match_intelligence
from ipl_intelligence.visualization.builders import (
    build_chase_pressure_spec,
    build_collapse_highlight_spec,
    build_over_by_over_runs_spec,
    build_partnerships_spec,
    build_phase_comparison_spec,
    build_score_progression_spec,
)
from ipl_intelligence.visualization.plotly_renderer import write_html
from ipl_intelligence.visualization.report import build_match_report

DEFAULT_PROCESSED_DIR = Path("data/processed")
DEFAULT_VIZ_OUTPUT = Path("outputs/visualizations")

_CHART_BUILDERS = {
    "score-progression": lambda mi: build_score_progression_spec(mi),
    "chase-pressure": lambda mi: build_chase_pressure_spec(mi),
    "over-by-over-runs": lambda mi: build_over_by_over_runs_spec(mi),
    "partnerships": lambda mi: build_partnerships_spec(mi),
    "collapse": lambda mi: build_collapse_highlight_spec(mi),
    "phase": lambda mi: build_phase_comparison_spec(
        f"Phase comparison — {mi.teams[0]}",
        {"powerplay": mi.innings[0].powerplay_runs, "middle": mi.innings[0].middle_runs, "death": mi.innings[0].death_runs},
    ) if mi.innings else None,
}


def _open(path: Path) -> None:
    webbrowser.open(path.resolve().as_uri())


def _cmd_match(args: argparse.Namespace) -> int:
    with connect(args.processed_dir) as con:
        mi = build_match_intelligence(args.match_id, connection=con)
    report_path = build_match_report(mi, output_root=args.out_dir)
    print(f"Match report written: {report_path}")
    if args.open:
        _open(report_path)
    return 0


def _cmd_chart(args: argparse.Namespace) -> int:
    if args.chart_type not in _CHART_BUILDERS:
        print(f"Unknown chart type {args.chart_type!r}. Choose from: {', '.join(_CHART_BUILDERS)}", file=sys.stderr)
        return 1
    with connect(args.processed_dir) as con:
        mi = build_match_intelligence(args.match_id, connection=con)
    spec = _CHART_BUILDERS[args.chart_type](mi)
    if spec is None:
        print("This chart could not be produced for this match.", file=sys.stderr)
        return 1
    if not spec.supported:
        print(f"Unsupported: {spec.unsupported_reason}")
        return 1
    args.out_dir.mkdir(parents=True, exist_ok=True)
    out_path = args.out_dir / f"{args.match_id}_{args.chart_type}.html"
    write_html(spec, out_path)
    print(f"Chart written: {out_path}")
    if args.open:
        _open(out_path)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ipl_intelligence.visualization")
    parser.add_argument("--processed-dir", type=Path, default=DEFAULT_PROCESSED_DIR)
    subparsers = parser.add_subparsers(dest="command", required=True)

    match_parser = subparsers.add_parser("match", help="Generate the mini match HTML report.")
    match_parser.add_argument("match_id")
    match_parser.add_argument("--out-dir", type=Path, default=Path("outputs/matches"))
    match_parser.add_argument("--open", action="store_true", help="Open the report in the default browser.")
    match_parser.set_defaults(func=_cmd_match)

    chart_parser = subparsers.add_parser("chart", help="Generate one standalone interactive chart.")
    chart_parser.add_argument("match_id")
    chart_parser.add_argument("chart_type", choices=sorted(_CHART_BUILDERS))
    chart_parser.add_argument("--out-dir", type=Path, default=DEFAULT_VIZ_OUTPUT)
    chart_parser.add_argument("--open", action="store_true", help="Open the chart in the default browser.")
    chart_parser.set_defaults(func=_cmd_chart)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
