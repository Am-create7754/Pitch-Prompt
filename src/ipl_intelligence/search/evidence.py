"""Deterministic "why did this match?" evidence (brief section 20) -- reuses
`investigation.models.EvidenceItem` directly (brief section 26: "reuse existing
evidence/visualization contracts") rather than inventing a parallel evidence shape.
Every value here comes from the row/object a search already fetched from
`analytics`/`match_intelligence` -- an AI layer may narrate this, never invent it
(CLAUDE.md rule 2).
"""

from __future__ import annotations

from ipl_intelligence.investigation.models import EvidenceItem
from ipl_intelligence.search.model import ComparisonOp, Condition, CricketQuery

_counter = {"n": 0}

FIELD_LABELS: dict[str, str] = {
    "target_runs": "chase target", "runs": "runs", "wickets": "wickets", "result": "result",
    "chase_successful": "successful chase", "required_run_rate": "required run rate", "runs_required": "runs required",
    "balls_faced": "balls faced", "strike_rate": "strike rate", "economy": "economy", "legal_balls": "legal balls",
    "runs_conceded": "runs conceded", "average": "average", "dismissals": "dismissals", "balls": "balls",
    "fours": "fours", "sixes": "sixes", "hundreds": "hundreds", "fifties": "fifties", "innings": "innings", "matches": "matches",
}
_OP_SYMBOLS = {
    ComparisonOp.EQ: "=", ComparisonOp.NE: "≠", ComparisonOp.GT: ">", ComparisonOp.GTE: "≥",
    ComparisonOp.LT: "<", ComparisonOp.LTE: "≤", ComparisonOp.BETWEEN: "between", ComparisonOp.IN: "in",
}


def _next_id() -> str:
    _counter["n"] += 1
    return f"S{_counter['n']}"


def reset_ids() -> None:
    """Called at the start of every `executor.execute` so evidence ids are
    deterministic per search ("S1", "S2", ...), not globally incrementing."""
    _counter["n"] = 0


def checkpoint_phrase(c: Condition) -> str:
    cp = c.checkpoint
    if cp is None or not cp.is_set():
        return ""
    if cp.before_score is not None:
        return f" before reaching {cp.before_score}"
    if cp.after_over is not None:
        return f" after {cp.after_over + 1} overs"
    if cp.at_over is not None:
        return f" after {cp.at_over + 1} overs"
    return f" after {cp.after_balls} balls faced"


def describe_condition(c: Condition, actual=None) -> str:
    """"chase target ≥ 180 (actual: 184)" -- the rule and, when known, the measured
    value that satisfied it."""
    label = FIELD_LABELS.get(c.field, c.field.replace("_", " "))
    if c.field == "chase_successful" and c.op == ComparisonOp.EQ:
        text = "successful chase" if c.value else "unsuccessful chase"
    elif c.field == "required_run_rate" and (c.checkpoint is None or not c.checkpoint.is_set()):
        text = f"required run rate reached {_OP_SYMBOLS[c.op]} {c.value}"
    elif c.op == ComparisonOp.BETWEEN:
        text = f"{label}{checkpoint_phrase(c)} between {c.value} and {c.value2}"
    else:
        text = f"{label}{checkpoint_phrase(c)} {_OP_SYMBOLS[c.op]} {c.value}"
    if actual is not None and c.field != "chase_successful":
        shown = round(actual, 2) if isinstance(actual, float) else actual
        suffix = " (peak)" if c.field == "required_run_rate" and (c.checkpoint is None or not c.checkpoint.is_set()) else ""
        text += f" (actual: {shown}{suffix})"
    return text


def describe_conditions(query: CricketQuery, row: dict) -> list[str]:
    """One line per condition with its actual value from `row` (checkpoint/derived
    values are stored as `__cond{i}_value` by the executor)."""
    out = []
    for idx, c in enumerate(query.conditions):
        key = f"__cond{idx}_value"
        actual = row.get(key) if key in row else row.get(c.field)
        out.append(describe_condition(c, actual))
    return out


