"""The safe compiler/executor (brief section 6/7). Takes an ALREADY-VALIDATED
`CricketQuery` (callers run `validator.validate_query` first) and either:

  (a) fetches a bounded population via fixed, parameterized SQL against `matches`/
      `innings_state` (match/innings-level searches), or
  (b) calls straight into an existing `analytics` function (`batting_leaderboard`,
      `highest_individual_scores`, `batter_vs_bowlers`, ...) and applies the query's
      conditions to its ALREADY-CORRECT rows, or
  (c) reads cached per-match facts (`patterns.get_match_facts`: Detective matches and
      partnerships, built by `match_intelligence`), or
  (d) for a temporal/state (`Checkpoint`) condition, fetches the ball-by-ball running
      state of every remaining candidate in ONE query (`temporal.py`).

No branch here builds SQL from a `Condition.field`/`value`: every field was checked
against `registry.CONDITION_REGISTRY` by the validator and is read via a hardcoded
getter below, and every value is a bound parameter or a Python-side comparison
(brief section 6: "the compiler controls tables/columns/operators").

Scope semantics (docs/QUERY_ENGINE_SPEC.md "Phase 13: Universal Search"):
  * A match-level search evaluates every condition against ONE innings row; a MATCH
    qualifies when ANY of its innings satisfies ALL conditions (innings 2 preferred
    for display when both do).
  * `team` scopes innings-level conditions to that team's batting innings;
    `opponent_team` to innings batted against that opponent; `innings` to 1/2.
  * `result` is relative to the batting side of the innings being evaluated.
  * A team abbreviation covering only one documented franchise rename (e.g. "RCB":
    Bangalore -> Bengaluru) matches either name for ROW-level searches; aggregate
    searches (career batter/bowler totals) refuse to merge them (Team identity policy).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import duckdb

from ipl_intelligence.analytics.batting import batting_leaderboard, list_batting_innings
from ipl_intelligence.analytics.bowling import bowling_leaderboard, list_bowling_innings
from ipl_intelligence.analytics.filters import AnalyticsFilters
from ipl_intelligence.analytics.matchups import batter_vs_bowlers, bowler_vs_batters, get_matchup, most_frequent_matchups
from ipl_intelligence.analytics.qualification import NO_QUALIFICATION
from ipl_intelligence.query_engine.normalize import normalize_season
from ipl_intelligence.query_engine.resolution import ResolutionStatus, resolve_player, resolve_team, resolve_venue
from ipl_intelligence.search import temporal
from ipl_intelligence.search.model import ComparisonOp, Condition, CricketQuery, SearchResultItem, SearchTarget, SearchWarningCode
from ipl_intelligence.search.validator import ValidationIssue

MAX_RRR_SCAN = 400
"""Bound on how many candidate matches a `required_run_rate` condition may rebuild
over-by-over state for (a batched `build_match_intelligence_batch`, ~6ms/match
measured). Other filters narrow the candidates first; past this the search is rejected
as QUERY_TOO_COMPLEX rather than silently taking long (brief section 32)."""

_FULL_POPULATION = 1_000_000
"""Row cap for the analytics population fetches -- above the real dataset's 18,768
batting innings / 14,700 bowling spells / ~1,000 players (measured), i.e. "every
row". An earlier cap of 5,000 silently truncated innings searches (see
docs/DECISIONS.md "Phase 13: completion fixes")."""

FRANCHISE_RENAMES: tuple[frozenset[str], ...] = (
    frozenset({"Delhi Daredevils", "Delhi Capitals"}),
    frozenset({"Kings XI Punjab", "Punjab Kings"}),
    frozenset({"Royal Challengers Bangalore", "Royal Challengers Bengaluru"}),
    frozenset({"Rising Pune Supergiants", "Rising Pune Supergiant"}),
)
"""Same-franchise renames/spellings, from data/external/team_name_history.csv (the
confirmed "same ownership group" / "same team" rows only -- Deccan Chargers ->
Sunrisers Hyderabad and Gujarat Lions/Titans are explicitly NOT the same entity)."""


@dataclass
class ExecutionResult:
    items: list[SearchResultItem] = field(default_factory=list)
    evidence: dict[str, dict] = field(default_factory=dict)
    """evidence_id -> a plain evidence dict (see `evidence.py`)."""
    errors: list[ValidationIssue] = field(default_factory=list)
    total_count: int = 0
    """Matches before `limit`."""
    resolved: dict[str, str] = field(default_factory=dict)
    """Human-readable resolution of every entity/season filter, e.g.
    {"team": "Royal Challengers Bangalore / Royal Challengers Bengaluru"}."""
    pattern_matches: list = field(default_factory=list)
    """Detective only: the `patterns.PatternMatch` behind each returned item, in order."""


# ---------------------------------------------------------------------------
# Scope resolution
# ---------------------------------------------------------------------------


@dataclass
class Scope:
    team_ids: list[str] | None = None
    opponent_ids: list[str] | None = None
    venue_id: str | None = None
    season: str | None = None
    player_id: str | None = None
    resolved: dict[str, str] = field(default_factory=dict)
    issues: list[ValidationIssue] = field(default_factory=list)


def _resolve_single(kind: str, text: str | None, connection) -> tuple[str | None, str | None, list[ValidationIssue]]:
    if text is None:
        return None, None, []
    resolver = {"player": resolve_player, "venue": resolve_venue}[kind]
    resolution = resolver(text, connection)
    if resolution.status == ResolutionStatus.RESOLVED:
        return resolution.resolved.id, resolution.resolved.display_name, []
    if resolution.status == ResolutionStatus.AMBIGUOUS:
        names = [c.display_name for c in resolution.candidates]
        return None, None, [ValidationIssue(SearchWarningCode.AMBIGUOUS_ENTITY, f"{text!r} is ambiguous ({kind}): {', '.join(names)}")]
    return None, None, [ValidationIssue(SearchWarningCode.AMBIGUOUS_ENTITY, f"No {kind} found matching {text!r}.")]


def _resolve_team(text: str | None, connection, *, allow_rename_group: bool) -> tuple[list[str] | None, str | None, list[ValidationIssue]]:
    if text is None:
        return None, None, []
    resolution = resolve_team(text, connection)
    if resolution.status == ResolutionStatus.RESOLVED:
        return [resolution.resolved.id], resolution.resolved.display_name, []
    if resolution.status == ResolutionStatus.AMBIGUOUS:
        names = {c.display_name for c in resolution.candidates}
        if allow_rename_group and any(names <= group for group in FRANCHISE_RENAMES):
            ordered = sorted(resolution.candidates, key=lambda c: c.display_name)
            return [c.id for c in ordered], " / ".join(c.display_name for c in ordered), []
        extra = " (a career total can't merge a renamed franchise's two names -- pick one)" if not allow_rename_group and any(names <= g for g in FRANCHISE_RENAMES) else ""
        return None, None, [ValidationIssue(SearchWarningCode.AMBIGUOUS_ENTITY, f"{text!r} is ambiguous (team): {', '.join(sorted(names))}{extra}")]
    return None, None, [ValidationIssue(SearchWarningCode.AMBIGUOUS_ENTITY, f"No team found matching {text!r}.")]


def resolve_scope(query: CricketQuery, connection, *, row_level: bool = True) -> Scope:
    scope = Scope()
    scope.team_ids, label, issues = _resolve_team(query.team, connection, allow_rename_group=row_level)
    scope.issues.extend(issues)
    if label:
        scope.resolved["team"] = label
    scope.opponent_ids, label, issues = _resolve_team(query.opponent_team, connection, allow_rename_group=row_level)
    scope.issues.extend(issues)
    if label:
        scope.resolved["opponent"] = label
    scope.venue_id, label, issues = _resolve_single("venue", query.venue, connection)
    scope.issues.extend(issues)
    if label:
        scope.resolved["venue"] = label
    scope.player_id, label, issues = _resolve_single("player", query.player, connection)
    scope.issues.extend(issues)
    if label:
        scope.resolved["player"] = label
    if query.season is not None:
        try:
            scope.season = normalize_season(query.season, connection)
            scope.resolved["season"] = scope.season
        except ValueError as exc:
            scope.issues.append(ValidationIssue(SearchWarningCode.INVALID_QUERY, str(exc)))
    return scope


# ---------------------------------------------------------------------------
# Condition evaluation
# ---------------------------------------------------------------------------


def _compare(value, op: ComparisonOp, target_value, value2=None) -> bool:
    if value is None:
        return False
    if op == ComparisonOp.EQ:
        return value == target_value
    if op == ComparisonOp.NE:
        return value != target_value
    if op == ComparisonOp.GT:
        return value > target_value
    if op == ComparisonOp.GTE:
        return value >= target_value
    if op == ComparisonOp.LT:
        return value < target_value
    if op == ComparisonOp.LTE:
        return value <= target_value
    if op == ComparisonOp.BETWEEN:
        return target_value <= value <= value2
    if op == ComparisonOp.IN:
        return value in target_value
    return False


def _combine(results: list[bool], logic) -> bool:
    if not results:
        return True
    return all(results) if logic.value == "and" else any(results)


def _passes(conditions: list[Condition], getter, logic) -> bool:
    """`getter(condition) -> value_or_None`. `logic` is `model.LogicalOp`."""
    return _combine([_compare(getter(c), c.op, c.value, c.value2) for c in conditions], logic)


def _is_checkpoint(c: Condition) -> bool:
    return c.checkpoint is not None and c.checkpoint.is_set()


# ---------------------------------------------------------------------------
# MATCH / INNINGS / TEAM_INNINGS (and Detective composition)
# ---------------------------------------------------------------------------

_ROW_COLUMNS = (
    "match_id", "innings_number", "runs", "wickets", "target_runs", "target_overs", "batting_team", "batting_team_id",
    "season_raw", "start_date", "venue_id", "winner", "teams", "result_special", "eliminator_winner",
)


def candidate_innings_rows(query: CricketQuery, connection, scope: Scope) -> list[dict]:
    """One row per regular (non-super-over) innings 1/2 of every match passing the
    cheap season/date/venue/team-played/opponent-played filters -- one bulk,
    parameterized query, before any per-innings work."""
    clauses = ["ist.innings_number IN (1, 2)", "NOT ist.is_super_over"]
    params: list = []
    if scope.season is not None:
        clauses.append("m.season_raw = ?")
        params.append(scope.season)
    if query.date_from is not None:
        clauses.append("CAST(m.start_date AS DATE) >= CAST(? AS DATE)")
        params.append(query.date_from)
    if query.date_to is not None:
        clauses.append("CAST(m.start_date AS DATE) <= CAST(? AS DATE)")
        params.append(query.date_to)
    if scope.venue_id is not None:
        clauses.append("m.venue_id = ?")
        params.append(scope.venue_id)
    for ids in (scope.team_ids, scope.opponent_ids):
        if ids:
            clauses.append("EXISTS (SELECT 1 FROM teams tt WHERE tt.raw_name = ANY(m.teams) AND tt.team_id IN (SELECT unnest(?)))")
            params.append(ids)
    sql = f"""
    SELECT ist.match_id, ist.innings_number, ist.rules_total_runs, ist.rules_team_wickets,
           ist.target_runs, ist.target_overs, ist.batting_team, tb.team_id AS batting_team_id,
           m.season_raw, m.start_date, m.venue_id, m.winner, m.teams, m.result_special, m.eliminator_winner
    FROM innings_state ist
    JOIN matches m ON m.match_id = ist.match_id
    LEFT JOIN teams tb ON tb.raw_name = ist.batting_team
    WHERE {" AND ".join(clauses)}
    ORDER BY m.start_date, ist.match_id, ist.innings_number
    """
    rows = [dict(zip(_ROW_COLUMNS, r, strict=True)) for r in connection.execute(sql, params).fetchall()]
    for r in rows:
        if r["target_runs"] is not None:
            r["target_runs"] = int(r["target_runs"])
        r["result"] = _row_result(r)
    return rows


def _row_result(row: dict) -> str:
    """Outcome for this innings' batting side: win | loss | tie | no result."""
    if row["result_special"] == "no result":
        return "no result"
    if row["result_special"] == "tie":
        return "tie"
    if row["winner"] is None:
        return "no result"
    return "win" if row["winner"] == row["batting_team"] else "loss"


