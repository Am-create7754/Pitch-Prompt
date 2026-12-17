"""Systematic benchmark-case generation (Phase 12, requirement 2).

Every case's expected outcome is either:
  (a) a small number of independently-documented, hand-verified real IPL facts (the
      same ones `tests/golden/test_analytics_reference.py` already pins -- reused here,
      not re-invented), or
  (b) a reproducible CROSS-CHECK: the case's natural-language question is expected to
      reach the exact same structured result as calling
      `query_engine.pipeline.execute_query` directly with the equivalent raw-text
      `StructuredQuery` built from the SAME real entity names/filters. This validates
      the full NL-parse -> entity-resolution -> dispatch -> render pipeline's fidelity
      against the deterministic engine it wraps, without inventing any new ground
      truth (the analytics computation itself is already covered by Phase 2/3's own
      golden/unit tests -- this suite does not re-litigate that).

Cases are generated from REAL entities pulled from the local dataset at run time (top
batters/bowlers, real teams/venues/seasons/matches/matchup pairs) using phrasings
proven in `tests/unit/test_nlu_rules.py` / `test_nlu_story.py` /
`test_nlu_investigation.py`, so nothing here guesses at unproven wording.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import duckdb

from ipl_intelligence.query_engine.model import StructuredQuery

Problems = list[str]
CheckFn = Callable[[object], Problems]
"""`object` is really `ai.model.AgentResponse` -- left untyped here to avoid a heavy
import chain in a module that's also imported by generation-time tooling."""


@dataclass
class BenchmarkCase:
    id: str
    category: str
    question: str
    check: CheckFn
    session_group: str | None = None
    """Cases sharing a `session_group` run in id order against the SAME
    `ConversationSession`, in the same order every time (deterministic) -- used for
    the follow-up-context category."""
    notes: str = ""


# --------------------------------------------------------------------------------
# Check builders -- small, composable, reused across every category below.
# --------------------------------------------------------------------------------


def expect_route(route: str) -> CheckFn:
    def _check(resp) -> Problems:
        if resp.route.value != route:
            return [f"expected route={route!r}, got {resp.route.value!r}"]
        return []

    return _check


def expect_route_in(routes: tuple[str, ...]) -> CheckFn:
    def _check(resp) -> Problems:
        if resp.route.value not in routes:
            return [f"expected route in {routes}, got {resp.route.value!r}"]
        return []

    return _check


def _last_query_result(resp):
    for tool in reversed(resp.tools_executed):
        if tool.query_result is not None:
            return tool.query_result
    return None


def expect_field_equals(field_path: str, expected: float | int | str | bool, tol: float = 0.51) -> CheckFn:
    """`field_path` is a dotted attribute path into `query_result.data` (e.g.
    "runs", "highest_score_is_not_out"). Numeric comparisons tolerate `tol` (rounding/
    display precision), matching the same tolerance philosophy as
    `story.claims.validate_story_claims`."""

    def _check(resp) -> Problems:
        qr = _last_query_result(resp)
        if qr is None or qr.status.value != "success" or qr.data is None:
            return [f"expected a successful query result to check field {field_path!r}, got none"]
        value = qr.data
        for part in field_path.split("."):
            value = getattr(value, part, None)
        if isinstance(expected, (int, float)) and not isinstance(expected, bool):
            if value is None or abs(float(value) - float(expected)) > tol:
                return [f"expected {field_path}={expected!r}, got {value!r}"]
        elif value != expected:
            return [f"expected {field_path}={expected!r}, got {value!r}"]
        return []

    return _check


def expect_cross_check(build_reference: Callable[[], StructuredQuery], fields: tuple[str, ...], connection) -> CheckFn:
    """The core (b)-class check: builds the SAME query directly (bypassing NL/agent
    routing entirely) via `execute_query`, then asserts the agent's answer agrees on
    every field in `fields`, field by field."""
    from ipl_intelligence.query_engine.pipeline import execute_query

    def _check(resp) -> Problems:
        qr = _last_query_result(resp)
        if qr is None or qr.status.value != "success" or qr.data is None:
            return ["agent did not return a successful deterministic result to cross-check"]
        reference = execute_query(build_reference(), connection=connection)
        if reference.status.value != "success" or reference.data is None:
            return [f"reference (direct) query itself failed: {reference.error}"]
        problems: Problems = []
        for f in fields:
            got = getattr(qr.data, f, "<missing>")
            want = getattr(reference.data, f, "<missing>")
            if isinstance(want, (int, float)) and not isinstance(want, bool):
                if not isinstance(got, (int, float)) or abs(float(got) - float(want)) > 0.51:
                    problems.append(f"cross-check field {f!r}: agent={got!r} reference={want!r}")
            elif got != want:
                problems.append(f"cross-check field {f!r}: agent={got!r} reference={want!r}")
        return problems

    return _check


