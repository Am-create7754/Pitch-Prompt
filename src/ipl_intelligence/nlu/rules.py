"""The deterministic parser: `parse(text, connection) -> ParsedQuery`.

Architecture (this phase's "avoid one giant if/elif" requirement): a fixed pipeline of
GENERIC slot extraction (limit, qualification, threshold, season, then either a
leaderboard-phrase match or a phase-word strip -- see below for why leaderboard
phrases are tried first), followed by an ORDERED LIST of independent, single-purpose
FAMILY functions, each of which either returns a `StructuredQuery`/`_Ambiguous` or
declines (`None`) so the next family gets a turn. No family function inspects another
family's internals; each is independently testable (see
tests/unit/test_nlu_rules.py).

Entity extraction is deliberately shallow: families capture a raw text SPAN (e.g.
"kohli", "rabada") and hand it to `query_engine.model.StructuredQuery` unresolved.
Only one family (`_try_vs_clause`) calls into Phase 5's real resolvers
(`resolve_team`/`resolve_player`) -- and only to answer "is the right-hand side of a
vs-clause a team or a player", never to assign an id itself (Phase 5 still does that,
in `pipeline.build_canonical_query`, from the same raw text this layer extracted).
"""

from __future__ import annotations

import re

import duckdb

from ipl_intelligence.investigation.models import InvestigationType
from ipl_intelligence.nlu.model import DnaRequest, InvestigationRequest, MatchIntelligenceRequest, ParsedQuery, ParseStatus, StoryRequest
from ipl_intelligence.story.models import AnswerDepth, StoryType
from ipl_intelligence.nlu.slots import (
    collapse_whitespace,
    extract_limit,
    extract_metric_phrase,
    extract_min_sample_size,
    extract_phase,
    extract_season,
    extract_threshold,
    strip_fillers,
)
from ipl_intelligence.nlu.vocab import (
    BOWLING_ONLY_METRIC_WORDS,
    HINGLISH_MARKERS,
    LEADERBOARD_PHRASES,
    TEAM_NICKNAME_WORDS,
    UNSUPPORTED_CONCEPTS,
)
from ipl_intelligence.query_engine.model import (
    DiscoveryRole,
    QueryIntent,
    Ranking,
    SearchTarget,
    SearchThresholds,
    StatType,
    StructuredQuery,
)
from ipl_intelligence.query_engine.resolution import ResolutionStatus, resolve_player, resolve_team


class _Ambiguous:
    """Sentinel returned by a family function when the wording is recognized but the
    operation itself can't be determined deterministically."""

    def __init__(self, candidates: list[QueryIntent], reason: str) -> None:
        self.candidates = candidates
        self.reason = reason


class _Context:
    """Slot values already extracted from the question before family dispatch --
    threaded through so every family builds on the same normalized understanding
    rather than re-parsing seasons/phases/limits itself."""

    __slots__ = ("phase", "season", "limit", "min_sample", "threshold", "connection")

    def __init__(
        self,
        phase: str | None,
        season: str | None,
        limit: int | None,
        min_sample: int | None,
        threshold: int | None,
        connection: duckdb.DuckDBPyConnection,
    ) -> None:
        self.phase = phase
        self.season = season
        self.limit = limit
        self.min_sample = min_sample
        self.threshold = threshold
        self.connection = connection


def _normalize_basic(text: str) -> str:
    normalized = text.strip().lower()
    normalized = re.sub(r"[?!]+", "", normalized)
    normalized = normalized.rstrip(".")
    normalized = re.sub(r"\s+", " ", normalized)
    return normalized


def _infer_stat_type(text: str) -> StatType:
    """The only role-inference signal available without a dataset scan: a
    bowling-only metric word (e.g. "economy") present anywhere in the question.
    Absent that, defaults to batting -- documented in QUERY_ENGINE_SPEC.md as a known
    limitation (there is no "player's primary role" lookup in Phase 1's identity
    tables to consult instead)."""
    tokens = set(text.split())
    if tokens & BOWLING_ONLY_METRIC_WORDS:
        return StatType.BOWLING
    return StatType.BATTING


# ---------------------------------------------------------------------------
# Leaderboard family (including venue-scoped and phase-implying phrases) -- tried
# BEFORE generic phase-word stripping so a composite phrase like "best death over
# hitters" is matched whole, not shredded into "best hitters" + a separately-extracted
# phase. See vocab.LEADERBOARD_PHRASES's docstring.
# ---------------------------------------------------------------------------

_LEADERBOARD_PHRASE_MAP = {phrase: (stat_type, metric, phase) for phrase, stat_type, metric, phase in LEADERBOARD_PHRASES}
_LEADERBOARD_ALT = "|".join(re.escape(p) for p, *_ in sorted(LEADERBOARD_PHRASES, key=lambda t: -len(t[0])))
_LEADERBOARD_AT_VENUE_RE = re.compile(rf"^(?P<phrase>{_LEADERBOARD_ALT})\s+at\s+(?P<venue>.+)$")
_LEADERBOARD_EXACT_RE = re.compile(rf"^(?P<phrase>{_LEADERBOARD_ALT})$")


_LEADERBOARD_LEAD_IN_RE = re.compile(
    r"^(?:who|which\s+(?:player|batter|batsman|bowler|batters|batsmen|bowlers|players))\s+"
    r"(?:(?:has|have|had|is|are|was)\s+)?"
    r"(?:(?:got|scored|taken|took|hit|bowled|made|claimed)\s+)?"
    r"(?:the\s+)?"
)
"""A question lead-in in front of a leaderboard phrase: "who has the best economy",
"which bowler has taken the most wickets", "who has scored the most runs"."""
_DANGLING_PREPOSITION_RE = re.compile(r"\s+(?:in|during|at|over|across|for)(?:\s+the)?$")
"""Left behind when a season/phase slot is cut from the END of a question ("most
runs in 2016" -> "most runs in")."""


