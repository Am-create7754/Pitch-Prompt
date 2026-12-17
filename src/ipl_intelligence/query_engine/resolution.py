"""Entity resolution: raw text -> canonical player/team/venue id, or an explicit
ambiguous/not-found result.

Operates only against Phase 1's small identity tables (`players`, `teams`, `venues` --
a few hundred to a few thousand rows each), never scanning `deliveries_resolved`
(295k+ rows) -- resolution must stay fast regardless of dataset size (this phase's
"performance" requirement).

No fuzzy/edit-distance matching is implemented -- see docs/DECISIONS.md "Phase 5: no
fuzzy matching dependency added" for why (the task brief conditioned it on an existing
dependency policy, and CLAUDE.md rule 8 forbids adding a dependency without a
demonstrated need; exact + surname/substring matching already satisfies every
resolution case this phase specifies).
"""

from __future__ import annotations

import duckdb

from ipl_intelligence.query_engine.model import EntityCandidate, EntityResolution, ResolutionStatus

# ---------------------------------------------------------------------------
# Team abbreviations -- centralized, hand-curated, and deliberately conservative.
# ---------------------------------------------------------------------------

TEAM_ABBREVIATIONS: dict[str, tuple[str, ...]] = {
    "csk": ("Chennai Super Kings",),
    "mi": ("Mumbai Indians",),
    "kkr": ("Kolkata Knight Riders",),
    "srh": ("Sunrisers Hyderabad",),
    "rr": ("Rajasthan Royals",),
    "gt": ("Gujarat Titans",),
    "lsg": ("Lucknow Super Giants",),
    "dd": ("Delhi Daredevils",),
    "kxip": ("Kings XI Punjab",),
    "pbks": ("Punjab Kings",),
    "gl": ("Gujarat Lions",),
    "pw": ("Pune Warriors",),
    "rps": ("Rising Pune Supergiant", "Rising Pune Supergiants"),
    # Deliberately AMBIGUOUS: these abbreviations were/are used for more than one
    # distinct team_id under the established "do not merge renamed franchises" policy
    # (docs/DECISIONS.md "Team identity policy") -- resolving to one silently would be
    # exactly the guess this phase must not make.
    "rcb": ("Royal Challengers Bangalore", "Royal Challengers Bengaluru"),
    "dc": ("Delhi Capitals", "Deccan Chargers"),
}
"""abbreviation (lowercase) -> tuple of raw team names it could mean. A tuple of length
1 resolves cleanly; length > 1 is always AMBIGUOUS, matching the real historical-rename
ambiguity documented in docs/DECISIONS.md "Phase 5: team abbreviation policy"."""


def _normalize(text: str) -> str:
    return " ".join(text.strip().split()).casefold()


def _last_token(text: str) -> str:
    parts = _normalize(text).split()
    return parts[-1] if parts else ""


def _first_initial(text: str) -> str:
    parts = _normalize(text).split()
    return parts[0][0] if parts and parts[0] else ""


def _ambiguous(query_text: str, candidates: list[EntityCandidate]) -> EntityResolution:
    return EntityResolution(status=ResolutionStatus.AMBIGUOUS, query_text=query_text, candidates=candidates)


def _not_found(query_text: str) -> EntityResolution:
    return EntityResolution(status=ResolutionStatus.NOT_FOUND, query_text=query_text)


def _resolved(query_text: str, candidate: EntityCandidate) -> EntityResolution:
    return EntityResolution(status=ResolutionStatus.RESOLVED, query_text=query_text, resolved=candidate)