def build_match_condition_evidence(row: dict, query: CricketQuery) -> tuple[str, dict]:
    eid = _next_id()
    values = {"runs": row["runs"], "wickets": row["wickets"], "result": row.get("result")}
    if row.get("target_runs") is not None:
        values["target_runs"] = row["target_runs"]
    for idx, c in enumerate(query.conditions):
        key = f"__cond{idx}_value"
        if key in row and row[key] is not None:
            values[f"{c.field}{checkpoint_phrase(c).replace(' ', '_')}"] = row[key]
    item = EvidenceItem(
        evidence_id=eid, evidence_type="SEARCH_MATCH", match_id=row["match_id"], innings_number=row.get("innings_number"),
        entities=[row.get("batting_team") or ""], values=values, source_tool="search.executor.execute_match_target",
        significance="; ".join(describe_conditions(query, row)) or "matched the requested search scope.",
    )
    return eid, item.model_dump(mode="json")


def build_player_innings_evidence(row: dict, query: CricketQuery, checkpoint_values: dict | None = None) -> tuple[str, dict]:
    eid = _next_id()
    values = {k: v for k, v in row.items() if k in ("runs", "balls_faced", "strike_rate", "fours", "sixes", "wickets", "economy", "runs_conceded", "legal_balls")}
    for key, value in (checkpoint_values or {}).items():
        idx = int(key.removeprefix("__cond").removesuffix("_value"))
        c = query.conditions[idx]
        values[f"{c.field}{checkpoint_phrase(c).replace(' ', '_')}"] = value
    item = EvidenceItem(
        evidence_id=eid, evidence_type="SEARCH_PLAYER_INNINGS", match_id=row.get("match_id", ""), innings_number=row.get("innings_number"),
        entities=[row.get("display_name", "")], values=values, source_tool="search.executor.execute_player_innings_target",
        significance="; ".join(describe_conditions(query, row)) or "matched the requested search scope.",
    )
    return eid, item.model_dump(mode="json")


def build_aggregate_evidence(row: dict, query: CricketQuery, label: str) -> tuple[str, dict]:
    eid = _next_id()
    values = {k: v for k, v in row.items() if isinstance(v, (int, float)) and not isinstance(v, bool) and not k.endswith("_id")}
    item = EvidenceItem(
        evidence_id=eid, evidence_type="SEARCH_AGGREGATE", match_id="", entities=[label], values=values,
        source_tool="search.executor", significance="; ".join(describe_conditions(query, row)) or "matched the requested search scope.",
    )
    return eid, item.model_dump(mode="json")


def build_partnership_evidence(match_id: str, partnership, query: CricketQuery) -> tuple[str, dict]:
    eid = _next_id()
    item = EvidenceItem(
        evidence_id=eid, evidence_type="SEARCH_PARTNERSHIP", match_id=match_id, innings_number=partnership.innings_number,
        over_range=(partnership.start_over, partnership.end_over),
        entities=[partnership.batter_a_display_name, partnership.batter_b_display_name],
        values={
            "runs": partnership.runs, "legal_balls": partnership.legal_balls, "start_score": partnership.start_score, "end_score": partnership.end_score,
            "batter_a_runs": partnership.batter_a_runs, "batter_b_runs": partnership.batter_b_runs,
        },
        source_tool="match_intelligence.partnerships.reconstruct_partnerships",
        significance="; ".join(describe_conditions(query, {"runs": partnership.runs, "legal_balls": partnership.legal_balls})) or "partnership in scope.",
        visualization_ref="partnerships",
    )
    return eid, item.model_dump(mode="json")


def build_pattern_evidence(evidence_id: str, match, row: dict) -> dict:
    """`match` is a `patterns.PatternMatch`. `over_range` is the pattern's interval in
    overs; `visualization_ref`/`highlight_range` are filled in by
    `service._attach_pattern_charts` in the proving chart's own x-units."""
    item = EvidenceItem(
        evidence_id=evidence_id, evidence_type=f"DETECTIVE_{match.pattern.value.upper()}", match_id=match.match_id,
        innings_number=match.innings_number,
        over_range=(int(match.interval[0]), int(match.interval[1])) if match.interval else None,
        entities=[e for e in (match.batting_team,) if e],
        values={k: v for k, v in match.metrics.items() if not isinstance(v, list)} | {"result": match.result},
        source_tool="search.patterns", significance=" ".join(match.why_matched),
    )
    return item.model_dump(mode="json")
