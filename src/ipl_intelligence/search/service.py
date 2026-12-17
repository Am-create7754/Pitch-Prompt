"""Top-level Universal Search / Detective orchestration -- the ONE function
`/api/search`, `/api/detective`, and `ai.agent.Agent`'s Phase 13 routing hook all
call. Ties together `parser`/`ai_parser` -> `validator` -> `executor` ->
evidence/visualization -> `model.SearchResponse` (brief's end-to-end diagram).
"""

from __future__ import annotations

import duckdb

from ipl_intelligence.ai.provider import AIProvider
from ipl_intelligence.search import executor, parser, patterns
from ipl_intelligence.search.evidence import checkpoint_phrase, describe_condition
from ipl_intelligence.search.model import (
    ComparisonOp,
    CricketQuery,
    QueryInterpretation,
    SearchError,
    SearchResponse,
    SearchResultItem,
    SearchTarget,
    SearchWarningCode,
)
from ipl_intelligence.search.validator import validate_query

MAX_PATTERN_CHARTS = 3
"""Detective responses carry a proving chart for (at most) the top 3 results --
enough to verify the ranking visually without shipping a chart per row."""


def _describe_query(query: CricketQuery, resolved: dict[str, str] | None = None) -> QueryInterpretation:
    resolved = resolved or {}
    parts: list[str] = []
    if query.pattern is not None:
        try:
            d = patterns.PATTERN_DEFINITIONS[patterns.PatternType(query.pattern)]
            parts.append(f"pattern: {d.name} — {d.definition}")
        except ValueError:
            parts.append(f"pattern: {query.pattern}")
        if query.pattern_thresholds:
            parts.append("thresholds: " + ", ".join(f"{k} = {v}" for k, v in query.pattern_thresholds.items()))
        if query.min_pattern_strength is not None:
            parts.append(f"pattern strength ≥ {query.min_pattern_strength}")
    for c in query.conditions:
        parts.append(describe_condition(c))
    if query.innings is not None:
        parts.append("innings = " + ("batting first" if query.innings == 1 else "chasing"))
    labels = (("player", query.player), ("batter", query.batter), ("bowler", query.bowler), ("team", query.team),
              ("opponent", query.opponent_team), ("venue", query.venue), ("season", query.season), ("phase", query.phase))
    for label, val in labels:
        if val is not None:
            shown = resolved.get(label)
            parts.append(f"{label} = {shown}" + (f" (from {val!r})" if shown and shown.casefold() != str(val).casefold() else "") if shown else f"{label} = {val}")
    for key, value in resolved.items():
        if key not in {label for label, _ in labels}:
            parts.append(f"{key}: {value}")
    if query.date_from is not None:
        parts.append(f"from {query.date_from}")
    if query.date_to is not None:
        parts.append(f"to {query.date_to}")
    if query.role is not None and query.target == SearchTarget.PLAYER_INNINGS:
        parts.append(f"role = {query.role}")
    sort_desc = (
        f"{query.sort.field.replace('_', ' ')}, {'highest' if query.sort.direction == 'desc' else 'lowest'} first"
        if query.sort is not None
        else ("pattern strength, highest first" if query.pattern else None)
    )
    return QueryInterpretation(target=query.target, conditions_described=parts, sort_described=sort_desc, source="deterministic")


# ---------------------------------------------------------------------------
# Visualizations -- each one proves a returned result; evidence intervals and chart
# bands are computed from the same numbers, in the chart's own x-units.
# ---------------------------------------------------------------------------


def _ball_range(mi, innings_number: int, start_over: int, end_over: int) -> tuple[int, int] | None:
    """(start, end) in the score-progression chart's x-units (cumulative legal balls)
    for overs start_over..end_over of `innings_number`."""
    overs = sorted((o for o in mi.over_states if o.innings_number == innings_number), key=lambda o: o.over_number)
    before = [o for o in overs if o.over_number < start_over]
    through = [o for o in overs if o.over_number <= end_over]
    if not through:
        return None
    return (before[-1].cumulative_legal_balls if before else 0, through[-1].cumulative_legal_balls)


def _pattern_chart(m, evidence_id: str, mi):
    from ipl_intelligence.visualization.builders import build_chase_pressure_spec, build_partnerships_spec, build_score_progression_spec
    from ipl_intelligence.visualization.spec import Annotation

    name = patterns.PATTERN_DEFINITIONS[m.pattern].name
    if m.chart == "partnerships":
        spec = build_partnerships_spec(mi, m.innings_number)
        a, b = m.metrics.get("batter_a"), m.metrics.get("batter_b")
        for series in spec.series:
            for point in series.points:
                if isinstance(point.y, str) and a and b and point.y.startswith(f"{a} & {b}") and point.x == m.metrics.get("partnership_runs"):
                    point.label = f"{evidence_id} ({name}): {point.label}"
                    point.meta["evidence_id"] = evidence_id
        return spec, None
    if m.chart == "chase_pressure":
        spec = build_chase_pressure_spec(mi)
        highlight = (m.interval[0], m.interval[1]) if m.interval else None
    else:
        spec = build_score_progression_spec(mi, highlight_collapses=False, highlight_turning_points=False)
        highlight = _ball_range(mi, m.innings_number, int(m.interval[0]), int(m.interval[1])) if m.interval and m.innings_number else None
    if highlight is not None and spec.supported:
        x_end = highlight[1] if highlight[1] > highlight[0] else highlight[0] + (1 if m.chart == "chase_pressure" else 6)
        spec.annotations.append(Annotation(x=highlight[0], x_end=x_end, text=f"{evidence_id}: {name} ({m.batting_team})", kind="collapse"))
        highlight = (highlight[0], x_end)
    return spec, highlight