def _try_leaderboard(text: str, ctx: _Context) -> StructuredQuery | _Ambiguous | None:
    """An exact leaderboard phrase ("best economy", "most runs") -- optionally
    behind a question lead-in ("who has the ...") and/or followed by a phase ("... in
    the death overs"). The phrase itself must still match `LEADERBOARD_PHRASES`
    exactly once the lead-in and slots are removed: no other wording is guessed."""
    extracted_phase = None
    match = _LEADERBOARD_AT_VENUE_RE.match(text) or _LEADERBOARD_EXACT_RE.match(text)
    if match is None:
        # "best qualified death-over bowlers": hyphenated compounds read as spaced
        # words, and "qualified" is a no-op -- every rate leaderboard already applies
        # its default qualification (analytics.qualification.DEFAULT_QUALIFICATIONS).
        cleaned = collapse_whitespace(re.sub(r"\bqualified\b", " ", re.sub(r"(?<=[a-z])-(?=[a-z])", " ", text)))
        if cleaned != text:
            match = _LEADERBOARD_AT_VENUE_RE.match(cleaned) or _LEADERBOARD_EXACT_RE.match(cleaned)
            text = cleaned
    if match is None:
        stripped = _LEADERBOARD_LEAD_IN_RE.sub("", text, count=1)
        extracted_phase, stripped = extract_phase(stripped)
        stripped = _DANGLING_PREPOSITION_RE.sub("", collapse_whitespace(stripped))
        if stripped == text:
            return None
        match = _LEADERBOARD_AT_VENUE_RE.match(stripped) or _LEADERBOARD_EXACT_RE.match(stripped)
        if match is None:
            return None
    stat_type, metric, implied_phase = _LEADERBOARD_PHRASE_MAP[match.group("phrase")]
    if implied_phase and extracted_phase and implied_phase != extracted_phase:
        return None  # "best death over hitters in the powerplay" -- contradictory, don't guess
    venue = match.groupdict().get("venue")
    return StructuredQuery(
        intent=QueryIntent.LEADERBOARD,
        stat_type=StatType(stat_type),
        metric=metric,
        venue=venue.strip() if venue else None,
        season=ctx.season,
        phase=implied_phase or extracted_phase or ctx.phase,
        min_sample_size=ctx.min_sample,
        ranking=Ranking(metric=metric, limit=ctx.limit or 10),
    )


# ---------------------------------------------------------------------------
# Hinglish family -- a small, fixed set of controlled phrasings (this phase's
# "basic Hinglish support", not general Hindi NLP). Only tried when a Hinglish marker
# token is present, so these narrow, literal-token regexes never risk matching English
# text.
# ---------------------------------------------------------------------------

_HI_RUNS_RE = re.compile(r"^(?P<player>.+?)\s+ne\s+(?:me\s+)?kitne\s+runs\s+banaye$")
_HI_PHASE_PERFORM_RE = re.compile(r"^(?P<player>.+?)\s+me\s+kaisa\s+perform\s+karta\s+hai$")
_HI_DISMISSED_MOST_RE = re.compile(r"^(?P<player>.+?)\s+ko\s+sabse\s+zyada\s+kis\s+bowler\s+ne\s+out\s+kiya$")
_HI_COMPARE_RE = re.compile(r"^(?P<a>.+?)\s+aur\s+(?P<b>.+?)\s+ko\s+compare\s+karo$")
_HI_MATCHUP_RE = re.compile(r"^(?P<bowler>.+?)\s+ke\s+against\s+(?P<batter>.+?)\s+ka\s+record\s+batao$")


def _try_hinglish(text: str, ctx: _Context) -> StructuredQuery | _Ambiguous | None:
    if not (set(text.split()) & HINGLISH_MARKERS):
        return None

    if match := _HI_RUNS_RE.match(text):
        return StructuredQuery(
            intent=QueryIntent.PLAYER_STATS, player=match.group("player").strip(),
            stat_type=StatType.BATTING, season=ctx.season, phase=ctx.phase,
        )
    if match := _HI_PHASE_PERFORM_RE.match(text):
        return StructuredQuery(
            intent=QueryIntent.PLAYER_STATS, player=match.group("player").strip(),
            stat_type=_infer_stat_type(text), season=ctx.season, phase=ctx.phase,
        )
    if match := _HI_DISMISSED_MOST_RE.match(text):
        return StructuredQuery(
            intent=QueryIntent.MATCHUP_DISCOVERY, player=match.group("player").strip(),
            discovery_role=DiscoveryRole.BATTER, metric="dismissals",
            ranking=Ranking(metric="dismissals", limit=ctx.limit or 10),
        )
    if match := _HI_COMPARE_RE.match(text):
        a, b = match.group("a").strip(), match.group("b").strip()
        return StructuredQuery(
            intent=QueryIntent.COMPARE_PLAYERS, players=[a, b],
            stat_type=_infer_stat_type(text), season=ctx.season, phase=ctx.phase,
        )
    if match := _HI_MATCHUP_RE.match(text):
        return StructuredQuery(
            intent=QueryIntent.MATCHUP, batter=match.group("batter").strip(), bowler=match.group("bowler").strip(),
            season=ctx.season, phase=ctx.phase,
        )
    return None


# ---------------------------------------------------------------------------
# Record/performance search family -- each pattern requires `ctx.threshold` (a bare
# "Kohli innings", with no number, isn't a meaningful search and is left to the
# player-stats fallback instead).
# ---------------------------------------------------------------------------

_RECORD_SEARCH_PATTERNS: list[tuple[re.Pattern, SearchTarget, str]] = [
    (re.compile(r"^show\s+matches\s+where\s+(?P<player>.+?)\s+scored$"), SearchTarget.BATTING_INNINGS, "min_runs"),
    (re.compile(r"^(?P<player>.+?)\s+innings$"), SearchTarget.BATTING_INNINGS, "min_runs"),
    (re.compile(r"^(?P<player>.+?)\s+spells(?:\s+with)?(?:\s+wickets)?$"), SearchTarget.BOWLING_INNINGS, "min_wickets"),
    (re.compile(r"^matches\s+with(?:\s+an?)?\s+aggregate\s+runs$"), SearchTarget.MATCH_AGGREGATE_RUNS, "min_total_runs"),
    (re.compile(r"^show\s+successful\s+chases$"), SearchTarget.SUCCESSFUL_CHASES, "min_runs"),
]