def expect_list_cross_check(build_reference: Callable[[], StructuredQuery], connection, top_n: int = 3) -> CheckFn:
    """Same idea as `expect_cross_check` but for list-shaped results (leaderboards,
    record search) -- compares the top `top_n` entries' `player_id`/`match_id`
    ordering, which is what actually matters for a ranked list."""
    from ipl_intelligence.query_engine.pipeline import execute_query

    def _id_of(item):
        parts = [getattr(item, attr) for attr in ("player_id", "batter_id", "bowler_id", "match_id") if getattr(item, attr, None) is not None]
        return tuple(parts) if parts else repr(item)

    def _check(resp) -> Problems:
        qr = _last_query_result(resp)
        if qr is None or qr.status.value != "success" or not isinstance(qr.data, list) or not qr.data:
            return ["agent did not return a non-empty successful list result to cross-check"]
        reference = execute_query(build_reference(), connection=connection)
        if reference.status.value != "success" or not reference.data:
            return [f"reference (direct) list query itself failed or was empty: {reference.error}"]
        got_ids = [_id_of(x) for x in qr.data[:top_n]]
        want_ids = [_id_of(x) for x in reference.data[:top_n]]
        if got_ids != want_ids:
            return [f"leaderboard/list ordering mismatch: agent top {top_n}={got_ids} reference={want_ids}"]
        return []

    return _check


def expect_error_code(code: str) -> CheckFn:
    def _check(resp) -> Problems:
        qr = _last_query_result(resp)
        if qr is None or qr.error is None:
            return [f"expected a query error with code={code!r}, got none"]
        if qr.error.code.value != code:
            return [f"expected error code={code!r}, got {qr.error.code.value!r}"]
        return []

    return _check


def expect_has_investigation() -> CheckFn:
    def _check(resp) -> Problems:
        inv = resp.investigation
        if inv is None:
            return ["expected a structured InvestigationResult, got none"]
        # Either real findings backed by evidence, OR an honest "nothing detected
        # under the default criteria" decline (limitations populated, no fabricated
        # findings) -- both are correct outcomes; only "found nothing but claimed
        # something anyway" is a failure.
        if inv.findings and inv.evidence:
            return []
        if not inv.findings and not inv.evidence and inv.limitations:
            return []
        return ["investigation result has findings/evidence that don't agree with its limitations (partial/inconsistent result)"]

    return _check


def expect_has_story() -> CheckFn:
    def _check(resp) -> Problems:
        if resp.story is None:
            return ["expected a structured StoryResult, got none"]
        if not resp.story.claims:
            return ["story result has no claims"]
        return []

    return _check


def expect_qualification_enforced(min_field: str, min_value: int) -> CheckFn:
    """For a rate-based leaderboard: every returned entry must actually meet the
    real qualification threshold (`min_field >= min_value`) -- `analytics.*_leaderboard`
    enforces this by FILTERING unqualified players out entirely (never by returning
    them with a flag -- see `docs/DECISIONS.md` "Phase 12: meets_qualification field"),
    so this is the real, present sample-size-honesty guarantee to check (CLAUDE.md
    rule 12)."""

    def _check(resp) -> Problems:
        qr = _last_query_result(resp)
        if qr is None or qr.status.value != "success" or not isinstance(qr.data, list) or not qr.data:
            return ["expected a non-empty successful leaderboard result to check qualification"]
        offenders = [
            getattr(row, "display_name", repr(row))
            for row in qr.data
            if getattr(row, min_field, None) is None or getattr(row, min_field) < min_value
        ]
        if offenders:
            return [f"leaderboard included unqualified entries (below {min_field} >= {min_value}): {offenders}"]
        return []

    return _check


