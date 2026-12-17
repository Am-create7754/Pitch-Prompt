"""Developer CLI: `python -m ipl_intelligence.story compare "X" "Y" [--depth
quick|analysis|deep_dive] [--bowling] [--weights k=v,...]`, `... player "X" [--bowling]`,
`... matchup "X" "Y"`, `... match <match_id>`, `... leaderboard <metric> [--bowling]` --
so Phase 10's analytical stories are usable now, before a React frontend exists (this
phase's requirement 56). Every command prints the deterministic answer and, with
`--report`/`--open`, writes/opens the HTML story report. Never starts a web server.
"""

from __future__ import annotations

import argparse
import sys
import webbrowser
from pathlib import Path

from ipl_intelligence.analytics.db import connect
from ipl_intelligence.story import visual_narrative
from ipl_intelligence.story.models import AnswerDepth, StoryType, WeightProfile
from ipl_intelligence.story.planner import StoryError, answer_story_request
from ipl_intelligence.story.report import build_story_report
from ipl_intelligence.story.weighting import WeightProfileError

DEFAULT_PROCESSED_DIR = Path("data/processed")


def _open(path: Path) -> None:
    webbrowser.open(path.resolve().as_uri())


def _parse_weights(raw: str | None) -> WeightProfile | None:
    if not raw:
        return None
    weights = {}
    for part in raw.split(","):
        key, _, value = part.partition("=")
        weights[key.strip()] = float(value.strip())
    return WeightProfile(name="cli-weights", weights=weights)


def _print_story(story) -> None:
    print(story.headline)
    print()
    print(story.conclusion)
    if story.claims:
        print("\nClaims:")
        for c in story.claims:
            print(f"  [{c.strength}] {c.statement}")
    if story.limitations:
        print("\nLimitations:")
        for l in story.limitations:
            print(f"  - {l}")


def _maybe_report(args: argparse.Namespace, story, visualizations: dict) -> None:
    if not (args.report or args.open):
        return
    path = build_story_report(story, visualizations, output_root=args.out_dir)
    print(f"\nStory report written: {path}")
    if args.open:
        _open(path)


def _cmd_compare(args: argparse.Namespace) -> int:
    role = "bowling" if args.bowling else "batting"
    depth = AnswerDepth(args.depth)
    weight_profile = _parse_weights(args.weights)
    with connect(args.processed_dir) as con:
        try:
            story = answer_story_request(
                StoryType.PLAYER_COMPARISON, con, question=" ".join(sys.argv[2:]), players=list(args.players),
                role=role, depth=depth, weight_profile=weight_profile,
            )
        except (StoryError, WeightProfileError) as exc:
            print(f"Could not answer: {exc}", file=sys.stderr)
            return 1
        _print_story(story)
        if args.report or args.open:
            from ipl_intelligence.query_engine.resolution import resolve_player

            ids = [resolve_player(p, con).resolved.id for p in args.players]
            visualizations = visual_narrative.build_comparison_visualizations(ids, role, con)
            _maybe_report(args, story, visualizations)
    return 0


def _cmd_player(args: argparse.Namespace) -> int:
    role = "bowling" if args.bowling else "batting"
    depth = AnswerDepth(args.depth)
    with connect(args.processed_dir) as con:
        try:
            story = answer_story_request(StoryType.PLAYER_CAREER, con, question=" ".join(sys.argv[2:]), players=[args.player], role=role, depth=depth)
        except StoryError as exc:
            print(f"Could not answer: {exc}", file=sys.stderr)
            return 1
        _print_story(story)
        if args.report or args.open:
            from ipl_intelligence.query_engine.resolution import resolve_player

            pid = resolve_player(args.player, con).resolved.id
            visualizations = visual_narrative.build_career_visualizations(pid, role, con)
            _maybe_report(args, story, visualizations)
    return 0