def _try_record_search(text: str, ctx: _Context) -> StructuredQuery | _Ambiguous | None:
    if ctx.threshold is None:
        return None
    for pattern, target, field_name in _RECORD_SEARCH_PATTERNS:
        match = pattern.match(text)
        if match is None:
            continue
        player = match.groupdict().get("player")
        return StructuredQuery(
            intent=QueryIntent.RECORD_SEARCH,
            player=strip_fillers(player.strip()) if player else None,
            search_target=target,
            search_thresholds=SearchThresholds(**{field_name: ctx.threshold}),
            season=ctx.season, phase=ctx.phase,
        )
    return None


# ---------------------------------------------------------------------------
# Compare family -- tried before the vs-clause family so "X vs Y comparison" is never
# mistaken for a matchup/player-vs-team question.
# ---------------------------------------------------------------------------

_COMPARE_RES = [
    re.compile(r"^compare\s+(?P<a>.+?)\s+and\s+(?P<b>.+?)$"),
    re.compile(r"^(?P<a>.+?)\s+vs\.?\s+(?P<b>.+?)\s+comparison$"),
    re.compile(r"^(?P<a>.+?)\s+vs\.?\s+(?P<b>.+?)\s+compare$"),
]


def _try_compare(text: str, ctx: _Context) -> StructuredQuery | _Ambiguous | None:
    for pattern in _COMPARE_RES:
        match = pattern.match(text)
        if match is None:
            continue
        a, b = strip_fillers(match.group("a").strip()), strip_fillers(match.group("b").strip())
        # "compare bumrah and kumar bowling" / "compare bowling of bumrah and kumar":
        # a role word at either end is the stat_type slot, never part of a name.
        role_b, b = _extract_role(b)
        role_a, a = _extract_role(a)
        if role_a and role_b and role_a != role_b:
            return None
        if not (_looks_like_a_name(a) and _looks_like_a_name(b)):
            # A qualifier survived filler-stripping (e.g. "...and Rohit at their
            # peaks") -- this needs interpretation ("each player's best season")
            # Phase 6 can't do; decline so it falls through to AI reasoning (Phase 7)
            # instead of silently comparing a mangled "player" name.
            return None
        return StructuredQuery(
            intent=QueryIntent.COMPARE_PLAYERS, players=[a, b],
            stat_type=role_a or role_b or _infer_stat_type(text), season=ctx.season, phase=ctx.phase,
        )
    return None


# ---------------------------------------------------------------------------
# Matchup-discovery family (English) -- "Who dismissed Rohit most?" only; a richer set
# of discovery phrasings ("most runs against bowler Y", etc.) is left for a future
# phase rather than speculatively generalized now (this phase's "do not implement
# unsupported concepts merely because a sentence mentions them" applies symmetrically
# to over-generalizing a supported one).
# ---------------------------------------------------------------------------

_WHO_DISMISSED_RE = re.compile(r"^who\s+dismissed\s+(?P<player>.+?)\s+most$")


def _try_matchup_discovery(text: str, ctx: _Context) -> StructuredQuery | _Ambiguous | None:
    match = _WHO_DISMISSED_RE.match(text)
    if match is None:
        return None
    return StructuredQuery(
        intent=QueryIntent.MATCHUP_DISCOVERY, player=match.group("player").strip(),
        discovery_role=DiscoveryRole.BATTER, metric="dismissals",
        ranking=Ranking(metric="dismissals", limit=ctx.limit or 10),
    )


# ---------------------------------------------------------------------------
# Vs-clause family -- MATCHUP vs. PLAYER_VS_TEAM. This is the one family allowed to
# consult Phase 5's real resolvers (identity tables only, no delivery scan) to decide
# which operation the right-hand span names -- see module docstring.
# ---------------------------------------------------------------------------

_VS_RE = re.compile(r"\bvs\.?\b|\bversus\b|\bagainst\b")
_VS_TRAILING_RE = re.compile(r"(?:\s+(?:head[\s-]to[\s-]head|h2h|matchup|match-up|battle|contest|rivalry|record|stats|numbers))+$")


def _try_vs_clause(text: str, ctx: _Context) -> StructuredQuery | _Ambiguous | None:
    match = _VS_RE.search(text)
    if match is None:
        return None
    left = strip_fillers(text[: match.start()].strip())
    # "kohli vs bumrah head to head": trailing matchup wording is never part of the
    # name -- left in, the resolver's surname rule read "head" as TM Head.
    right = strip_fillers(_VS_TRAILING_RE.sub("", text[match.end() :].strip()))
    role, left = _extract_role(left)  # "bumrah bowling vs mi": role slot, not part of the name
    if not left or not right or not _looks_like_a_name(left):
        # `right` is deliberately NOT checked here -- it's validated by actually
        # resolving it below, which is a stronger check than a name-shape heuristic.
        # `left` has no such downstream check before being placed on the query, so an
        # implausible left side (e.g. "which bowler has been most effective") must be
        # caught here or it would become a literal nonsense player/batter name.
        return None

    team_text = TEAM_NICKNAME_WORDS.get(right, right)
    team_resolution = resolve_team(team_text, ctx.connection)
    if team_resolution.status != ResolutionStatus.NOT_FOUND:
        return StructuredQuery(
            intent=QueryIntent.PLAYER_VS_TEAM, player=left, opponent_team=team_text,
            stat_type=role or _infer_stat_type(text), season=ctx.season, phase=ctx.phase,
        )

    if role is not None:
        return None  # "X bowling vs <player>" isn't a batter-vs-bowler matchup phrasing
    player_resolution = resolve_player(right, ctx.connection)
    if player_resolution.status != ResolutionStatus.NOT_FOUND:
        return StructuredQuery(intent=QueryIntent.MATCHUP, batter=left, bowler=right, season=ctx.season, phase=ctx.phase)

    return _Ambiguous(
        candidates=[QueryIntent.PLAYER_VS_TEAM, QueryIntent.MATCHUP],
        reason=f"{right!r} does not resolve as a known team or player -- cannot tell whether this is a matchup or a player-vs-team question",
    )