def scope_rows(rows: list[dict], query: CricketQuery, scope: Scope) -> list[dict]:
    if scope.team_ids:
        rows = [r for r in rows if r["batting_team_id"] in scope.team_ids]
    if scope.opponent_ids:
        rows = [r for r in rows if r["batting_team_id"] not in scope.opponent_ids]
    if query.innings is not None:
        rows = [r for r in rows if r["innings_number"] == query.innings]
    return rows


def _plain_value(row: dict, c: Condition):
    if c.field in ("target_runs", "runs", "wickets", "result"):
        return row[c.field]
    if c.field == "chase_successful":
        if row["innings_number"] != 2 or row["target_runs"] is None:
            return None
        return row["runs"] >= row["target_runs"]
    return None


def evaluate_innings_rows(rows: list[dict], query: CricketQuery, connection) -> tuple[list[dict], list[ValidationIssue]]:
    """Returns the rows satisfying `query.conditions` under `query.logic`, each with
    `__cond{i}_value` keys holding every checkpoint/rrr condition's measured value.
    Plain conditions are checked first; ball-by-ball state is then fetched in ONE
    query for only the rows still in play."""
    conditions = query.conditions
    if not conditions:
        return rows, []
    is_and = query.logic.value == "and"
    checkpoint_idx = [i for i, c in enumerate(conditions) if _is_checkpoint(c) and c.field != "required_run_rate"]
    rrr_idx = [i for i, c in enumerate(conditions) if c.field == "required_run_rate"]
    plain_idx = [i for i in range(len(conditions)) if i not in checkpoint_idx and i not in rrr_idx]

    outcomes: dict[int, dict[int, bool]] = {}
    in_play = []
    for n, row in enumerate(rows):
        outcomes[n] = {i: _compare(_plain_value(row, conditions[i]), conditions[i].op, conditions[i].value, conditions[i].value2) for i in plain_idx}
        if is_and and not all(outcomes[n].values()):
            continue
        in_play.append(n)

    if checkpoint_idx and in_play:
        states = temporal.innings_ball_states([(rows[n]["match_id"], rows[n]["innings_number"]) for n in in_play], connection)
        still = []
        for n in in_play:
            deliveries = states.get((rows[n]["match_id"], rows[n]["innings_number"]), [])
            for i in checkpoint_idx:
                c = conditions[i]
                value = temporal.evaluate_checkpoint_field(c.field, c.checkpoint, deliveries, target_runs=rows[n]["target_runs"]) if deliveries else None
                rows[n][f"__cond{i}_value"] = value
                outcomes[n][i] = _compare(value, c.op, c.value, c.value2)
            if is_and and not all(outcomes[n].values()):
                continue
            still.append(n)
        in_play = still

    if rrr_idx and in_play:
        match_ids = sorted({rows[n]["match_id"] for n in in_play})
        if len(match_ids) > MAX_RRR_SCAN:
            return [], [ValidationIssue(
                SearchWarningCode.QUERY_TOO_COMPLEX,
                f"A required-run-rate condition would rebuild {len(match_ids)} matches over by over -- narrow it with a season/team/venue "
                f"filter or another condition (limit is {MAX_RRR_SCAN}).",
            )]
        from ipl_intelligence.match_intelligence.match import build_match_intelligence_batch

        mis = build_match_intelligence_batch(match_ids, connection)
        for n in in_play:
            row = rows[n]
            mi = mis.get(row["match_id"])
            over_states = [o for o in mi.over_states if o.innings_number == row["innings_number"]] if mi else []
            for i in rrr_idx:
                c = conditions[i]
                over = (c.checkpoint.at_over if c.checkpoint.at_over is not None else c.checkpoint.after_over) if _is_checkpoint(c) else None
                if over is not None:
                    state = next((o for o in over_states if o.over_number == over), None)
                    value = state.required_run_rate if state else None
                    rows[n][f"__cond{i}_value"] = round(value, 2) if value is not None else None
                    outcomes[n][i] = _compare(value, c.op, c.value, c.value2)
                else:
                    ge = c.op in (ComparisonOp.GT, ComparisonOp.GTE, ComparisonOp.EQ)
                    peak = max((o.required_run_rate for o in over_states if o.required_run_rate is not None), default=None)
                    rows[n][f"__cond{i}_value"] = round(peak, 2) if peak is not None else None
                    outcomes[n][i] = temporal.required_run_rate_ever_reached(over_states, ge, float(c.value))

    passing = []
    for n in (in_play if is_and else range(len(rows))):
        if _combine([outcomes[n].get(i, False) for i in range(len(conditions))], query.logic):
            passing.append(rows[n])
    return passing, []