def _cmd_matchup(args: argparse.Namespace) -> int:
    depth = AnswerDepth(args.depth)
    with connect(args.processed_dir) as con:
        try:
            story = answer_story_request(StoryType.MATCHUP_STORY, con, question=" ".join(sys.argv[2:]), batter=args.batter, bowler=args.bowler, depth=depth)
        except StoryError as exc:
            print(f"Could not answer: {exc}", file=sys.stderr)
            return 1
        _print_story(story)
        if args.report or args.open:
            from ipl_intelligence.query_engine.resolution import resolve_player

            b_id = resolve_player(args.batter, con).resolved.id
            bo_id = resolve_player(args.bowler, con).resolved.id
            visualizations = visual_narrative.build_matchup_visualizations(b_id, bo_id, con)
            _maybe_report(args, story, visualizations)
    return 0


def _cmd_match(args: argparse.Namespace) -> int:
    depth = AnswerDepth(args.depth)
    with connect(args.processed_dir) as con:
        try:
            story = answer_story_request(StoryType.MATCH_STORY, con, question=" ".join(sys.argv[2:]), match_id=args.match_id, depth=depth)
        except StoryError as exc:
            print(f"Could not answer: {exc}", file=sys.stderr)
            return 1
        _print_story(story)
        if args.report or args.open:
            visualizations = visual_narrative.build_match_story_visualizations(args.match_id, con)
            _maybe_report(args, story, visualizations)
    return 0


def _cmd_leaderboard(args: argparse.Namespace) -> int:
    role = "bowling" if args.bowling else "batting"
    depth = AnswerDepth(args.depth)
    with connect(args.processed_dir) as con:
        try:
            story = answer_story_request(StoryType.LEADERBOARD_STORY, con, question=" ".join(sys.argv[2:]), metric=args.metric, role=role, depth=depth)
        except StoryError as exc:
            print(f"Could not answer: {exc}", file=sys.stderr)
            return 1
        _print_story(story)
        if args.report or args.open:
            visualizations = visual_narrative.build_leaderboard_visualizations(args.metric, role, con)
            _maybe_report(args, story, visualizations)
    return 0


def _add_common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--depth", choices=["quick", "analysis", "deep_dive"], default="analysis")
    p.add_argument("--report", action="store_true", help="Write the HTML story report.")
    p.add_argument("--open", action="store_true", help="Open the HTML story report in the default browser.")
    p.add_argument("--out-dir", type=Path, default=Path("outputs/stories"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ipl_intelligence.story")
    parser.add_argument("--processed-dir", type=Path, default=DEFAULT_PROCESSED_DIR)
    subparsers = parser.add_subparsers(dest="command", required=True)

    compare_parser = subparsers.add_parser("compare", help="Evidence-backed player comparison.")
    compare_parser.add_argument("players", nargs=2)
    compare_parser.add_argument("--bowling", action="store_true")
    compare_parser.add_argument("--weights", help="Comma-separated dimension=weight pairs summing to ~1.0, e.g. 'runs=0.3,strike_rate=0.7'.")
    _add_common(compare_parser)
    compare_parser.set_defaults(func=_cmd_compare)

    player_parser = subparsers.add_parser("player", help="Player career story.")
    player_parser.add_argument("player")
    player_parser.add_argument("--bowling", action="store_true")
    _add_common(player_parser)
    player_parser.set_defaults(func=_cmd_player)

    matchup_parser = subparsers.add_parser("matchup", help="Batter-vs-bowler matchup story.")
    matchup_parser.add_argument("batter")
    matchup_parser.add_argument("bowler")
    _add_common(matchup_parser)
    matchup_parser.set_defaults(func=_cmd_matchup)

    match_parser = subparsers.add_parser("match", help="Match story (builds on Phase 9's investigation engine).")
    match_parser.add_argument("match_id")
    _add_common(match_parser)
    match_parser.set_defaults(func=_cmd_match)

    leaderboard_parser = subparsers.add_parser("leaderboard", help="Qualified leaderboard story.")
    leaderboard_parser.add_argument("metric")
    leaderboard_parser.add_argument("--bowling", action="store_true")
    _add_common(leaderboard_parser)
    leaderboard_parser.set_defaults(func=_cmd_leaderboard)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