# ---------------------------------------------------------------------------
# Venue family (generic "X at Y") -- tried after every more specific family, since
# " at " is common filler that would otherwise shadow more specific patterns.
# ---------------------------------------------------------------------------

_AT_VENUE_RE = re.compile(r"^(?P<player>.+?)\s+at\s+(?P<venue>.+)$")


def _try_player_at_venue(text: str, ctx: _Context) -> StructuredQuery | _Ambiguous | None:
    match = _AT_VENUE_RE.match(text)
    if match is None:
        return None
    player, venue = match.group("player").strip(), match.group("venue").strip()
    role, player = _extract_role(player)
    if not (_looks_like_a_name(player) and _looks_like_a_name(venue)):
        # e.g. "compare kohli and rohit at their peaks" would otherwise match this
        # generic "X at Y" pattern with venue="their peaks" -- decline instead of
        # inventing a nonsense venue query; falls through to AI reasoning.
        return None
    return StructuredQuery(
        intent=QueryIntent.PLAYER_AT_VENUE, player=player, venue=venue,
        stat_type=role or _infer_stat_type(text), season=ctx.season, phase=ctx.phase,
    )


# ---------------------------------------------------------------------------
# Fallback: plain/phase player stats -- whatever's left, once every structural family
# above has declined, is treated as just a player name (this also covers the "phase
# stats" family: phase was already extracted generically before this runs). Requires
# the remainder to look like a plausible name (short, letters only) so genuinely
# unrecognized text falls through to the unsupported/malformed check instead of
# silently becoming a bogus player query.
# ---------------------------------------------------------------------------

_PLAUSIBLE_NAME_RE = re.compile(r"^[a-z][a-z.'-]*(?:\s+[a-z][a-z.'-]*){0,3}$")
_NON_NAME_WORDS = frozenset(
    {
        "at", "in", "on", "for", "during", "when", "their", "his", "her", "its",
        "best", "peak", "peaks", "prime", "career", "season", "form", "years",
        "and", "or", "with", "vs", "versus", "against",
    }
)


def _looks_like_a_name(text: str) -> bool:
    """A plausible player name: short, alpha-ish, and none of its tokens are common
    grammatical/qualifier words. Deliberately conservative -- false negatives (a real
    unusual name rejected) just fall through to AI reasoning, which is safe; false
    positives (a qualifier phrase silently accepted as a name) are what this guards
    against, e.g. "Rohit at their peaks" must not become a literal player name."""
    return bool(_PLAUSIBLE_NAME_RE.match(text)) and not (set(text.split()) & _NON_NAME_WORDS)


_ROLE_WORDS = {"batting": StatType.BATTING, "bowling": StatType.BOWLING}
_FALLBACK_NON_NAME_WORDS = _NON_NAME_WORDS | frozenset(
    {"who", "whom", "whose", "which", "what", "most", "least", "lowest", "highest", "top", "worst", "has", "have", "had"}
)
"""A question word or a ranking word is never part of a player name -- without this,
"who has the best economy in the death overs" reached the fallback as the "player"
'who has the best'. Kept separate from `_NON_NAME_WORDS` so other families' name
checks are unchanged."""


def _extract_role(remainder: str) -> tuple[StatType | None, str]:
    """An explicit "batting"/"bowling" at either end of the name span ("virat kohli
    batting stats", "bowling record of bumrah") is a stat_type slot, not part of the
    name. Fillers are re-stripped afterwards ("batting stats of kohli" -> "kohli")."""
    role = None
    tokens = remainder.split()
    while tokens and tokens[-1] in _ROLE_WORDS and role in (None, _ROLE_WORDS[tokens[-1]]):
        role = _ROLE_WORDS[tokens.pop()]
    while tokens and tokens[0] in _ROLE_WORDS and role in (None, _ROLE_WORDS[tokens[0]]):
        role = _ROLE_WORDS[tokens.pop(0)]
    if role is None:
        return None, remainder
    return role, strip_fillers(" ".join(tokens))


def _try_player_stats_fallback(text: str, ctx: _Context) -> StructuredQuery | _Ambiguous | None:
    metric, remainder = extract_metric_phrase(text)
    remainder = strip_fillers(collapse_whitespace(remainder))
    role, remainder = _extract_role(remainder)
    if not remainder or not _PLAUSIBLE_NAME_RE.match(remainder) or set(remainder.split()) & _FALLBACK_NON_NAME_WORDS:
        return None
    if role is not None:
        stat_type = role
    else:
        stat_type = StatType.BOWLING if metric in BOWLING_ONLY_METRIC_WORDS or _infer_stat_type(text) == StatType.BOWLING else StatType.BATTING
    return StructuredQuery(
        intent=QueryIntent.PLAYER_STATS, player=remainder, stat_type=stat_type, season=ctx.season, phase=ctx.phase,
    )


_FAMILIES = [
    ("hinglish", _try_hinglish),
    ("record_search", _try_record_search),
    ("compare", _try_compare),
    ("matchup_discovery", _try_matchup_discovery),
    ("vs_clause", _try_vs_clause),
    ("player_at_venue", _try_player_at_venue),
    ("player_stats_fallback", _try_player_stats_fallback),
]
"""Ordered, most-specific-first. `_try_leaderboard` runs separately, before the
generic phase-word strip -- see `parse()`."""


# ---------------------------------------------------------------------------
# Phase 8: match-intelligence family -- tried FIRST, on the raw normalized text,
# before any generic slot extraction, since a match_id is an opaque token (often
# numeric) that must never be partially consumed by season/phase/limit extraction.
# Deliberately narrow, literal-phrase patterns (this project's established pattern for
# controlled recognition -- see the Hinglish/leaderboard-phrase families) rather than
# a general "find a match reference anywhere" parser; a bare question with no match_id
# ("Where did the chase go wrong?") intentionally does not match here and falls
# through to the normal pipeline (typically MALFORMED -> the AI route, or a follow-up
# merge if a match was already discussed this session).
# ---------------------------------------------------------------------------