def _sort_rows(rows: list[dict], query: CricketQuery, default_field: str | None = None, default_desc: bool = True) -> list[dict]:
    field_name = query.sort.field if query.sort is not None else default_field
    if not rows or field_name is None or field_name not in rows[0]:
        return rows
    desc = (query.sort.direction == "desc") if query.sort is not None else default_desc
    present = [r for r in rows if r.get(field_name) is not None]
    missing = [r for r in rows if r.get(field_name) is None]
    return sorted(present, key=lambda r: r[field_name], reverse=desc) + missing


def execute_match_target(query: CricketQuery, connection: duckdb.DuckDBPyConnection) -> ExecutionResult:
    from ipl_intelligence.search.evidence import build_match_condition_evidence, describe_conditions

    result = ExecutionResult()
    scope = resolve_scope(query, connection)
    result.resolved = scope.resolved
    if scope.issues:
        result.errors = scope.issues
        return result

    rows = scope_rows(candidate_innings_rows(query, connection, scope), query, scope)
    passing, issues = evaluate_innings_rows(rows, query, connection)
    if issues:
        result.errors = issues
        return result

    if query.target == SearchTarget.MATCH:
        by_match: dict[str, dict] = {}
        for r in passing:
            current = by_match.get(r["match_id"])
            if current is None or r["innings_number"] == 2:
                by_match[r["match_id"]] = r
        passing = list(by_match.values())

    result.total_count = len(passing)
    for row in _sort_rows(passing, query)[: query.limit]:
        evidence_id, content = build_match_condition_evidence(row, query)
        metrics = [{"field": "runs", "value": row["runs"]}, {"field": "wickets", "value": row["wickets"]}]
        if row["target_runs"] is not None:
            metrics.append({"field": "target_runs", "value": row["target_runs"]})
        chase = f" chasing {row['target_runs']}" if row["target_runs"] is not None else " batting first"
        result.items.append(SearchResultItem(
            entity_id=f"{row['match_id']}:{row['innings_number']}",
            display_label=f"{' vs '.join(row['teams'])} — {row['season_raw']} ({row['start_date']})",
            match_id=row["match_id"], innings_number=row["innings_number"], metrics=metrics,
            evidence_ids=[evidence_id], navigation_target=f"/matches/{row['match_id']}",
            summary=f"{row['batting_team']} {row['runs']}/{row['wickets']}{chase} — {row['result']}",
            why_matched=describe_conditions(query, row), result=row["result"],
        ))
        result.evidence[evidence_id] = content
    return result


