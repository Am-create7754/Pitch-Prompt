"""Interactive CLI: `python -m ipl_intelligence.ai [--ai] [--debug]`.

Deterministic mode (the default -- no flags, no API key needed) runs entirely through
Phase 6/5; `--ai` additionally enables the bounded AI tool-orchestration loop when
an AI provider is configured -- `OPENAI_API_KEY` (the default provider) or
`ANTHROPIC_API_KEY` -- and explains clearly, without crashing, when neither is. `--debug` prints route/tools/timing metadata after each answer -- never
internal chain-of-thought, just the same fields `AgentResponse` already exposes.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ipl_intelligence.ai import config
from ipl_intelligence.ai.agent import create_agent
from ipl_intelligence.ai.session import ConversationSession
from ipl_intelligence.analytics.db import connect

DEFAULT_PROCESSED_DIR = Path("data/processed")


def _print_debug(response) -> None:
    print(f"  [debug] route={response.route.value} iterations={response.iterations} "
          f"duration={response.duration_seconds * 1000:.1f}ms")
    if response.investigation is not None:
        inv = response.investigation
        print(
            f"  [debug] investigation_type={inv.investigation_type.value} match_id={inv.match_id} "
            f"team_focus={inv.team_focus} findings={len(inv.findings)} evidence={len(inv.evidence)} "
            f"visualizations={[r.spec_type for r in inv.visualization_recommendations]}"
        )
    if response.story is not None:
        s = response.story
        print(
            f"  [debug] story_type={s.story_type.value} depth={s.depth.value} route={s.route} "
            f"dimensions={[d.dimension for d in s.dimension_results]} claims={len(s.claims)} evidence={len(s.evidence)} "
            f"weighted={s.weighted_score is not None} visualizations={[r.spec_type for r in s.visualization_recommendations]}"
        )
        for c in s.claims[:8]:
            counter = f" counter_evidence={c.counter_evidence_ids}" if c.counter_evidence_ids else ""
            print(f"  [debug]   claim {c.claim_id} [{c.strength}] evidence={c.evidence_ids}{counter}")
    for tool in response.tools_executed:
        status = "ok" if tool.ok else "error"
        entities = {}
        if tool.query_result is not None and tool.query_result.canonical_query is not None:
            entities = tool.query_result.canonical_query.model_dump(exclude_none=True, exclude={"intent"})
        elif tool.match_intelligence_result is not None or tool.investigation_result is not None:
            entities = {"match_id": tool.arguments.get("match_id")}
        elif tool.story_result is not None:
            entities = {"story_type": tool.arguments.get("story_type")}
        print(f"  [debug]   tool={tool.tool} status={status} duration={tool.duration_seconds * 1000:.1f}ms resolved={entities}")
        if tool.argument_error:
            print(f"  [debug]     argument_error: {tool.argument_error}")
        elif tool.query_result is not None and tool.query_result.error is not None:
            print(f"  [debug]     validation_error: {tool.query_result.error.code.value} — {tool.query_result.error.message}")
    for warning in response.warnings:
        print(f"  [debug]   warning: {warning}")


def _write_investigation_report(response, processed_dir: Path, open_in_browser: bool) -> None:
    if response.investigation is None:
        print("  (no investigation to report -- this question didn't produce one)")
        return
    from ipl_intelligence.analytics.db import connect as _connect
    from ipl_intelligence.match_intelligence.match import build_match_intelligence
    from ipl_intelligence.visualization.report import build_match_report

    with _connect(processed_dir) as con:
        mi = build_match_intelligence(response.investigation.match_id, connection=con)
    report_path = build_match_report(mi, investigation=response.investigation)
    print(f"  Investigation report written: {report_path}")
    if open_in_browser:
        import webbrowser

        webbrowser.open(report_path.resolve().as_uri())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ipl_intelligence.ai", description="IPL Intelligence Agent")
    parser.add_argument("--ai", action="store_true", help="Enable the AI tool-orchestration route (requires OPENAI_API_KEY, or ANTHROPIC_API_KEY).")
    parser.add_argument("--debug", action="store_true", help="Print route/tool/timing diagnostics after each answer.")
    parser.add_argument("--report", action="store_true", help="For an investigation question, also write the mini match HTML report (with an Investigation section).")
    parser.add_argument("--open", action="store_true", help="Open the report in the default browser (implies --report).")
    parser.add_argument("--processed-dir", type=Path, default=DEFAULT_PROCESSED_DIR)
    parser.add_argument("question", nargs="*", help="Ask one question and exit instead of starting an interactive session.")
    args = parser.parse_args(argv)
    want_report = args.report or args.open

    with connect(args.processed_dir) as con:
        agent = create_agent(con, use_ai=args.ai)
        season_min, season_max = agent.dataset_coverage

        if args.question:
            response = agent.ask(" ".join(args.question), ConversationSession())
            print(response.answer)
            if args.debug:
                _print_debug(response)
            if want_report:
                _write_investigation_report(response, args.processed_dir, args.open)
            return 0

        print("IPL Intelligence Agent")
        print(f"Dataset: IPL {season_min}-{season_max}")
        if args.ai and agent.provider is None:
            print(
                f"(--ai requested but none of {config.OPENAI_API_KEY_ENV_VAR}, {config.API_KEY_ENV_VAR} or "
                f"{config.GEMINI_API_KEY_ENV_VAR} is set -- running in deterministic mode only)"
            )
        elif args.ai and args.debug:
            provider_choice = config.resolve_provider_choice()
            model = {"anthropic": config.get_model, "gemini": config.get_gemini_model}.get(provider_choice, config.get_openai_model)()
            print(f"(AI provider: {provider_choice}, model: {model})")
        elif not args.ai:
            print("(deterministic mode -- pass --ai to enable AI-assisted reasoning for complex questions)")
        print("Type 'exit' to quit")
        print()

        session = ConversationSession()
        while True:
            try:
                question = input("You > ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return 0
            if not question:
                continue
            if question.lower() in {"exit", "quit"}:
                return 0
            response = agent.ask(question, session)
            print(f"Agent > {response.answer}")
            if args.debug:
                _print_debug(response)
            if want_report:
                _write_investigation_report(response, args.processed_dir, args.open)
            print()


if __name__ == "__main__":
    sys.exit(main())