_MATCH_INTELLIGENCE_PATTERNS: list[tuple[str, "re.Pattern"]] = [
    ("inspect", re.compile(r"^what happened (?:in|during) match (?P<match_id>\S+)$")),
    ("inspect", re.compile(r"^(?:inspect|analyze) match (?P<match_id>\S+)$")),
    ("inspect", re.compile(r"^show (?:the )?match progression (?:for|in) match (?P<match_id>\S+)$")),
    ("partnerships", re.compile(r"^show (?:the )?(?:biggest |largest )?partnerships? (?:in|for) match (?P<match_id>\S+)$")),
    ("turning_points", re.compile(r"^(?:were there any collapses|any collapses|show (?:the )?turning points) (?:in|for) match (?P<match_id>\S+)$")),
]


def _try_match_intelligence(normalized: str) -> MatchIntelligenceRequest | None:
    for capability, pattern in _MATCH_INTELLIGENCE_PATTERNS:
        match = pattern.match(normalized)
        if match is not None:
            return MatchIntelligenceRequest(match_id=match.group("match_id"), capability=capability)
    return None


# ---------------------------------------------------------------------------
# Phase 9: investigation family -- tried right after the match-intelligence family
# (same reasoning: opaque match_id tokens must never be touched by generic slot
# extraction). Unlike the match-intelligence family, `match_id` here is OPTIONAL --
# an investigation follow-up ("Where did RCB lose control?" after "Explain match
# 12345.") legitimately omits it, relying on the agent's session context
# (`ai.agent._try_investigation_followup`) to fill it in; `nlu` itself stays
# session-unaware (this phase's requirement: "keep memory session-local," owned by
# `ai.session`, not `nlu`).
# ---------------------------------------------------------------------------

_MATCH_ID_SUFFIX = r"(?:\s+(?:in|for)\s+match\s+(?P<match_id>\S+))?"
_PSEUDO_TEAM_WORDS = frozenset({"they", "it", "the team", "this team", "them"})

_INVESTIGATION_PATTERNS: list[tuple[InvestigationType, "re.Pattern"]] = [
    (InvestigationType.LOSS_ANALYSIS, re.compile(
        r"^why did (?P<team>.+?) lose(?:\s+(?:this|the))?(?:\s+match)?(?:\s+(?:in|for)\s+match)?(?:\s+(?P<match_id>\S+))?$"
    )),
    # Note: unlike every other pattern in this family (which all append the shared
    # `_MATCH_ID_SUFFIX` after a fixed lead-in phrase), LOSS_ANALYSIS's lead-in itself
    # varies ("lose" / "lose this match" / "lose the match" / "lose match") and needed
    # its own equivalent -- built from the same optional-connector-words shape so it
    # additionally recognizes "why did RCB lose this match in match 1082591" (a
    # natural combination of "this match" wording WITH an explicit match id), which
    # the original alternation-only regex rejected outright (found via a real Phase 12
    # browser session, see docs/DECISIONS.md "Phase 12: loss-analysis 'this match in
    # match ID' phrasing").
    (InvestigationType.CHASE_ANALYSIS, re.compile(r"^where did the chase go wrong" + _MATCH_ID_SUFFIX + r"$")),
    (InvestigationType.CHASE_ANALYSIS, re.compile(r"^how did (?:(?P<team>.+?)\s+)?(?:successfully )?(?:pull off|win) (?:this|the) chase" + _MATCH_ID_SUFFIX + r"$")),
    (InvestigationType.CHASE_ANALYSIS, re.compile(r"^why was (?:this|the) chase successful" + _MATCH_ID_SUFFIX + r"$")),
    (InvestigationType.CHASE_ANALYSIS, re.compile(r"^why did the chase fail" + _MATCH_ID_SUFFIX + r"$")),
    (InvestigationType.COLLAPSE_ANALYSIS, re.compile(r"^how did (?:the |this )?(?:batting )?collapse happen" + _MATCH_ID_SUFFIX + r"$")),
    (InvestigationType.COLLAPSE_ANALYSIS, re.compile(r"^did (?:they|the team) collapse or (?:simply )?score too slowly" + _MATCH_ID_SUFFIX + r"$")),
    (InvestigationType.COLLAPSE_ANALYSIS, re.compile(r"^when did the batting side lose control" + _MATCH_ID_SUFFIX + r"$")),
    (InvestigationType.COLLAPSE_ANALYSIS, re.compile(r"^where did (?P<team>.+?) lose control" + _MATCH_ID_SUFFIX + r"$")),
    (InvestigationType.PARTNERSHIP_ANALYSIS, re.compile(r"^which partnership (?:had the biggest impact|changed the match|was (?:the )?(?:biggest|most important))" + _MATCH_ID_SUFFIX + r"$")),
    (InvestigationType.PARTNERSHIP_ANALYSIS, re.compile(r"^biggest partnership" + _MATCH_ID_SUFFIX + r"$")),
    (InvestigationType.TURNING_POINT_ANALYSIS, re.compile(r"^what changed the (?:match|game)" + _MATCH_ID_SUFFIX + r"$")),
    (InvestigationType.TURNING_POINT_ANALYSIS, re.compile(r"^what (?:was|were) the (?:most important moments|turning points?)(?: of (?:the|this) match)?" + _MATCH_ID_SUFFIX + r"$")),
    (InvestigationType.TURNING_POINT_ANALYSIS, re.compile(r"^which overs hurt (?:the batting side|them) (?:the )?most" + _MATCH_ID_SUFFIX + r"$")),
    (InvestigationType.TURNING_POINT_ANALYSIS, re.compile(r"^how did the bowling side pull (?:the|this) match back" + _MATCH_ID_SUFFIX + r"$")),
    (InvestigationType.INNINGS_COMPARISON, re.compile(r"^compare the two innings(?:\s+and explain the difference)?" + _MATCH_ID_SUFFIX + r"$")),
    (InvestigationType.INNINGS_COMPARISON, re.compile(r"^which phase (?:cost them the match|hurt (?:them|the team) (?:the )?most)" + _MATCH_ID_SUFFIX + r"$")),
    (InvestigationType.MATCH_EXPLANATION, re.compile(r"^explain (?:this|the) match(?: like a cricket analyst)?" + _MATCH_ID_SUFFIX + r"$")),
    (InvestigationType.MATCH_EXPLANATION, re.compile(r"^what happened after the powerplay" + _MATCH_ID_SUFFIX + r"$")),
    # Hinglish -- a small, fixed set (this phase's "do NOT build a separate Hindi NLP
    # system" instruction), matching the exact style of nlu's existing Hinglish family.
    (InvestigationType.LOSS_ANALYSIS, re.compile(r"^(?P<team>.+?) ye match kyu (?:haari|haara|haare)$")),
    (InvestigationType.CHASE_ANALYSIS, re.compile(r"^chase kaha kharab hui$")),
    (InvestigationType.TURNING_POINT_ANALYSIS, re.compile(r"^match ka turning point kya tha$")),
    (InvestigationType.COLLAPSE_ANALYSIS, re.compile(r"^(?P<team>.+?) ka collapse kaha hua$")),
]