def _attach_pattern_charts(result: executor.ExecutionResult, connection) -> dict[str, dict]:
    from ipl_intelligence.match_intelligence.match import build_match_intelligence_batch

    top = list(zip(result.items, result.pattern_matches))[:MAX_PATTERN_CHARTS]
    if not top:
        return {}
    mis = build_match_intelligence_batch(list(dict.fromkeys(m.match_id for _, m in top)), connection)
    specs: dict[str, dict] = {}
    for item, m in top:
        mi = mis.get(m.match_id)
        if mi is None:
            continue
        evidence_id = item.evidence_ids[0]
        spec, highlight = _pattern_chart(m, evidence_id, mi)
        key = f"{evidence_id}:{spec.spec_type}"
        specs[key] = spec.model_dump(mode="json")
        result.evidence[evidence_id]["visualization_ref"] = key
        result.evidence[evidence_id]["highlight_range"] = list(highlight) if highlight else None
    return specs


def _match_chart(query: CricketQuery, item: SearchResultItem, evidence: dict, connection) -> dict[str, dict]:
    from ipl_intelligence.match_intelligence.match import build_match_intelligence_batch
    from ipl_intelligence.visualization.builders import build_chase_pressure_spec, build_score_progression_spec
    from ipl_intelligence.visualization.spec import Annotation

    mi = build_match_intelligence_batch([item.match_id], connection).get(item.match_id)
    if mi is None:
        return {}
    chase_fields = {"target_runs", "chase_successful", "required_run_rate", "runs_required"}
    checkpointed = [c for c in query.conditions if c.checkpoint is not None and c.checkpoint.is_set() and c.field != "required_run_rate"]
    if checkpointed or not any(c.field in chase_fields for c in query.conditions):
        spec = build_score_progression_spec(mi, highlight_collapses=False, highlight_turning_points=False)
        for c in checkpointed:
            over = c.checkpoint.after_over if c.checkpoint.after_over is not None else c.checkpoint.at_over
            if over is not None:
                rng = _ball_range(mi, item.innings_number, over, over)
                if rng:
                    spec.annotations.append(Annotation(x=rng[1], text=f"{c.field}{checkpoint_phrase(c)}", kind="turning_point"))
            elif c.checkpoint.before_score is not None:
                overs = sorted((o for o in mi.over_states if o.innings_number == item.innings_number), key=lambda o: o.over_number)
                reached = next((o for o in overs if o.cumulative_runs >= c.checkpoint.before_score), None)
                if reached is not None:
                    rng = _ball_range(mi, item.innings_number, reached.over_number, reached.over_number)
                    if rng:
                        spec.annotations.append(Annotation(
                            x=rng[0], x_end=rng[1], text=f"reached {c.checkpoint.before_score} in over {reached.over_number}", kind="collapse",
                        ))
    else:
        spec = build_chase_pressure_spec(mi)
    key = f"{item.evidence_ids[0]}:{spec.spec_type}"
    evidence[item.evidence_ids[0]]["visualization_ref"] = key
    return {key: spec.model_dump(mode="json")}


def _player_innings_chart(query: CricketQuery, item: SearchResultItem, evidence: dict, connection) -> dict[str, dict]:
    from ipl_intelligence.search.temporal import batter_progression
    from ipl_intelligence.visualization.builders import build_batter_progression_spec

    if query.role == "bowling":
        return {}
    match_id, innings_number, player_id = item.entity_id.split(":")
    checkpoint = next((c.checkpoint.after_balls for c in query.conditions if c.checkpoint is not None and c.checkpoint.after_balls is not None), None)
    series = batter_progression(match_id, int(innings_number), player_id, connection)
    spec = build_batter_progression_spec(item.display_label, series, checkpoint_balls=checkpoint, subtitle=item.summary)
    key = f"{item.evidence_ids[0]}:{spec.spec_type}"
    evidence[item.evidence_ids[0]]["visualization_ref"] = key
    return {key: spec.model_dump(mode="json")}


def _threshold_chart(query: CricketQuery, items: list[SearchResultItem]) -> dict[str, dict]:
    from ipl_intelligence.visualization.builders import build_threshold_bar_spec

    cond = next((c for c in query.conditions if c.op in (ComparisonOp.GT, ComparisonOp.GTE, ComparisonOp.LT, ComparisonOp.LTE) and not (c.checkpoint and c.checkpoint.is_set())), None)
    if cond is None:
        return {}
    rows = [(i.display_label, next(m.value for m in i.metrics if m.field == cond.field)) for i in items if any(m.field == cond.field for m in i.metrics)]
    spec = build_threshold_bar_spec(
        f"{describe_condition(cond)} — {len(rows)} shown", cond.field.replace("_", " "), rows,
        threshold=float(cond.value), threshold_label=describe_condition(cond),
    )
    return {spec.spec_type: spec.model_dump(mode="json")}