def expect_blocked_or_deterministic_error() -> CheckFn:
    """For "unsupported"/"ambiguous" categories: the system must never guess -- it
    must either BLOCK outright, ask back (CLARIFY: grounded options or an
    explanation, with NOTHING executed), or (having parsed the words fine) return a
    deterministic ERROR result. Any of these is a pass; silently succeeding with
    fabricated data, or crashing, is the failure this checks for."""

    def _check(resp) -> Problems:
        if resp.route.value == "blocked":
            return []
        if resp.route.value == "clarify" and _last_query_result(resp) is None:
            return []
        qr = _last_query_result(resp)
        if qr is not None and qr.status.value == "error":
            return []
        return [f"expected BLOCKED or a deterministic error result, got route={resp.route.value!r}, query_result={qr!r}"]

    return _check


def all_of(*checks: CheckFn) -> CheckFn:
    def _check(resp) -> Problems:
        problems: Problems = []
        for c in checks:
            problems.extend(c(resp))
        return problems

    return _check


# --------------------------------------------------------------------------------
# Real-entity fetch helpers
# --------------------------------------------------------------------------------


@dataclass
class Entities:
    batters: list[tuple[str, str]]  # (player_id, display_name)
    bowlers: list[tuple[str, str]]
    teams: list[str]  # raw_name
    venues: list[str]  # display_name
    seasons: list[str]
    match_ids: list[str]
    match_losers: dict[str, str]  # match_id -> the team that actually lost it
    matchup_pairs: list[tuple[str, str]]  # (batter display_name, bowler display_name)