def execute_pattern_search(query: CricketQuery, connection: duckdb.DuckDBPyConnection) -> ExecutionResult:
    """Cricket Detective: `patterns.scan_patterns` over the scoped candidate matches,
    then the query's conditions/innings/team scope applied to the innings each pattern
    was found in (close finishes are match-scoped: `team` means "played in")."""
    from ipl_intelligence.search.evidence import build_pattern_evidence, describe_conditions
    from ipl_intelligence.search.patterns import PatternThresholds, PatternType, scan_patterns

    result = ExecutionResult()
    scope = resolve_scope(query, connection)
    result.resolved = scope.resolved
    if scope.issues:
        result.errors = scope.issues
        return result

    pattern = PatternType(query.pattern)
    thresholds = PatternThresholds(**(query.pattern_thresholds or {}))
    all_rows = candidate_innings_rows(query, connection, scope)
    match_ids = list(dict.fromkeys(r["match_id"] for r in all_rows))
    found = scan_patterns(pattern, match_ids, connection, thresholds=thresholds, min_strength=query.min_pattern_strength)

    # Innings-scoped patterns: `team`/`opponent_team` apply to the side the pattern
    # happened to. A close finish is match-scoped: `team` just means "played in it"
    # (already enforced by the SQL filter).
    match_scoped = pattern == PatternType.CLOSE_FINISH
    allowed_rows = all_rows if match_scoped else scope_rows(all_rows, query.model_copy(update={"innings": None}), scope)
    row_by_key = {(r["match_id"], r["innings_number"]): r for r in allowed_rows}
    candidates = [(m, row_by_key[(m.match_id, m.innings_number)]) for m in found if (m.match_id, m.innings_number) in row_by_key]
    if query.innings is not None:
        candidates = [(m, r) for m, r in candidates if m.innings_number == query.innings]

    passing_rows, issues = evaluate_innings_rows([dict(r) for _, r in candidates], query, connection)
    if issues:
        result.errors = issues
        return result
    passing_keys = {(r["match_id"], r["innings_number"]): r for r in passing_rows}
    kept = [(m, passing_keys[(m.match_id, m.innings_number)]) for m, _ in candidates if (m.match_id, m.innings_number) in passing_keys]

    if query.sort is not None and query.sort.field != "pattern_strength":
        order = {id(r): n for n, r in enumerate(_sort_rows([r for _, r in kept], query))}
        kept.sort(key=lambda pair: order[id(pair[1])])
    elif query.sort is not None and query.sort.direction == "asc":
        kept.sort(key=lambda pair: pair[0].strength)

    result.total_count = len(kept)
    for n, (m, row) in enumerate(kept[: query.limit], start=1):
        evidence_id = f"P{n}"
        result.evidence[evidence_id] = build_pattern_evidence(evidence_id, m, row)
        result.items.append(SearchResultItem(
            entity_id=f"{m.match_id}:{m.innings_number}" if m.innings_number is not None else m.match_id,
            display_label=f"{' vs '.join(row['teams'])} — {row['season_raw']} ({row['start_date']})",
            match_id=m.match_id, innings_number=m.innings_number,
            metrics=[{"field": k, "value": v} for k, v in m.metrics.items() if isinstance(v, (int, float)) and not isinstance(v, bool)],
            evidence_ids=[evidence_id], navigation_target=f"/matches/{m.match_id}", pattern_strength=m.strength,
            summary=m.description, why_matched=[*m.why_matched, *describe_conditions(query, row)],
            timeline=[s.model_dump() for s in m.timeline], result=m.result,
        ))
        result.pattern_matches.append(m)
    return result