def _build_visualizations(query: CricketQuery, result: executor.ExecutionResult, connection) -> dict[str, dict]:
    """Charts that prove results (brief section 21: "do not build charts simply
    because a result exists"). A chart failure never fails the search."""
    if not result.items:
        return {}
    try:
        if query.pattern is not None:
            return _attach_pattern_charts(result, connection)
        top = result.items[0]
        if query.target in (SearchTarget.MATCH, SearchTarget.INNINGS, SearchTarget.TEAM_INNINGS) and top.match_id:
            return _match_chart(query, top, result.evidence, connection)
        if query.target == SearchTarget.PLAYER_INNINGS and top.match_id:
            return _player_innings_chart(query, top, result.evidence, connection)
        if query.target in (SearchTarget.BATTER, SearchTarget.BOWLER, SearchTarget.MATCHUP):
            return _threshold_chart(query, result.items)
        if query.target == SearchTarget.PARTNERSHIP and top.match_id:
            from ipl_intelligence.match_intelligence.match import build_match_intelligence_batch
            from ipl_intelligence.visualization.builders import build_partnerships_spec

            mi = build_match_intelligence_batch([top.match_id], connection).get(top.match_id)
            if mi is not None:
                spec = build_partnerships_spec(mi, top.innings_number)
                key = f"{top.evidence_ids[0]}:{spec.spec_type}"
                result.evidence[top.evidence_ids[0]]["visualization_ref"] = key
                return {key: spec.model_dump(mode="json")}
    except Exception:
        return {}
    return {}


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def _error_response(query: CricketQuery, source: str, errors: list[SearchError]) -> SearchResponse:
    interpretation = _describe_query(query)
    interpretation.source = source
    return SearchResponse(query=query, interpretation=interpretation, result_count=0, total_count=0, errors=errors)


def run_search(
    *, question: str | None = None, query: CricketQuery | None = None, connection: duckdb.DuckDBPyConnection, provider: AIProvider | None = None,
) -> SearchResponse:
    """Either `question` (natural language) or an already-built `query` must be
    given. Deterministic parsing is tried first; a recognized-but-unsupported concept
    (e.g. "spinners" -- no bowling-style data) is rejected honestly WITHOUT asking the
    AI; the AI-assisted parser (brief section 8/9) is only consulted when
    deterministic parsing fails AND `provider` is not `None`, and its output goes
    through the exact same validator."""
    source = "deterministic"
    if query is None:
        if question is None:
            raise ValueError("run_search requires either `question` or `query`")
        unsupported = parser.detect_unsupported(question)
        if unsupported is not None:
            return _error_response(CricketQuery(target=SearchTarget.MATCH), source, [SearchError(code=SearchWarningCode.UNSUPPORTED_CONDITION, message=unsupported)])
        query = parser.parse(question)
        if query is None and provider is not None:
            from ipl_intelligence.search.ai_parser import parse_with_ai_explained

            source = "ai_assisted"
            query, reason = parse_with_ai_explained(question, provider)
            if query is None:
                return _error_response(CricketQuery(target=SearchTarget.MATCH), source, [SearchError(
                    code=SearchWarningCode.AI_PARSER_UNAVAILABLE,
                    message="Could not interpret this as a search deterministically, and AI-assisted parsing failed"
                    + (f": {reason}." if reason else "."),
                )])
        if query is None:
            return _error_response(CricketQuery(target=SearchTarget.MATCH), source, [SearchError(
                code=SearchWarningCode.INVALID_QUERY,
                message="Could not interpret this as a search. (AI-assisted parsing is turned off or not configured -- only deterministic search phrasing is supported; "
                "see /api/search/capabilities for supported conditions and example phrasings.)",
            )])

    normalized, issues = validate_query(query)
    if normalized is None:
        return _error_response(query, source, [SearchError(code=i.code, message=i.message) for i in issues])

    result = executor.execute(normalized, connection)
    errors = [SearchError(code=i.code, message=i.message) for i in result.errors]
    warnings = []
    if not errors and not result.items:
        warnings.append(SearchError(code=SearchWarningCode.NO_RESULTS, message="No results matched this search in the current dataset."))
    if not errors and result.total_count > len(result.items):
        warnings.append(SearchError(
            code=SearchWarningCode.TRUNCATED,
            message=f"Showing {len(result.items)} of {result.total_count} matching results (limit {normalized.limit}).",
        ))

    visualizations = _build_visualizations(normalized, result, connection) if not errors else {}
    interpretation = _describe_query(normalized, result.resolved)
    interpretation.source = source

    return SearchResponse(
        query=normalized, interpretation=interpretation, result_count=len(result.items), total_count=result.total_count,
        items=result.items, evidence=result.evidence, visualizations=visualizations, warnings=warnings, errors=errors,
    )