def resolve_player(text: str, connection: duckdb.DuckDBPyConnection) -> EntityResolution:
    """Resolve free text to a canonical `player_id` against the `players` table
    (global identity, safe to name-match against -- unlike `player_registry`, which
    is per-match and exists for a different purpose; see CLAUDE.md rule 13).

    Matching order: (1) exact match on `display_name` or any `known_aliases` entry,
    normalized for whitespace/case; (2) if no exact match, a surname match -- the last
    whitespace-separated token of the input against the last token of `display_name`
    or an alias; (3) if the surname match is itself ambiguous AND the input has more
    than one token (e.g. "Virat Kohli"), narrow by the input's first token's initial
    against the matching name's leading initial -- confirmed necessary by two real,
    distinct players who share a surname in this dataset ("T Kohli" and "V Kohli"):
    "Kohli" alone is genuinely ambiguous between them, but "Virat Kohli" must narrow
    to "V Kohli" specifically rather than staying ambiguous. Each step returns
    AMBIGUOUS if it matches more than one distinct player_id (also the documented
    "Singh" case: 42 real candidates), RESOLVED for exactly one, and falls through to
    the next step (or NOT_FOUND) for zero.
    """
    normalized = _normalize(text)
    if not normalized:
        return _not_found(text)

    rows = connection.execute("SELECT player_id, display_name, known_aliases FROM players").fetchall()

    exact_matches: dict[str, str] = {}
    for player_id, display_name, aliases in rows:
        names = [display_name, *(aliases or [])]
        if any(_normalize(n) == normalized for n in names):
            exact_matches[player_id] = display_name

    if len(exact_matches) == 1:
        (pid, name), = exact_matches.items()
        return _resolved(text, EntityCandidate(id=pid, display_name=name))
    if len(exact_matches) > 1:
        return _ambiguous(text, [EntityCandidate(id=p, display_name=n) for p, n in sorted(exact_matches.items())])

    surname = _last_token(text)
    surname_matches: dict[str, str] = {}
    for player_id, display_name, aliases in rows:
        names = [display_name, *(aliases or [])]
        if any(_last_token(n) == surname for n in names):
            surname_matches[player_id] = display_name

    if len(surname_matches) == 1:
        (pid, name), = surname_matches.items()
        return _resolved(text, EntityCandidate(id=pid, display_name=name))

    if len(surname_matches) > 1:
        input_tokens = normalized.split()
        if len(input_tokens) > 1:
            initial = _first_initial(text)
            narrowed = {
                pid: name for pid, name in surname_matches.items() if _first_initial(name) == initial
            }
            if len(narrowed) == 1:
                (pid, name), = narrowed.items()
                return _resolved(text, EntityCandidate(id=pid, display_name=name))
            if narrowed:
                surname_matches = narrowed  # still ambiguous, but narrowed to the relevant subset
        return _ambiguous(text, [EntityCandidate(id=p, display_name=n) for p, n in sorted(surname_matches.items())])

    return _not_found(text)


def resolve_team(text: str, connection: duckdb.DuckDBPyConnection) -> EntityResolution:
    """Resolve free text to a canonical `team_id`. Matching order: (1) exact match on
    `teams.raw_name`; (2) the centralized `TEAM_ABBREVIATIONS` map. Never merges
    historically renamed franchises -- see docs/DECISIONS.md "Team identity policy"
    (Phase 3) and "Phase 5: team abbreviation policy" (this phase)."""
    normalized = _normalize(text)
    if not normalized:
        return _not_found(text)

    rows = connection.execute("SELECT team_id, raw_name FROM teams").fetchall()
    exact_matches = [(tid, name) for tid, name in rows if _normalize(name) == normalized]
    if len(exact_matches) == 1:
        tid, name = exact_matches[0]
        return _resolved(text, EntityCandidate(id=tid, display_name=name))
    if len(exact_matches) > 1:
        return _ambiguous(text, [EntityCandidate(id=t, display_name=n) for t, n in sorted(exact_matches)])

    abbrev_names = TEAM_ABBREVIATIONS.get(normalized)
    if abbrev_names is not None:
        by_name = {name: tid for tid, name in rows}
        candidates = [
            EntityCandidate(id=by_name[name], display_name=name) for name in abbrev_names if name in by_name
        ]
        if len(candidates) == 1:
            return _resolved(text, candidates[0])
        if len(candidates) > 1:
            return _ambiguous(text, candidates)

    return _not_found(text)


def resolve_venue(text: str, connection: duckdb.DuckDBPyConnection) -> EntityResolution:
    """Resolve free text to a canonical `venue_id`. Matching order: (1) exact match on
    `display_name` or any `raw_names` entry; (2) an unambiguous substring match against
    `display_name` (e.g. "Chinnaswamy" -> "M Chinnaswamy Stadium"). Does not apply the
    real-world venue-rename aliases documented in `data/external/venue_aliases.csv`
    (e.g. "Feroz Shah Kotla" stays its own venue_id, per the existing Phase 1/3 policy
    of not merging those) -- see docs/DECISIONS.md."""
    normalized = _normalize(text)
    if not normalized:
        return _not_found(text)

    rows = connection.execute("SELECT venue_id, display_name, raw_names, city FROM venues").fetchall()

    exact_matches = []
    for venue_id, display_name, raw_names, city in rows:
        names = [display_name, *(raw_names or [])]
        if any(_normalize(n) == normalized for n in names):
            exact_matches.append((venue_id, display_name, city))
    if len(exact_matches) == 1:
        vid, name, city = exact_matches[0]
        return _resolved(text, EntityCandidate(id=vid, display_name=name, context=city))
    if len(exact_matches) > 1:
        return _ambiguous(
            text, [EntityCandidate(id=v, display_name=n, context=c) for v, n, c in sorted(exact_matches)]
        )

    substring_matches = []
    for venue_id, display_name, _raw_names, city in rows:
        norm_display = _normalize(display_name)
        if normalized in norm_display or norm_display in normalized:
            substring_matches.append((venue_id, display_name, city))
    if len(substring_matches) == 1:
        vid, name, city = substring_matches[0]
        return _resolved(text, EntityCandidate(id=vid, display_name=name, context=city))
    if len(substring_matches) > 1:
        return _ambiguous(
            text, [EntityCandidate(id=v, display_name=n, context=c) for v, n, c in sorted(substring_matches)]
        )

    return _not_found(text)