# ---------------------------------------------------------------------------
# BATTER / BOWLER (career or phase-scoped aggregate search)
# ---------------------------------------------------------------------------


def _getter(row):
    def _get(c: Condition):
        return getattr(row, c.field, None)
    return _get


_VOLUME_FIELDS = frozenset({"runs", "balls_faced", "innings", "matches", "wickets", "legal_balls", "runs_conceded", "hundreds", "fifties"})


def default_rate_qualification(query: CricketQuery):
    """CLAUDE.md rule 12: a career/phase aggregate search on a RATE stat (strike
    rate, economy, average) applies `analytics.qualification.DEFAULT_QUALIFICATIONS`
    -- unless the query already sets its own volume floor (e.g. "at least 50 runs"),
    which is then the caller's explicit sample choice. Returns `None` if no rate stat."""
    from ipl_intelligence.analytics.qualification import DEFAULT_QUALIFICATIONS

    fields = {c.field for c in query.conditions}
    has_volume_floor = any(c.field in _VOLUME_FIELDS and c.op in (ComparisonOp.GT, ComparisonOp.GTE, ComparisonOp.BETWEEN) for c in query.conditions)
    if has_volume_floor:
        return None
    is_bowler = query.target == SearchTarget.BOWLER
    if is_bowler:
        key = "economy" if "economy" in fields else ("bowling_average" if "average" in fields else ("bowling_strike_rate" if "strike_rate" in fields else None))
    else:
        key = "strike_rate" if "strike_rate" in fields else ("batting_average" if "average" in fields else None)
    return DEFAULT_QUALIFICATIONS[key] if key else None


