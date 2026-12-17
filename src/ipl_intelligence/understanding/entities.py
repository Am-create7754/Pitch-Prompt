"""Entity mentions in a loosely-worded question, found with Phase 5's OWN resolvers
(`resolve_player` / `resolve_team` / `resolve_venue`) run over short word spans --
never a second resolver or a name-string join (CLAUDE.md rule 13: the ids come from
the resolvers, display names are only what gets shown).

Also holds `PlayerFacts` -- per-player ball involvement used ONLY to choose between
readings (which "Kohli" was most likely meant; does "how did Bumrah do" mean his
bowling). It is a routing signal, never a statistic shown to the user (see
docs/QUERY_ENGINE_SPEC.md "Query understanding and clarification").
"""

from __future__ import annotations

from dataclasses import dataclass, field

import duckdb

from ipl_intelligence.nlu.vocab import TEAM_NICKNAME_WORDS
from ipl_intelligence.query_engine.resolution import (
    TEAM_ABBREVIATIONS,
    ResolutionStatus,
    resolve_player,
    resolve_team,
    resolve_venue,
)
from ipl_intelligence.understanding.lexicon import COMMON_WORDS

MAX_SPAN = 4


@dataclass
class Candidate:
    id: str
    display_name: str


@dataclass
class Mention:
    kind: str
    """"player" | "team" | "venue"."""
    text: str
    start: int
    end: int
    """Token span [start, end)."""
    candidates: list[Candidate] = field(default_factory=list)

    @property
    def resolved(self) -> Candidate | None:
        return self.candidates[0] if len(self.candidates) == 1 else None


@dataclass(frozen=True)
class PlayerFacts:
    matches: int
    balls_faced: int
    legal_balls_bowled: int

    @property
    def primary_role(self) -> str | None:
        """"batting" / "bowling" when one discipline clearly dominates (at least twice
        the balls of the other), None for a genuine all-rounder or no involvement."""
        faced, bowled = self.balls_faced, self.legal_balls_bowled
        if faced == 0 and bowled == 0:
            return None
        if bowled >= 2 * faced:
            return "bowling"
        if faced >= 2 * bowled:
            return "batting"
        return None


_FACTS_CACHE: dict[int, tuple[duckdb.DuckDBPyConnection, dict[str, PlayerFacts]]] = {}


def player_facts(connection: duckdb.DuckDBPyConnection) -> dict[str, PlayerFacts]:
    """player_id -> involvement, from the rules-derived `deliveries_resolved` columns
    (`counts_as_batter_ball`, `is_legal_delivery` -- CLAUDE.md rule 14), Super Overs
    excluded. A match counts if the player batted (striker or non-striker -- rule 15)
    or bowled in it. Cached per connection (one aggregate, ~0.1 s)."""
    cached = _FACTS_CACHE.get(id(connection))
    if cached is not None and cached[0] is connection:
        return cached[1]
    try:
        rows = _involvement_rows(connection)
    except duckdb.Error:
        rows = []  # a database without the delivery tables: no routing signal, never a crash
    facts = {pid: PlayerFacts(int(m), int(f or 0), int(b or 0)) for pid, m, f, b in rows}
    if len(_FACTS_CACHE) > 8:
        _FACTS_CACHE.clear()
    _FACTS_CACHE[id(connection)] = (connection, facts)
    return facts


def _involvement_rows(connection: duckdb.DuckDBPyConnection) -> list[tuple]:
    return connection.execute(
        """
        WITH involvement AS (
            SELECT batter_id AS player_id, match_id, CAST(counts_as_batter_ball AS INTEGER) AS faced, 0 AS bowled
            FROM deliveries_resolved WHERE NOT is_super_over
            UNION ALL
            SELECT non_striker_id, match_id, 0, 0 FROM deliveries_resolved WHERE NOT is_super_over
            UNION ALL
            SELECT bowler_id, match_id, 0, CAST(is_legal_delivery AS INTEGER) FROM deliveries_resolved WHERE NOT is_super_over
        )
        SELECT player_id, COUNT(DISTINCT match_id), SUM(faced), SUM(bowled)
        FROM involvement WHERE player_id IS NOT NULL GROUP BY player_id
        """
    ).fetchall()