def _try_investigation(normalized: str) -> InvestigationRequest | None:
    for investigation_type, pattern in _INVESTIGATION_PATTERNS:
        match = pattern.match(normalized)
        if match is None:
            continue
        groups = match.groupdict()
        team = groups.get("team")
        if team is not None:
            team = strip_fillers(team.strip())
            if not team or team.lower() in _PSEUDO_TEAM_WORDS:
                team = None
        return InvestigationRequest(match_id=groups.get("match_id"), investigation_type=investigation_type, team_focus=team)
    return None


# ---------------------------------------------------------------------------
# Phase 10: story family -- tried right before the investigation family (same
# "opaque tokens/newest phase first" reasoning). A comparison phrased with a
# story-flavored keyword ("deeply", "in detail", "prove your conclusions", "who is
# better") is intercepted here so it reaches `story.planner.answer_story_request`
# (a full evidence-backed, multi-dimensional comparison) instead of Phase 6's plain
# `_try_compare` (which returns a bare side-by-side `compare_players` result) --
# see docs/QUERY_ENGINE_SPEC.md "Phase 10". A PLAIN "compare X and Y" with no such
# keyword is deliberately left alone here and still falls through to `_try_compare`,
# unchanged from Phase 6 -- this family only recognizes genuinely story-shaped
# wording, not every comparison.
# ---------------------------------------------------------------------------

_DEEP_DIVE_MARKER = re.compile(r"\b(?:deeply|in detail|full comparison|deep dive|deep analysis|prove (?:your|the) conclusions?)\b")

_STORY_COMPARE_RES = [
    # NOTE: deliberately requires "deeply"/"in detail"/"prove your conclusions" --
    # a PLAIN "compare X and Y" with none of these markers must NOT match here (it
    # stays with Phase 6's `_try_compare`, per this family's docstring above).
    re.compile(r"^compare (?P<a>.+?) and (?P<b>.+?) deeply(?: and prove (?:your|the) conclusions?)?$"),
    re.compile(r"^compare (?P<a>.+?) and (?P<b>.+?) in detail$"),
    re.compile(r"^compare (?P<a>.+?) and (?P<b>.+?) and prove (?:your|the) conclusions?$"),
    re.compile(r"^full comparison of (?P<a>.+?) and (?P<b>.+?)$"),
    re.compile(r"^deep dive on (?P<a>.+?) vs\.? (?P<b>.+?)$"),
    re.compile(r"^who is better,? (?P<a>.+?) or (?P<b>.+?)$"),
    re.compile(r"^who has been better(?: at (?:the )?[a-z ]+?)?,? (?P<a>.+?) or (?P<b>.+?)$"),
]

_STORY_CAREER_RES = [
    re.compile(r"^tell me (?P<a>.+?)'s (?:ipl )?(?:(?P<role>batting|bowling) )?career story$"),
    re.compile(r"^(?P<a>.+?)'s (?:ipl )?(?:(?P<role>batting|bowling) )?career story$"),
    re.compile(r"^story of (?P<a>.+?)'s career$"),
    re.compile(r"^how did (?P<a>.+?) evolve across (?:ipl )?seasons$"),
    re.compile(r"^when was (?P<a>.+?) at (?:his|her|their) best$"),
    re.compile(r"^what made (?P<a>.+?)'s peak seasons? exceptional$"),
]

_STORY_MATCHUP_RES = [
    re.compile(r"^matchup story (?P<a>.+?) (?:vs\.?|and) (?P<b>.+?)$"),
    re.compile(r"^prove (?P<a>.+?) struggles against (?P<b>.+?)$"),
]

_STORY_MATCH_RES = [
    re.compile(r"^tell me the story of (?:this|the) match" + _MATCH_ID_SUFFIX + r"$"),
    re.compile(r"^story of (?:this|the) match" + _MATCH_ID_SUFFIX + r"$"),
    re.compile(r"^give me a deep analysis of (?:this|the) match" + _MATCH_ID_SUFFIX + r"$"),
]

_STORY_LEADERBOARD_RES = [
    re.compile(r"^explain the (?P<metric>[a-z ]+?) leaderboard$"),
    re.compile(r"^leaderboard story for (?P<metric>[a-z ]+?)$"),
]


def _story_depth(normalized: str) -> AnswerDepth:
    return AnswerDepth.DEEP_DIVE if _DEEP_DIVE_MARKER.search(normalized) else AnswerDepth.ANALYSIS