def _meets(row, q) -> bool:
    return all((
        q.min_innings is None or (getattr(row, "innings", None) or 0) >= q.min_innings,
        q.min_balls_faced is None or (getattr(row, "balls_faced", None) or 0) >= q.min_balls_faced,
        q.min_legal_balls_bowled is None or (getattr(row, "legal_balls", None) or 0) >= q.min_legal_balls_bowled,
        q.min_wickets is None or (getattr(row, "wickets", None) or 0) >= q.min_wickets,
    ))


def execute_batter_bowler_target(query: CricketQuery, connection: duckdb.DuckDBPyConnection) -> ExecutionResult:
    from ipl_intelligence.search.evidence import build_aggregate_evidence, describe_conditions

    result = ExecutionResult()
    scope = resolve_scope(query, connection, row_level=False)
    result.resolved = scope.resolved
    if scope.issues:
        result.errors = scope.issues
        return result

    is_bowler = query.target == SearchTarget.BOWLER
    filters = AnalyticsFilters(
        team_id=scope.team_ids[0] if scope.team_ids else None, opponent_team_id=scope.opponent_ids[0] if scope.opponent_ids else None,
        venue_id=scope.venue_id, season=scope.season, phase=query.phase, date_from=query.date_from, date_to=query.date_to,
    )
    rankable = {"wickets", "economy", "average", "strike_rate", "runs_conceded"} if is_bowler else {"runs", "average", "strike_rate", "fours", "sixes", "hundreds", "fifties", "highest_score"}
    rank_metric = query.sort.field if query.sort and query.sort.field in rankable else ("wickets" if is_bowler else "runs")
    ascending = query.sort.direction == "asc" if query.sort else False

    leaderboard = bowling_leaderboard if is_bowler else batting_leaderboard
    population = leaderboard(rank_metric, filters=filters, qualification=NO_QUALIFICATION, ascending=ascending, limit=_FULL_POPULATION, connection=connection)

    matched = [row for row in population if _passes(query.conditions, _getter(row), query.logic)]
    if query.min_sample_size is not None:
        sample_field = "legal_balls" if is_bowler else "balls_faced"
        matched = [row for row in matched if getattr(row, sample_field, 0) >= query.min_sample_size]
        result.resolved["minimum sample"] = f"{sample_field.replace('_', ' ')} >= {query.min_sample_size}"
    else:
        qualification = default_rate_qualification(query)
        if qualification is not None:
            matched = [row for row in matched if _meets(row, qualification)]
            result.resolved["minimum sample"] = f"{qualification.describe()} (default qualification for rate stats -- set min_sample_size to override)"

    if query.sort is not None and query.sort.field not in rankable:
        present = [r for r in matched if getattr(r, query.sort.field, None) is not None]
        missing = [r for r in matched if getattr(r, query.sort.field, None) is None]
        matched = sorted(present, key=lambda r: getattr(r, query.sort.field), reverse=(query.sort.direction == "desc")) + missing

    result.total_count = len(matched)
    for row in matched[: query.limit]:
        row_dict = row.model_dump(mode="json")
        evidence_id, content = build_aggregate_evidence(row_dict, query, row.display_name)
        metrics = [{"field": c.field, "value": getattr(row, c.field)} for c in query.conditions if getattr(row, c.field, None) is not None]
        sample = f"{row.legal_balls} balls bowled, {row.wickets} wickets" if is_bowler else f"{row.runs} runs off {row.balls_faced} balls, {row.innings} innings"
        result.items.append(SearchResultItem(
            entity_id=row.player_id, display_label=row.display_name, metrics=metrics, evidence_ids=[evidence_id],
            navigation_target=f"/players/{row.player_id}", summary=sample, why_matched=describe_conditions(query, row_dict),
        ))
        result.evidence[evidence_id] = content
    return result


# ---------------------------------------------------------------------------
# PLAYER_INNINGS (one batting or bowling performance in one innings)
# ---------------------------------------------------------------------------