def dominant_candidate(candidates: list[Candidate], facts: dict[str, PlayerFacts]) -> Candidate | None:
    """The one candidate a bare, ambiguous name most plausibly means: at least 20
    matches and at least 3x the matches of every other candidate ("kohli" -> V Kohli,
    not T Kohli). None when no candidate clearly dominates -- then the user chooses."""
    ranked = sorted(candidates, key=lambda c: facts.get(c.id, PlayerFacts(0, 0, 0)).matches, reverse=True)
    if len(ranked) < 2:
        return ranked[0] if ranked else None
    top = facts.get(ranked[0].id, PlayerFacts(0, 0, 0)).matches
    second = facts.get(ranked[1].id, PlayerFacts(0, 0, 0)).matches
    if top >= 20 and top >= 3 * max(second, 1):
        return ranked[0]
    return None


def _candidates(resolution) -> list[Candidate]:
    if resolution.status == ResolutionStatus.RESOLVED:
        return [Candidate(resolution.resolved.id, resolution.resolved.display_name)]
    return [Candidate(c.id, c.display_name) for c in resolution.candidates or []]


def _span_allowed(tokens: list[str]) -> bool:
    """A span may name an entity only if it isn't made of common words alone, and a
    single token is a real word of 3+ letters that isn't a known English/cricket word
    (e.g. "head" is TM Head's surname but never read as him on its own)."""
    content = [t for t in tokens if t not in COMMON_WORDS]
    if not content:
        return False
    if len(tokens) == 1:
        return len(tokens[0]) >= 3 and tokens[0].replace("'", "").replace("-", "").replace(".", "").isalpha()
    return tokens[0] not in COMMON_WORDS and tokens[-1] not in COMMON_WORDS


_NAMES_CACHE: dict[int, tuple[duckdb.DuckDBPyConnection, frozenset[str]]] = {}


def exact_player_names(connection: duckdb.DuckDBPyConnection) -> frozenset[str]:
    """Every player display name and alias, lowercased -- a span that IS one of these
    is a mention even when it is made of common words (a player literally named
    "Player One" in a test database, or a real name that is also an English word)."""
    cached = _NAMES_CACHE.get(id(connection))
    if cached is not None and cached[0] is connection:
        return cached[1]
    try:
        rows = connection.execute("SELECT display_name, known_aliases FROM players").fetchall()
    except duckdb.Error:
        rows = []
    names = frozenset(" ".join(n.lower().split()) for name, aliases in rows for n in [name, *(aliases or [])] if n)
    if len(_NAMES_CACHE) > 8:
        _NAMES_CACHE.clear()
    _NAMES_CACHE[id(connection)] = (connection, names)
    return names


def find_mentions(tokens: list[str], blocked: set[int], connection: duckdb.DuckDBPyConnection) -> list[Mention]:
    """Longest-first spans over tokens not already claimed by the lexicon (`blocked`,
    which may include filler words -- an exact player name overrides that). Teams are
    tried before players (a franchise name is never a player), venues last and only
    when they resolve to exactly one ground."""
    mentions: list[Mention] = []
    exact = exact_player_names(connection)
    lexicon_taken = set(blocked)
    taken: set[int] = set()
    for size in range(MAX_SPAN, 0, -1):
        for start in range(0, len(tokens) - size + 1):
            span_range = range(start, start + size)
            if any(i in taken for i in span_range):
                continue
            span = tokens[start : start + size]
            text = " ".join(span)
            if text in exact:
                player = resolve_player(text, connection)
                if player.status != ResolutionStatus.NOT_FOUND:
                    mentions.append(Mention("player", text, start, start + size, _candidates(player)))
                    taken.update(span_range)
                    continue
            if any(i in lexicon_taken for i in span_range):
                continue
            team_text = TEAM_NICKNAME_WORDS.get(text, text)
            is_team_word = text in TEAM_NICKNAME_WORDS or text in TEAM_ABBREVIATIONS
            if not is_team_word and not _span_allowed(span):
                continue

            team = resolve_team(team_text, connection)
            if team.status != ResolutionStatus.NOT_FOUND:
                mentions.append(Mention("team", text, start, start + size, _candidates(team)))
                taken.update(span_range)
                continue
            if is_team_word:
                continue

            player = resolve_player(text, connection)
            if player.status != ResolutionStatus.NOT_FOUND:
                mentions.append(Mention("player", text, start, start + size, _candidates(player)))
                taken.update(span_range)
                continue

            venue = resolve_venue(text, connection)
            if venue.status == ResolutionStatus.RESOLVED and (size > 1 or len(text) >= 5):
                mentions.append(Mention("venue", text, start, start + size, _candidates(venue)))
                taken.update(span_range)
    mentions.sort(key=lambda m: m.start)
    return mentions
