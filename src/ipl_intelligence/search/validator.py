"""Validates a `CricketQuery` before it ever reaches the executor (brief section 6:
"NL -> AST -> VALIDATION -> SAFE COMPILER"). This is the ONE gate both the
deterministic parser's output and the AI-assisted parser's output must pass through
identically (brief section 8) -- an AI-produced AST gets no special treatment.

Rejects: unknown fields, operators not allowed for a field, a value of the wrong type
for a field, a field used against a target it doesn't support, a role-specific field
used against the wrong role, an unknown pattern / pattern threshold, a filter the
target can't honor (e.g. `phase` on a match search -- never silently ignored), and
pathological queries (too many conditions, checkpoints, or too high a limit) per
brief section 32. Every rejection is a structured `ValidationIssue`; nothing raises.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from pydantic import ValidationError

from ipl_intelligence.analytics.phases import VALID_PHASES
from ipl_intelligence.search.model import ComparisonOp, CricketQuery, SearchTarget, SearchWarningCode, SortSpec
from ipl_intelligence.search.registry import CONDITION_REGISTRY, resolve_field_name

MAX_CONDITIONS = 8
MAX_LIMIT = 100
MAX_CHECKPOINTS = 4
"""How many of a query's conditions may carry a `checkpoint` -- each one requires a
ball-by-ball evaluation; bounded so a query can't demand an unbounded amount of
per-item work (brief section 32)."""
MAX_ENTITY_TEXT = 100
MAX_CHECKPOINT_OVER = 19
MAX_CHECKPOINT_BALLS = 120
MAX_CHECKPOINT_SCORE = 400

_MATCH_LEVEL_TARGETS = frozenset({SearchTarget.MATCH, SearchTarget.INNINGS, SearchTarget.TEAM_INNINGS})
_RESULT_VALUES = frozenset({"win", "loss", "tie", "no result"})
_COMMON_FILTERS = frozenset({"season", "date_from", "date_to"})
FILTER_SUPPORT: dict[SearchTarget, frozenset[str]] = {
    **{t: _COMMON_FILTERS | {"team", "opponent_team", "venue", "innings"} for t in _MATCH_LEVEL_TARGETS},
    SearchTarget.PLAYER_INNINGS: _COMMON_FILTERS | {"player", "team", "opponent_team", "venue", "phase"},
    SearchTarget.BATTER: _COMMON_FILTERS | {"team", "opponent_team", "venue", "phase"},
    SearchTarget.BOWLER: _COMMON_FILTERS | {"team", "opponent_team", "venue", "phase"},
    SearchTarget.MATCHUP: _COMMON_FILTERS | {"player", "batter", "bowler", "phase"},
    SearchTarget.PARTNERSHIP: _COMMON_FILTERS | {"player", "team", "opponent_team", "venue", "innings"},
}
"""Which scope filters each target's executor actually applies -- anything else is
rejected, never silently ignored."""
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass(frozen=True)
class ValidationIssue:
    code: SearchWarningCode
    message: str


def _value_ok(value_type: str, value) -> bool:
    if value_type in ("int", "float"):
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if value_type == "bool":
        return isinstance(value, bool)
    if value_type == "str":
        return isinstance(value, str)
    return False


def _infer_role(query: CricketQuery, canonical_fields: list[str]) -> str | None:
    if query.role is not None or query.target not in (SearchTarget.PLAYER_INNINGS,):
        return query.role
    roles = {CONDITION_REGISTRY[f].requires_role for f in canonical_fields if CONDITION_REGISTRY[f].requires_role}
    if len(roles) == 1:
        return roles.pop()
    return "batting"


def validate_query(query: CricketQuery) -> tuple[CricketQuery | None, list[ValidationIssue]]:
    """Returns `(normalized_query, [])` on success -- field names canonicalized, a
    PLAYER_INNINGS role inferred when unambiguous -- or `(None, issues)`."""
    from ipl_intelligence.search.patterns import PatternThresholds, PatternType

    issues: list[ValidationIssue] = []

    def reject(code: SearchWarningCode, message: str) -> None:
        issues.append(ValidationIssue(code, message))

    if len(query.conditions) > MAX_CONDITIONS:
        reject(SearchWarningCode.QUERY_TOO_COMPLEX, f"Too many conditions ({len(query.conditions)}); at most {MAX_CONDITIONS} are supported per search.")

    if query.role is not None and query.role not in ("batting", "bowling"):
        reject(SearchWarningCode.INVALID_QUERY, f"role must be 'batting' or 'bowling' (got {query.role!r}).")

    checkpointed = 0
    normalized_conditions = []
    for cond in query.conditions:
        canonical = resolve_field_name(cond.field)
        if canonical is None:
            reject(SearchWarningCode.UNSUPPORTED_CONDITION, f"{cond.field!r} is not a supported search condition.")
            continue
        cdef = CONDITION_REGISTRY[canonical]

        if query.target not in cdef.targets:
            reject(
                SearchWarningCode.UNSUPPORTED_CONDITION,
                f"{canonical!r} does not apply to target {query.target.value!r} (supported for: {sorted(t.value for t in cdef.targets)}).",
            )
            continue

        if cond.op not in cdef.operators:
            reject(SearchWarningCode.INVALID_QUERY, f"Operator {cond.op.value!r} is not supported for {canonical!r}.")
            continue

        if cond.op == ComparisonOp.IN:
            if not isinstance(cond.value, list) or not cond.value or not all(_value_ok(cdef.value_type, v) for v in cond.value):
                reject(SearchWarningCode.INVALID_QUERY, f"{canonical!r} 'in' needs a non-empty list of {cdef.value_type} values.")
                continue
        elif not _value_ok(cdef.value_type, cond.value):
            reject(SearchWarningCode.INVALID_QUERY, f"{canonical!r} needs a {cdef.value_type} value (got {cond.value!r}).")
            continue

        if cond.op == ComparisonOp.BETWEEN:
            if cond.value2 is None or not _value_ok(cdef.value_type, cond.value2):
                reject(SearchWarningCode.INVALID_QUERY, f"{canonical!r} uses BETWEEN but no numeric upper bound (value2) was given.")
                continue
            if cond.value2 < cond.value:
                reject(SearchWarningCode.INVALID_QUERY, f"{canonical!r} BETWEEN bounds are reversed ({cond.value} > {cond.value2}).")
                continue

        if canonical == "result" and cond.value not in _RESULT_VALUES and not isinstance(cond.value, list):
            reject(SearchWarningCode.INVALID_QUERY, f"result must be one of {sorted(_RESULT_VALUES)} (got {cond.value!r}).")
            continue

        if cdef.requires_role is not None and query.role is not None and query.role != cdef.requires_role:
            reject(SearchWarningCode.INVALID_QUERY, f"{canonical!r} is a {cdef.requires_role} condition but this search's role is {query.role!r}.")
            continue

        if cdef.requires_checkpoint and (cond.checkpoint is None or not cond.checkpoint.is_set()):
            reject(SearchWarningCode.INVALID_QUERY, f"{canonical!r} needs a checkpoint (e.g. after_over).")
            continue

        if cond.checkpoint is not None and cond.checkpoint.is_set():
            if not cdef.supports_checkpoint:
                reject(SearchWarningCode.UNSUPPORTED_CONDITION, f"{canonical!r} does not support a temporal/state checkpoint.")
                continue
            cp = cond.checkpoint
            set_dims = [n for n in ("after_balls", "after_over", "before_score", "at_over") if getattr(cp, n) is not None]
            if len(set_dims) != 1:
                reject(SearchWarningCode.INVALID_QUERY, f"A checkpoint must set exactly one of after_balls/after_over/before_score/at_over (got {set_dims}).")
                continue
            bound = {"after_balls": MAX_CHECKPOINT_BALLS, "after_over": MAX_CHECKPOINT_OVER, "at_over": MAX_CHECKPOINT_OVER, "before_score": MAX_CHECKPOINT_SCORE}[set_dims[0]]
            player_level = query.target in (SearchTarget.PLAYER_INNINGS,)
            if player_level and set_dims[0] != "after_balls":
                reject(SearchWarningCode.UNSUPPORTED_CONDITION, f"A {query.target.value!r} search only supports 'after N balls faced' checkpoints (got {set_dims[0]}).")
                continue
            if not player_level and set_dims[0] == "after_balls":
                reject(SearchWarningCode.UNSUPPORTED_CONDITION, f"'after N balls faced' checkpoints only apply to one batter's innings, not {query.target.value!r} searches.")
                continue
            if set_dims[0] == "before_score" and canonical != "wickets":
                reject(SearchWarningCode.UNSUPPORTED_CONDITION, "A 'before reaching score N' checkpoint only applies to wickets.")
                continue
            dim_value = getattr(cp, set_dims[0])
            if not 0 <= dim_value <= bound:
                reject(SearchWarningCode.INVALID_QUERY, f"Checkpoint {set_dims[0]}={dim_value} is out of range (0-{bound}).")
                continue
            checkpointed += 1

        normalized_conditions.append(cond.model_copy(update={"field": canonical}))

    if checkpointed > MAX_CHECKPOINTS:
        reject(SearchWarningCode.QUERY_TOO_COMPLEX, f"Too many temporal/state conditions ({checkpointed}); at most {MAX_CHECKPOINTS} are supported per search.")

    if query.limit < 1 or query.limit > MAX_LIMIT:
        reject(SearchWarningCode.INVALID_QUERY, f"limit must be between 1 and {MAX_LIMIT} (got {query.limit}).")

    if query.min_sample_size is not None and query.min_sample_size < 0:
        reject(SearchWarningCode.INVALID_QUERY, "min_sample_size must be >= 0.")

    for name in ("player", "batter", "bowler", "team", "opponent_team", "venue", "season"):
        text = getattr(query, name)
        if text is not None and (not text.strip() or len(text) > MAX_ENTITY_TEXT):
            reject(SearchWarningCode.INVALID_QUERY, f"{name} must be 1-{MAX_ENTITY_TEXT} characters.")

    for name in ("date_from", "date_to"):
        value = getattr(query, name)
        if value is not None and not _DATE_RE.match(value):
            reject(SearchWarningCode.INVALID_QUERY, f"{name} must be a YYYY-MM-DD date (got {value!r}).")

    supported_filters = FILTER_SUPPORT[query.target]
    for name in ("player", "batter", "bowler", "team", "opponent_team", "venue", "phase", "innings"):
        if getattr(query, name) is not None and name not in supported_filters:
            reject(
                SearchWarningCode.UNSUPPORTED_CONDITION,
                f"A {name.replace('_', ' ')} filter isn't supported for {query.target.value!r} searches "
                f"(supported filters: {sorted(supported_filters)}).",
            )

    if query.phase is not None and query.phase not in VALID_PHASES:
        reject(SearchWarningCode.INVALID_QUERY, f"phase must be one of {sorted(VALID_PHASES)} (got {query.phase!r}).")

    if query.innings is not None and query.innings not in (1, 2):
        reject(SearchWarningCode.INVALID_QUERY, f"innings must be 1 (batting first) or 2 (chasing) (got {query.innings}).")

    thresholds = None
    if query.pattern is not None:
        try:
            PatternType(query.pattern)
        except ValueError:
            reject(SearchWarningCode.UNSUPPORTED_CONDITION, f"{query.pattern!r} is not a known Detective pattern (known: {sorted(p.value for p in PatternType)}).")
        if query.target not in _MATCH_LEVEL_TARGETS:
            reject(SearchWarningCode.INVALID_QUERY, f"A Detective pattern search returns matches; target {query.target.value!r} can't be combined with a pattern.")
        if query.min_pattern_strength is not None and query.min_pattern_strength < 0:
            reject(SearchWarningCode.INVALID_QUERY, "min_pattern_strength must be >= 0.")
        if query.pattern_thresholds:
            try:
                thresholds = PatternThresholds(**query.pattern_thresholds)
            except ValidationError as exc:
                problems = "; ".join(f"{'.'.join(str(x) for x in e['loc'])}: {e['msg']}" for e in exc.errors())
                reject(SearchWarningCode.INVALID_QUERY, f"Invalid pattern_thresholds ({problems}).")
    elif query.pattern_thresholds or query.min_pattern_strength is not None:
        reject(SearchWarningCode.INVALID_QUERY, "pattern_thresholds/min_pattern_strength need a Detective pattern.")

    normalized_sort = query.sort
    if query.sort is not None:
        direction = query.sort.direction.strip().lower()
        if direction not in ("asc", "desc"):
            reject(SearchWarningCode.INVALID_QUERY, f"sort direction must be 'asc' or 'desc' (got {query.sort.direction!r}).")
        sort_field = query.sort.field.strip().lower()
        if sort_field == "pattern_strength":
            if query.pattern is None:
                reject(SearchWarningCode.INVALID_QUERY, "Sorting by pattern_strength needs a Detective pattern.")
            canonical_sort = sort_field
        else:
            canonical_sort = resolve_field_name(sort_field)
            if canonical_sort is None or query.target not in CONDITION_REGISTRY[canonical_sort].targets:
                reject(SearchWarningCode.INVALID_QUERY, f"Cannot sort by {query.sort.field!r} for target {query.target.value!r}.")
        normalized_sort = SortSpec(field=canonical_sort or sort_field, direction=direction)

    if issues:
        return None, issues
    update = {
        "conditions": normalized_conditions, "sort": normalized_sort,
        "role": _infer_role(query, [c.field for c in normalized_conditions]),
    }
    if thresholds is not None:
        update["pattern_thresholds"] = {k: getattr(thresholds, k) for k in query.pattern_thresholds}
    return query.model_copy(update=update), []