def execute_player_innings_target(query: CricketQuery, connection: duckdb.DuckDBPyConnection) -> ExecutionResult:
    from ipl_intelligence.analytics.matches import best_bowling_figures, highest_individual_scores
    from ipl_intelligence.search.evidence import build_player_innings_evidence, describe_conditions

    result = ExecutionResult()
    scope = resolve_scope(query, connection)
    result.resolved = scope.resolved
    if scope.issues:
        result.errors = scope.issues
        return result

    is_bowling = query.role == "bowling"
    filters = AnalyticsFilters(
        player_id=scope.player_id, venue_id=scope.venue_id, season=scope.season, phase=query.phase,
        date_from=query.date_from, date_to=query.date_to,
    )
    if scope.player_id is not None:
        population = list_bowling_innings(filters, connection=connection) if is_bowling else list_batting_innings(filters, connection=connection)
    elif is_bowling:
        population = best_bowling_figures(filters=filters, limit=_FULL_POPULATION, connection=connection)
    else:
        population = highest_individual_scores(filters=filters, limit=_FULL_POPULATION, connection=connection)
    if scope.team_ids:
        population = [r for r in population if r.team_id in scope.team_ids]
    if scope.opponent_ids:
        population = [r for r in population if r.opponent_team_id in scope.opponent_ids]

    checkpoint_conditions = [c for c in query.conditions if _is_checkpoint(c)]
    plain_conditions = [c for c in query.conditions if not _is_checkpoint(c)]
    is_and = query.logic.value == "and"
    stage = [row for row in population if _passes(plain_conditions, _getter(row), query.logic)] if (is_and or not checkpoint_conditions) else list(population)

    matched: list[tuple] = []
    if checkpoint_conditions:
        series_by_key = temporal.batter_progressions([(r.match_id, r.innings_number, r.player_id) for r in stage], connection)
        for row in stage:
            series = series_by_key.get((row.match_id, row.innings_number, row.player_id), [])
            values = {}
            results = []
            for idx, c in enumerate(query.conditions):
                if _is_checkpoint(c):
                    value = temporal.evaluate_checkpoint_field(c.field, c.checkpoint, [], batter_series=series)
                    values[f"__cond{idx}_value"] = round(value, 2) if isinstance(value, float) else value
                    results.append(_compare(value, c.op, c.value, c.value2))
                else:
                    results.append(_compare(getattr(row, c.field, None), c.op, c.value, c.value2))
            if _combine(results, query.logic):
                matched.append((row, values))
    else:
        matched = [(row, {}) for row in stage]

    if query.sort is not None:
        present = [p for p in matched if getattr(p[0], query.sort.field, None) is not None]
        missing = [p for p in matched if getattr(p[0], query.sort.field, None) is None]
        matched = sorted(present, key=lambda p: getattr(p[0], query.sort.field), reverse=(query.sort.direction == "desc")) + missing

    result.total_count = len(matched)
    for row, checkpoint_values in matched[: query.limit]:
        row_dict = {**row.model_dump(mode="json"), **checkpoint_values}
        evidence_id, content = build_player_innings_evidence(row_dict, query, checkpoint_values)
        metrics = [
            {"field": c.field, "value": row_dict.get(f"__cond{idx}_value") if _is_checkpoint(c) else getattr(row, c.field, None)}
            for idx, c in enumerate(query.conditions)
        ]
        if is_bowling:
            summary = f"{row.display_name}: {row.figures_display} ({row.overs_display} overs)"
        else:
            summary = f"{row.display_name}: {row.runs}{'' if getattr(row, 'is_out', True) else '*'} off {row.balls_faced} balls"
        result.items.append(SearchResultItem(
            entity_id=f"{row.match_id}:{row.innings_number}:{row.player_id}", display_label=f"{row.display_name} — {row.season_raw} ({row.start_date})",
            match_id=row.match_id, innings_number=row.innings_number, metrics=[m for m in metrics if m["value"] is not None],
            evidence_ids=[evidence_id], navigation_target=f"/matches/{row.match_id}", summary=summary,
            why_matched=describe_conditions(query, row_dict),
        ))
        result.evidence[evidence_id] = content
    return result


# ---------------------------------------------------------------------------
# MATCHUP
# ---------------------------------------------------------------------------


def execute_matchup_target(query: CricketQuery, connection: duckdb.DuckDBPyConnection) -> ExecutionResult:
    from ipl_intelligence.search.evidence import build_aggregate_evidence, describe_conditions

    result = ExecutionResult()
    batter_id, batter_label, issues = _resolve_single("player", query.batter or query.player, connection)
    result.errors.extend(issues)
    bowler_id, bowler_label, issues = _resolve_single("player", query.bowler, connection)
    result.errors.extend(issues)
    season = None
    if query.season is not None:
        try:
            season = normalize_season(query.season, connection)
        except ValueError as exc:
            result.errors.append(ValidationIssue(SearchWarningCode.INVALID_QUERY, str(exc)))
    if result.errors:
        return result
    result.resolved = {k: v for k, v in (("batter", batter_label), ("bowler", bowler_label), ("season", season)) if v}

    filters = AnalyticsFilters(season=season, phase=query.phase, date_from=query.date_from, date_to=query.date_to)
    sort_metric = query.sort.field if query.sort and query.sort.field in ("runs", "balls", "dismissals", "strike_rate") else "balls"
    ascending = query.sort.direction == "asc" if query.sort else False

    if batter_id and bowler_id:
        population = [get_matchup(batter_id, bowler_id, filters=filters, connection=connection)]
    elif batter_id:
        population = batter_vs_bowlers(batter_id, filters=filters, qualification=NO_QUALIFICATION, metric=sort_metric, ascending=ascending, limit=_FULL_POPULATION, connection=connection)
    elif bowler_id:
        population = bowler_vs_batters(bowler_id, filters=filters, qualification=NO_QUALIFICATION, metric=sort_metric, ascending=ascending, limit=_FULL_POPULATION, connection=connection)
    else:
        population = most_frequent_matchups(filters=filters, qualification=NO_QUALIFICATION, limit=_FULL_POPULATION, connection=connection)

    matched = [row for row in population if _passes(query.conditions, _getter(row), query.logic)]
    if query.min_sample_size is not None:
        matched = [row for row in matched if row.balls >= query.min_sample_size]
    if query.sort is not None:
        present = [r for r in matched if getattr(r, query.sort.field, None) is not None]
        missing = [r for r in matched if getattr(r, query.sort.field, None) is None]
        matched = sorted(present, key=lambda r: getattr(r, query.sort.field), reverse=(query.sort.direction == "desc")) + missing

    result.total_count = len(matched)
    for row in matched[: query.limit]:
        label = f"{row.bowler_display_name} vs {row.batter_display_name}"
        row_dict = row.model_dump(mode="json")
        evidence_id, content = build_aggregate_evidence(row_dict, query, label)
        metrics = [{"field": c.field, "value": getattr(row, c.field)} for c in query.conditions if getattr(row, c.field, None) is not None]
        result.items.append(SearchResultItem(
            entity_id=f"{row.batter_id}:{row.bowler_id}", display_label=label, metrics=metrics, evidence_ids=[evidence_id],
            summary=f"{row.batter_display_name}: {row.runs} runs off {row.balls} balls, dismissed {row.dismissals} time(s)",
            why_matched=describe_conditions(query, row_dict),
        ))
        result.evidence[evidence_id] = content
    return result