def _try_story(normalized: str) -> StoryRequest | None:
    for pattern in _STORY_COMPARE_RES:
        match = pattern.match(normalized)
        if match is None:
            continue
        a, b = strip_fillers(match.group("a").strip()), strip_fillers(match.group("b").strip())
        if not (_looks_like_a_name(a) and _looks_like_a_name(b)):
            return None
        return StoryRequest(story_type=StoryType.PLAYER_COMPARISON, depth=_story_depth(normalized), players=[a, b])

    for pattern in _STORY_CAREER_RES:
        match = pattern.match(normalized)
        if match is None:
            continue
        a = strip_fillers(match.group("a").strip())
        if not _looks_like_a_name(a):
            return None
        return StoryRequest(
            story_type=StoryType.PLAYER_CAREER, depth=_story_depth(normalized), players=[a],
            role=match.groupdict().get("role") or "batting",
        )

    for pattern in _STORY_MATCHUP_RES:
        match = pattern.match(normalized)
        if match is None:
            continue
        a, b = strip_fillers(match.group("a").strip()), strip_fillers(match.group("b").strip())
        if not (_looks_like_a_name(a) and _looks_like_a_name(b)):
            return None
        return StoryRequest(story_type=StoryType.MATCHUP_STORY, depth=_story_depth(normalized), batter=a, bowler=b)

    for pattern in _STORY_MATCH_RES:
        match = pattern.match(normalized)
        if match is None:
            continue
        return StoryRequest(story_type=StoryType.MATCH_STORY, depth=_story_depth(normalized), match_id=match.groupdict().get("match_id"))

    for pattern in _STORY_LEADERBOARD_RES:
        match = pattern.match(normalized)
        if match is None:
            continue
        metric = strip_fillers(match.group("metric").strip()).replace(" ", "_")
        return StoryRequest(story_type=StoryType.LEADERBOARD_STORY, depth=_story_depth(normalized), metric=metric)

    return None


# ---------------------------------------------------------------------------
# Phase 15: Player DNA family -- "players similar to X", "X's batting DNA", "how
# similar are X and Y". Tried first: "similar"/"dna"/"plays like" never belong to any
# older family's question shapes.
# ---------------------------------------------------------------------------

_ROLE_ALT = r"(?:(?P<role>batting|bowling|batter|batters|bowler|bowlers)\s+)?"
_DNA_SINGLE_RES = [
    re.compile(r"^(?:show |what is |what's |give me )?(?:the )?(?P<a>.+?)'s " + _ROLE_ALT + r"(?:dna|playing style|style profile)$"),
    re.compile(r"^(?:show |give me )?(?:the )?" + _ROLE_ALT + r"(?:dna|playing style|style profile) (?:of|for) (?P<a>.+?)$"),
    re.compile(r"^(?:which |show |find )?(?:the )?(?:players|" + r"(?P<role2>batters|bowlers)" + r")? ?(?:most )?(?:similar to|like) (?P<a>.+?)$"),
    re.compile(r"^who (?:is|are) (?:most )?similar to (?P<a>.+?)$"),
    re.compile(r"^who (?:plays|bats|bowls) (?:most )?like (?P<a>.+?)$"),
    re.compile(r"^(?:find )?(?:players|batters|bowlers) who (?:play|bat|bowl) like (?P<a>.+?)$"),
    re.compile(r"^similar players to (?P<a>.+?)$"),
]
_DNA_PAIR_RES = [
    re.compile(r"^how similar (?:is|are) (?P<a>.+?) (?:and|to) (?P<b>.+?)$"),
    re.compile(r"^compare (?:the )?" + _ROLE_ALT + r"(?:dna|playing style) of (?P<a>.+?) and (?P<b>.+?)$"),
    re.compile(r"^compare (?P<a>.+?) and (?P<b>.+?) " + _ROLE_ALT + r"(?:dna|playing styles?)$"),
    re.compile(r"^(?P<a>.+?) vs\.? (?P<b>.+?) " + _ROLE_ALT + r"(?:dna|playing styles?)$"),
]
_DNA_ROLE = {"batting": "batting", "batter": "batting", "batters": "batting", "bowling": "bowling", "bowler": "bowling", "bowlers": "bowling"}


_WEAKEST_AREA_RE = re.compile(
    r"^(?:(?:his|her|their|the) )?(?:weak(?:est)?|worst) (?:area|spot|point|link|phase|part(?: of (?:his|her|their) game)?)$"
    r"|^(?:his|her|their) weak(?:ness|nesses)$"
)
_DNA_STRONGER_RE = re.compile(
    r"^(?:find |show |which |who are )?(?:the )?(?:players|batters|bowlers)? ?(?:(?:most )?similar to|like) (?P<a>.+?) but "
    r"(?:stronger|better) (?:in|at|on|with) (?P<area>.+)$"
)
_DNA_WEAKNESS_RES = [
    re.compile(r"^(?:what are |show |show me |find )?(?:the )?(?P<a>.+?)'s " + _ROLE_ALT + r"(?:strengths and )?(?:weaknesses|weakness|weak (?:areas|spots|points))$"),
    re.compile(r"^(?:what are |show |show me |find )?(?:the )?" + _ROLE_ALT + r"(?:strengths and )?(?:weaknesses|weak (?:areas|spots|points)) (?:of|for) (?P<a>.+?)$"),
    re.compile(r"^(?:what are |show |show me )?(?:the )?(?P<a>.+?)'s strengths$"),
    re.compile(r"^where (?:does|do) (?P<a>.+?) struggle$"),
    re.compile(r"^what (?:type|kind|sort) of (?:player|batter|bowler|cricketer) is (?P<a>.+?)$"),
    re.compile(r"^what(?:'s| is) (?P<a>.+?)'s " + _ROLE_ALT + r"archetype$"),
    re.compile(r"^what " + _ROLE_ALT + r"archetype is (?P<a>.+?)$"),
    re.compile(r"^(?P<a>.+?)'s " + _ROLE_ALT + r"archetype$"),
]
_DNA_ARCHETYPES_RE = re.compile(
    r"^(?:list |show |show me |what are )?(?:the |all )?(?:ipl )?" + _ROLE_ALT + r"(?:player )?(?:archetypes|player types)$"
)