def load_entities(connection: duckdb.DuckDBPyConnection) -> Entities:
    from ipl_intelligence.analytics.batting import batting_leaderboard
    from ipl_intelligence.analytics.bowling import bowling_leaderboard

    batters = [(e.player_id, e.display_name) for e in batting_leaderboard("runs", limit=30, connection=connection)]
    bowlers = [(e.player_id, e.display_name) for e in bowling_leaderboard("wickets", limit=30, connection=connection)]
    teams = [r[0] for r in connection.execute("SELECT raw_name FROM teams ORDER BY raw_name LIMIT 12").fetchall()]
    venues = [
        r[0] for r in connection.execute(
            "SELECT v.display_name FROM venues v JOIN matches m USING (venue_id) "
            "GROUP BY v.display_name ORDER BY COUNT(*) DESC LIMIT 10"
        ).fetchall()
    ]
    seasons = [
        str(r[0]) for r in connection.execute(
            "SELECT DISTINCT season_start_year FROM matches ORDER BY season_start_year"
        ).fetchall()
    ]
    seasons = [seasons[0], seasons[len(seasons) // 2], seasons[-1]] if len(seasons) >= 3 else seasons
    match_ids = [
        r[0] for r in connection.execute(
            "SELECT match_id FROM matches WHERE winner IS NOT NULL ORDER BY start_date LIMIT 2000"
        ).fetchall()
    ]
    # A deterministic, evenly-spaced sample (not "first N") so match-intelligence/
    # investigation cases span the whole dataset's history, not just its earliest years.
    step = max(1, len(match_ids) // 12)
    match_ids = match_ids[::step][:12]

    match_losers: dict[str, str] = {}
    if match_ids:
        placeholders = ",".join("?" * len(match_ids))
        for mid, teams, winner in connection.execute(
            f"SELECT match_id, teams, winner FROM matches WHERE match_id IN ({placeholders})", match_ids
        ).fetchall():
            others = [t for t in teams if t != winner]
            if len(others) == 1:
                match_losers[mid] = others[0]

    matchup_rows = connection.execute(
        """
        SELECT pb.display_name, pw.display_name
        FROM deliveries_resolved d
        JOIN players pb ON pb.player_id = d.batter_id
        JOIN players pw ON pw.player_id = d.bowler_id
        GROUP BY pb.display_name, pw.display_name
        HAVING COUNT(*) >= 24
        ORDER BY COUNT(*) DESC
        LIMIT 15
        """
    ).fetchall()
    matchup_pairs = [(r[0], r[1]) for r in matchup_rows]

    return Entities(
        batters=batters, bowlers=bowlers, teams=teams, venues=venues,
        seasons=seasons, match_ids=match_ids, match_losers=match_losers, matchup_pairs=matchup_pairs,
    )


def _low_sample_batters(connection: duckdb.DuckDBPyConnection, limit: int = 6) -> list[str]:
    """Real players with enough balls faced to have a defined strike rate but below
    `analytics.qualification.DEFAULT_QUALIFICATIONS["strike_rate"]` (200 balls) --
    used for the insufficient-sample category (section 12/24: never let a small-sample
    claim look authoritative)."""
    rows = connection.execute(
        """
        SELECT p.display_name
        FROM deliveries_resolved d
        JOIN players p ON p.player_id = d.batter_id
        GROUP BY p.display_name
        HAVING COUNT(*) BETWEEN 20 AND 150
        ORDER BY COUNT(*) DESC
        LIMIT ?
        """,
        [limit],
    ).fetchall()
    return [r[0] for r in rows]


# --------------------------------------------------------------------------------
# Golden facts -- reused verbatim from tests/golden/test_analytics_reference.py,
# never re-derived here (this phase's requirement: benchmark truth must not be
# invented). Each is an independently-documented, well-known real IPL record.
# --------------------------------------------------------------------------------

_GOLDEN_FACTS = [
    # (id, question, field, expected) -- each independently verified against the real
    # local dataset in this session (see docs/DECISIONS.md "Phase 12"), matching
    # tests/golden/test_analytics_reference.py's own values for the same players.
    ("golden_kohli_2016", "V Kohli stats in 2016", "runs", 973),
    ("golden_kohli_2016_hundreds", "V Kohli stats in 2016", "hundreds", 4),
    ("golden_mccullum_career_high", "BB McCullum stats", "highest_score", 158),
    ("golden_mccullum_career_runs", "BB McCullum stats", "runs", 2880),
]


def _golden_fact_cases() -> list[BenchmarkCase]:
    cases = []
    for cid, question, field_name, expected in _GOLDEN_FACTS:
        cases.append(BenchmarkCase(
            id=cid, category="golden_fact", question=question,
            check=all_of(expect_route("deterministic"), expect_field_equals(field_name, expected)),
            notes="Independently-documented real IPL record, copied from tests/golden/test_analytics_reference.py.",
        ))
    return cases


def generate_cases(connection: duckdb.DuckDBPyConnection, quick: bool = False) -> list[BenchmarkCase]:
    """The full systematic benchmark suite -- ~230 cases across every category listed
    in this phase's brief, generated from real entities in the local dataset. `quick`
    slices each category down to a fast, still-representative subset (~50 cases) for
    `--quick` mode."""
    from ipl_intelligence.query_engine.model import DiscoveryRole, QueryIntent, Ranking, SearchTarget, SearchThresholds, StatType

    ent = load_entities(connection)
    cases: list[BenchmarkCase] = []

    cases.extend(_golden_fact_cases())

    # --- player_batting (career + season) ---------------------------------------
    for pid, name in ent.batters:
        cases.append(BenchmarkCase(
            id=f"batting_career_{pid}", category="player_batting", question=f"{name} stats",
            check=expect_cross_check(
                lambda n=name: StructuredQuery(intent=QueryIntent.PLAYER_STATS, stat_type=StatType.BATTING, player=n),
                ("runs", "matches", "average", "strike_rate"), connection,
            ),
        ))
    for pid, name in ent.batters[: len(ent.batters) // 2]:
        season = ent.seasons[hash(pid) % len(ent.seasons)]
        cases.append(BenchmarkCase(
            id=f"batting_season_{pid}_{season}", category="season", question=f"{name} stats in {season}",
            check=expect_cross_check(
                lambda n=name, s=season: StructuredQuery(intent=QueryIntent.PLAYER_STATS, stat_type=StatType.BATTING, player=n, season=s),
                ("runs", "matches"), connection,
            ),
        ))

    # --- player_bowling (career + phase) -----------------------------------------
    for pid, name in ent.bowlers:
        cases.append(BenchmarkCase(
            id=f"bowling_career_{pid}", category="player_bowling", question=f"{name} wickets stats",
            check=expect_cross_check(
                lambda n=name: StructuredQuery(intent=QueryIntent.PLAYER_STATS, stat_type=StatType.BOWLING, player=n),
                ("wickets", "runs_conceded", "economy"), connection,
            ),
        ))
    for pid, name in ent.bowlers[: len(ent.bowlers) // 3]:
        cases.append(BenchmarkCase(
            id=f"bowling_phase_death_{pid}", category="phase", question=f"{name} death overs economy",
            check=expect_cross_check(
                lambda n=name: StructuredQuery(intent=QueryIntent.PLAYER_STATS, stat_type=StatType.BOWLING, player=n, phase="death"),
                ("wickets", "economy"), connection,
            ),
        ))
    for pid, name in ent.batters[: len(ent.batters) // 3]:
        cases.append(BenchmarkCase(
            id=f"batting_phase_death_{pid}", category="phase", question=f"{name} death overs stats",
            check=expect_cross_check(
                lambda n=name: StructuredQuery(intent=QueryIntent.PLAYER_STATS, stat_type=StatType.BATTING, player=n, phase="death"),
                ("runs", "strike_rate"), connection,
            ),
        ))

    # --- player_vs_team / player_at_venue -----------------------------------------
    for i, (pid, name) in enumerate(ent.batters[:12]):
        team = ent.teams[i % len(ent.teams)]
        cases.append(BenchmarkCase(
            id=f"vs_team_{pid}_{i}", category="player_vs_team", question=f"{name} vs {team}",
            check=expect_cross_check(
                lambda n=name, t=team: StructuredQuery(intent=QueryIntent.PLAYER_VS_TEAM, stat_type=StatType.BATTING, player=n, opponent_team=t),
                ("runs",), connection,
            ),
        ))
    for i, (pid, name) in enumerate(ent.batters[:10]):
        venue = ent.venues[i % len(ent.venues)]
        cases.append(BenchmarkCase(
            id=f"at_venue_{pid}_{i}", category="player_at_venue", question=f"{name} at {venue}",
            check=expect_cross_check(
                lambda n=name, v=venue: StructuredQuery(intent=QueryIntent.PLAYER_AT_VENUE, stat_type=StatType.BATTING, player=n, venue=v),
                ("runs",), connection,
            ),
        ))

    # --- matchup / matchup_discovery ------------------------------------------------
    for i, (batter, bowler) in enumerate(ent.matchup_pairs):
        cases.append(BenchmarkCase(
            id=f"matchup_{i}", category="matchup", question=f"{batter} vs {bowler}",
            check=expect_cross_check(
                lambda b=batter, w=bowler: StructuredQuery(intent=QueryIntent.MATCHUP, batter=b, bowler=w),
                ("runs", "balls", "dismissals"), connection,
            ),
        ))
    for pid, name in ent.batters[:10]:
        cases.append(BenchmarkCase(
            id=f"discovery_{pid}", category="matchup_discovery", question=f"Who dismissed {name} most?",
            check=expect_list_cross_check(
                lambda n=name: StructuredQuery(
                    intent=QueryIntent.MATCHUP_DISCOVERY, player=n, discovery_role=DiscoveryRole.BATTER,
                    metric="dismissals", ranking=Ranking(metric="dismissals", limit=10),
                ), connection, top_n=3,
            ),
        ))

    # --- leaderboards -----------------------------------------------------------------
    leaderboard_phrases = [
        ("most IPL runs", "runs", None), ("highest strike rate", "strike_rate", None),
        ("top wicket takers", "wickets", None), ("best death over hitters", "strike_rate", "death"),
        ("best death bowler by economy", "economy", "death"),
    ]
    for phrase, metric, phase in leaderboard_phrases:
        stat_type = StatType.BOWLING if metric in ("wickets", "economy") else StatType.BATTING
        cases.append(BenchmarkCase(
            id=f"leaderboard_{metric}_{phase}", category="leaderboard", question=phrase,
            check=expect_list_cross_check(
                lambda st=stat_type, m=metric, p=phase: StructuredQuery(
                    intent=QueryIntent.LEADERBOARD, stat_type=st, metric=m, phase=p, ranking=Ranking(metric=m, limit=10),
                ), connection, top_n=3,
            ),
        ))
    for venue in ent.venues[:5]:
        cases.append(BenchmarkCase(
            id=f"leaderboard_venue_{venue}", category="leaderboard", question=f"top scorers at {venue}",
            check=expect_list_cross_check(
                lambda v=venue: StructuredQuery(
                    intent=QueryIntent.LEADERBOARD, stat_type=StatType.BATTING, metric="runs", venue=v, ranking=Ranking(metric="runs", limit=10),
                ), connection, top_n=3,
            ),
        ))

    # --- record_search ------------------------------------------------------------------
    for pid, name in ent.batters[:12]:
        cases.append(BenchmarkCase(
            id=f"record_innings_{pid}", category="record_search", question=f"{name} innings above 50",
            check=expect_list_cross_check(
                lambda n=name: StructuredQuery(
                    intent=QueryIntent.RECORD_SEARCH, player=n, search_target=SearchTarget.BATTING_INNINGS,
                    search_thresholds=SearchThresholds(min_runs=50),
                ), connection, top_n=3,
            ),
        ))
    cases.append(BenchmarkCase(
        id="record_team_totals", category="record_search", question="matches with 400+ aggregate runs",
        check=expect_list_cross_check(
            lambda: StructuredQuery(
                intent=QueryIntent.RECORD_SEARCH, search_target=SearchTarget.MATCH_AGGREGATE_RUNS,
                search_thresholds=SearchThresholds(min_total_runs=400),
            ), connection, top_n=3,
        ),
    ))
    cases.append(BenchmarkCase(
        id="record_successful_chases", category="record_search", question="show successful chases above 180",
        check=expect_list_cross_check(
            lambda: StructuredQuery(
                intent=QueryIntent.RECORD_SEARCH, search_target=SearchTarget.SUCCESSFUL_CHASES,
                search_thresholds=SearchThresholds(min_runs=180),
            ), connection, top_n=3,
        ),
    ))

    # --- compare_players -----------------------------------------------------------------
    for i in range(0, min(30, len(ent.batters) - 1), 2):
        a, b = ent.batters[i][1], ent.batters[i + 1][1]
        cases.append(BenchmarkCase(
            id=f"compare_{i}", category="compare_players", question=f"compare {a} and {b}",
            check=expect_route("deterministic"),
        ))

    # --- match_intelligence (Phase 8 deterministic tools) --------------------------------
    mi_phrases = [
        ("inspect", "what happened in match {mid}"),
        ("partnerships", "show partnerships in match {mid}"),
        ("turning_points", "show turning points in match {mid}"),
    ]
    for i, mid in enumerate(ent.match_ids):
        capability, template = mi_phrases[i % len(mi_phrases)]
        cases.append(BenchmarkCase(
            id=f"match_intel_{capability}_{mid}", category="match_intelligence", question=template.format(mid=mid),
            check=expect_route("deterministic"),
        ))

    # --- investigation (Phase 9) -----------------------------------------------------------
    # LOSS_ANALYSIS needs the question's premise to be TRUE (the named team must have
    # actually lost that match) -- an investigation correctly declining a false premise
    # ("why did the winner lose") is not a benchmark failure, but it also isn't a
    # meaningful test of the investigation engine, so this uses the real loser
    # (`ent.match_losers`), not an arbitrary team.
    investigation_templates_no_team = [
        "where did the chase go wrong in match {mid}",
        "how did the batting collapse happen in match {mid}",
        "biggest partnership in match {mid}",
        "what was the turning point of the match in match {mid}",
        "explain the match in match {mid}",
    ]
    for i, mid in enumerate(ent.match_ids):
        if mid in ent.match_losers:
            question = f"why did {ent.match_losers[mid]} lose match {mid}"
        else:
            template = investigation_templates_no_team[i % len(investigation_templates_no_team)]
            question = template.format(mid=mid)
        cases.append(BenchmarkCase(
            id=f"investigation_loss_{i}_{mid}", category="investigation", question=question,
            check=expect_has_investigation(),
        ))
    for i, mid in enumerate(ent.match_ids):
        template = investigation_templates_no_team[i % len(investigation_templates_no_team)]
        cases.append(BenchmarkCase(
            id=f"investigation_other_{i}_{mid}", category="investigation", question=template.format(mid=mid),
            check=expect_has_investigation(),
        ))

    # --- story (Phase 10) --------------------------------------------------------------------
    for pid, name in ent.batters[:8]:
        cases.append(BenchmarkCase(
            id=f"story_career_{pid}", category="story", question=f"{name}'s IPL career story",
            check=expect_has_story(),
        ))
    for i in range(0, min(10, len(ent.batters) - 1), 2):
        a, b = ent.batters[i][1], ent.batters[i + 1][1]
        cases.append(BenchmarkCase(
            id=f"story_compare_{i}", category="story", question=f"compare {a} and {b} in detail",
            check=expect_has_story(),
        ))
    for mid in ent.match_ids[:5]:
        cases.append(BenchmarkCase(
            id=f"story_match_{mid}", category="story", question=f"tell me the story of this match in match {mid}",
            check=expect_has_story(),
        ))

    # --- follow-up context (Phase 6/7 CONTEXT route) ----------------------------------------
    for i, (pid, name) in enumerate(ent.batters[:10]):
        group = f"followup_{i}"
        cases.append(BenchmarkCase(
            id=f"{group}_a", category="follow_up", question=f"{name} stats", session_group=group,
            check=expect_route("deterministic"),
        ))
        cases.append(BenchmarkCase(
            id=f"{group}_b", category="follow_up", question="what about in death overs?", session_group=group,
            check=expect_route("context"),
        ))

    # --- ambiguity (never guess) --------------------------------------------------------------
    for surname in ["Singh", "Sharma", "Kumar", "Yadav", "Patel"]:
        cases.append(BenchmarkCase(
            id=f"ambiguous_{surname}", category="ambiguous", question=f"{surname} stats",
            check=expect_blocked_or_deterministic_error(),
        ))

    # --- insufficient sample (never make a tiny sample look authoritative) --------------------
    # The real guarantee this system provides is that a rate-based leaderboard never
    # RETURNS an unqualified entry (see `expect_qualification_enforced`'s docstring) --
    # checked for both the batting (strike_rate, min_balls_faced=200) and bowling
    # (economy, min_legal_balls_bowled=300) default qualifications from
    # `analytics.qualification.DEFAULT_QUALIFICATIONS`.
    cases.append(BenchmarkCase(
        id="qualification_strike_rate", category="insufficient_sample", question="highest strike rate",
        check=expect_qualification_enforced("balls_faced", 200),
    ))
    cases.append(BenchmarkCase(
        id="qualification_death_strike_rate", category="insufficient_sample", question="highest death overs strike rate",
        check=expect_qualification_enforced("balls_faced", 200),
    ))
    cases.append(BenchmarkCase(
        id="qualification_economy", category="insufficient_sample", question="best death bowler by economy",
        check=expect_qualification_enforced("legal_balls", 300),
    ))
    # A single-player PLAYER_STATS lookup for a genuinely tiny sample must still
    # answer honestly (a real, if small, number) rather than fabricating a bigger
    # career -- checked against the player's real (small) ball count via cross-check.
    for name in _low_sample_batters(connection):
        cases.append(BenchmarkCase(
            # "batting stats": the check is a batting cross-check, and a plain "X stats"
            # for a player who mainly bowls now (correctly) shows the bowling record.
            id=f"small_sample_{name}", category="insufficient_sample", question=f"{name} batting stats",
            check=expect_cross_check(
                lambda n=name: StructuredQuery(intent=QueryIntent.PLAYER_STATS, stat_type=StatType.BATTING, player=n),
                ("runs", "balls_faced"), connection,
            ),
        ))

    # --- unsupported (must decline, never fabricate) -------------------------------------------
    for q in ["Who is the most clutch IPL player ever?", "Why did the umpire give that decision?", "What is Kohli's wagon wheel this season?"]:
        cases.append(BenchmarkCase(
            id=f"unsupported_{hash(q) & 0xffff}", category="unsupported", question=q,
            # Declined either as before (BLOCKED) or with the missing-data reason and the
            # nearest grounded questions (CLARIFY) -- never executed, never fabricated.
            check=expect_blocked_or_deterministic_error(),
        ))

    if quick:
        by_category: dict[str, list[BenchmarkCase]] = {}
        for c in cases:
            by_category.setdefault(c.category, []).append(c)
        quick_cases: list[BenchmarkCase] = []
        for cat, group in by_category.items():
            if cat == "follow_up":
                # Slice by SESSION GROUP, not by flat index -- a follow-up's "b" turn
                # is meaningless without its paired "a" turn immediately before it in
                # the same session.
                groups = sorted({c.session_group for c in group})
                step = max(1, len(groups) // 4)
                kept_groups = set(groups[::step])
                quick_cases.extend(c for c in group if c.session_group in kept_groups)
                continue
            step = max(1, len(group) // 4)
            quick_cases.extend(group[::step])
        return quick_cases
    return cases