# ---------------------------------------------------------------------------
# PARTNERSHIP
# ---------------------------------------------------------------------------


def execute_partnership_target(query: CricketQuery, connection: duckdb.DuckDBPyConnection) -> ExecutionResult:
    """Reads partnerships from the cached per-match facts (`patterns.get_match_facts`
    -- the same `match_intelligence.partnerships.reconstruct_partnerships` output,
    built once per match), so a whole-dataset partnership search is interactive."""
    from ipl_intelligence.search.evidence import build_partnership_evidence, describe_conditions
    from ipl_intelligence.search.patterns import get_match_facts

    result = ExecutionResult()
    scope = resolve_scope(query, connection)
    result.resolved = scope.resolved
    if scope.issues:
        result.errors = scope.issues
        return result

    all_rows = candidate_innings_rows(query, connection, scope)
    allowed = {(r["match_id"], r["innings_number"]): r for r in scope_rows(all_rows, query, scope)}
    match_ids = list(dict.fromkeys(r["match_id"] for r in all_rows))
    facts = get_match_facts(match_ids, connection)

    found = []
    for match_id in match_ids:
        for p in facts[match_id].partnerships if match_id in facts else []:
            row = allowed.get((match_id, p.innings_number))
            if scope.player_id is not None and scope.player_id not in (p.batter_a_id, p.batter_b_id):
                continue
            if row is not None and _passes(query.conditions, _getter(p), query.logic):
                found.append((p, row))

    if query.sort is not None:
        found.sort(key=lambda pair: getattr(pair[0], query.sort.field, 0), reverse=(query.sort.direction == "desc"))
    else:
        found.sort(key=lambda pair: pair[0].runs, reverse=True)

    result.total_count = len(found)
    for p, row in found[: query.limit]:
        evidence_id, content = build_partnership_evidence(p.match_id, p, query)
        p_dict = {"runs": p.runs, "legal_balls": p.legal_balls}
        result.items.append(SearchResultItem(
            entity_id=f"{p.match_id}:{p.innings_number}:{p.partnership_index}",
            display_label=f"{p.batter_a_display_name} & {p.batter_b_display_name} — {row['season_raw']} ({row['start_date']})",
            match_id=p.match_id, innings_number=p.innings_number,
            metrics=[{"field": "runs", "value": p.runs}, {"field": "legal_balls", "value": p.legal_balls}],
            evidence_ids=[evidence_id], navigation_target=f"/matches/{p.match_id}",
            summary=f"{row['batting_team']}: {p.runs} runs ({p.legal_balls} balls), {p.start_score} → {p.end_score}, overs {p.start_over}-{p.end_over}",
            why_matched=describe_conditions(query, p_dict), result=row["result"],
        ))
        result.evidence[evidence_id] = content
    return result


# ---------------------------------------------------------------------------
# Top-level dispatch
# ---------------------------------------------------------------------------

_DISPATCH = {
    SearchTarget.MATCH: execute_match_target,
    SearchTarget.INNINGS: execute_match_target,
    SearchTarget.TEAM_INNINGS: execute_match_target,
    SearchTarget.BATTER: execute_batter_bowler_target,
    SearchTarget.BOWLER: execute_batter_bowler_target,
    SearchTarget.PLAYER_INNINGS: execute_player_innings_target,
    SearchTarget.MATCHUP: execute_matchup_target,
    SearchTarget.PARTNERSHIP: execute_partnership_target,
}


def execute(query: CricketQuery, connection: duckdb.DuckDBPyConnection) -> ExecutionResult:
    """The one entry point every caller (`service.py`) uses. `query` MUST already be
    validated."""
    from ipl_intelligence.search import evidence

    evidence.reset_ids()
    if query.pattern is not None:
        return execute_pattern_search(query, connection)
    return _DISPATCH[query.target](query, connection)