def _try_dna(normalized: str) -> DnaRequest | None:
    if match := _DNA_ARCHETYPES_RE.match(normalized):
        role = match.groupdict().get("role")
        return DnaRequest(players=[], role=_DNA_ROLE.get(role) if role else None, mode="archetypes")
    if match := _DNA_STRONGER_RE.match(normalized):
        a = strip_fillers(match.group("a").strip())
        if not _looks_like_a_name(a):
            return None
        area = match.group("area").strip()
        return DnaRequest(players=[a], mode="stronger", area=None if _WEAKEST_AREA_RE.match(area) else area)
    for pattern in _DNA_WEAKNESS_RES:
        match = pattern.match(normalized)
        if match is None:
            continue
        a = strip_fillers(match.group("a").strip())
        if not _looks_like_a_name(a):
            return None
        role = match.groupdict().get("role")
        return DnaRequest(players=[a], role=_DNA_ROLE.get(role) if role else None, mode="weaknesses")
    for pattern in _DNA_PAIR_RES:
        match = pattern.match(normalized)
        if match is None:
            continue
        a, b = strip_fillers(match.group("a").strip()), strip_fillers(match.group("b").strip())
        if not (_looks_like_a_name(a) and _looks_like_a_name(b)):
            return None
        role = match.groupdict().get("role")
        return DnaRequest(players=[a, b], role=_DNA_ROLE.get(role) if role else None)
    for pattern in _DNA_SINGLE_RES:
        match = pattern.match(normalized)
        if match is None:
            continue
        a = strip_fillers(match.group("a").strip())
        if not _looks_like_a_name(a):
            return None
        groups = match.groupdict()
        role = groups.get("role") or groups.get("role2")
        return DnaRequest(players=[a], role=_DNA_ROLE.get(role) if role else None)
    return None


def parse(raw_text: str, connection: duckdb.DuckDBPyConnection) -> ParsedQuery:
    """Deterministically parse one question into a `ParsedQuery`. Requires a live
    connection because entity-type disambiguation (`_try_vs_clause`) consults Phase
    5's real `resolve_team`/`resolve_player` against the small identity tables -- never
    the delivery table (this phase's performance constraint)."""
    normalized = _normalize_basic(raw_text)
    if not normalized:
        return ParsedQuery(
            status=ParseStatus.MALFORMED, raw_text=raw_text, normalized_text=normalized, reason="empty question"
        )

    dna_request = _try_dna(normalized)
    if dna_request is not None:
        return ParsedQuery(
            status=ParseStatus.PARSED, raw_text=raw_text, normalized_text=normalized, dna_request=dna_request,
            matched_rule="dna", extracted={"players": str(dna_request.players), **({"role": dna_request.role} if dna_request.role else {})},
        )

    story_request = _try_story(normalized)
    if story_request is not None:
        return ParsedQuery(
            status=ParseStatus.PARSED, raw_text=raw_text, normalized_text=normalized,
            story_request=story_request, matched_rule="story",
            extracted={
                k: str(v) for k, v in (
                    ("story_type", story_request.story_type.value), ("depth", story_request.depth.value),
                    ("players", story_request.players), ("batter", story_request.batter),
                    ("bowler", story_request.bowler), ("match_id", story_request.match_id),
                    ("metric", story_request.metric),
                ) if v is not None
            },
        )

    investigation_request = _try_investigation(normalized)
    if investigation_request is not None:
        return ParsedQuery(
            status=ParseStatus.PARSED, raw_text=raw_text, normalized_text=normalized,
            investigation_request=investigation_request, matched_rule="investigation",
            extracted={
                k: str(v) for k, v in (
                    ("match_id", investigation_request.match_id),
                    ("investigation_type", investigation_request.investigation_type.value),
                    ("team_focus", investigation_request.team_focus),
                ) if v is not None
            },
        )

    match_intelligence_request = _try_match_intelligence(normalized)
    if match_intelligence_request is not None:
        return ParsedQuery(
            status=ParseStatus.PARSED, raw_text=raw_text, normalized_text=normalized,
            match_intelligence_request=match_intelligence_request, matched_rule="match_intelligence",
            extracted={"match_id": match_intelligence_request.match_id, "capability": match_intelligence_request.capability},
        )

    working = normalized
    limit, working = extract_limit(working)
    min_sample, working = extract_min_sample_size(working)
    threshold, working = extract_threshold(working)
    season, working = extract_season(working)
    working = collapse_whitespace(working)

    leaderboard_ctx = _Context(phase=None, season=season, limit=limit, min_sample=min_sample, threshold=threshold, connection=connection)
    outcome = _try_leaderboard(working, leaderboard_ctx)
    matched_rule = "leaderboard" if outcome is not None else None

    if outcome is None:
        phase, working = extract_phase(working)
        working = collapse_whitespace(working)
        ctx = _Context(phase=phase, season=season, limit=limit, min_sample=min_sample, threshold=threshold, connection=connection)
        for name, family in _FAMILIES:
            outcome = family(working, ctx)
            if outcome is not None:
                matched_rule = name
                break
    else:
        phase = None  # implied by the matched leaderboard phrase itself, if any

    if isinstance(outcome, _Ambiguous):
        return ParsedQuery(
            status=ParseStatus.AMBIGUOUS_INTENT, raw_text=raw_text, normalized_text=normalized,
            intent_candidates=outcome.candidates, reason=outcome.reason, matched_rule=matched_rule,
        )

    if outcome is not None:
        extracted = {k: str(v) for k, v in outcome.model_dump(exclude_none=True).items() if k != "intent"}
        return ParsedQuery(
            status=ParseStatus.PARSED, raw_text=raw_text, normalized_text=normalized,
            query=outcome, matched_rule=matched_rule, extracted=extracted,
        )

    for concept, reason in UNSUPPORTED_CONCEPTS.items():
        if concept in normalized:
            return ParsedQuery(
                status=ParseStatus.UNSUPPORTED, raw_text=raw_text, normalized_text=normalized,
                unsupported_concept=concept, reason=reason,
            )

    return ParsedQuery(
        status=ParseStatus.MALFORMED, raw_text=raw_text, normalized_text=normalized,
        reason="no recognized question pattern",
    )
