"""Generic slot extraction shared across question families: season, phase, top-N
limit, minimum-sample qualification, and simple numeric thresholds. Each extractor
returns `(value, remaining_text)` -- the matched span is removed from the text so
family-specific rules in `rules.py` match against a cleaner remainder, and extraction
order (qualification/limit/phase/season, each removed before the next runs) means
these never fight over the same words.

Nothing here talks to a database or resolves an entity -- these are pure text/regex
operations over the small set of controlled tokens in `vocab.py`, consistent with this
phase's performance constraint (no dataset scan).
"""

from __future__ import annotations

import re

from ipl_intelligence.nlu.vocab import METRIC_PHRASES, PHASE_PHRASES

_SEASON_RE = re.compile(r"\b(19|20)\d{2}\b")
_LIMIT_RE = re.compile(r"\btop[\s-]*(\d+)\b")
_QUALIFICATION_RE = re.compile(r"\b(?:with\s+)?(?:minimum|min|at least)\s+(\d+)\s*(balls?|innings?|wickets?)?\b")

# "100+", "scored 100+", "100 or more", "4 or more wickets", "above 200", "400+ aggregate"
_PLUS_THRESHOLD_RE = re.compile(r"\b(\d+)\s*\+")
_OR_MORE_RE = re.compile(r"\b(\d+)\s+or\s+more\b")
_ABOVE_RE = re.compile(r"\babove\s+(\d+)\b")

_PHASE_PATTERN = re.compile(
    "|".join(re.escape(p) for p in sorted(PHASE_PHRASES, key=len, reverse=True))
)
_METRIC_PATTERN = re.compile(
    "|".join(re.escape(p) for p in sorted(METRIC_PHRASES, key=len, reverse=True))
)


def extract_phase(text: str) -> tuple[str | None, str]:
    """Returns (canonical phase text or None, text with the matched phrase removed).
    Longest phrase wins (`PHASE_PHRASES` sorted by length) so "death overs" isn't
    partially matched as bare "death" leaving a dangling "overs" behind."""
    match = _PHASE_PATTERN.search(text)
    if match is None:
        return None, text
    phrase = match.group(0)
    return PHASE_PHRASES[phrase], (text[: match.start()] + text[match.end() :]).strip()


def extract_season(text: str) -> tuple[str | None, str]:
    """A bare 4-digit year (2000-2099) anywhere in the text -- `query_engine.normalize.
    normalize_season` does the real existence check against the dataset; this only
    extracts the candidate token."""
    match = _SEASON_RE.search(text)
    if match is None:
        return None, text
    return match.group(0), (text[: match.start()] + text[match.end() :]).strip()


def extract_limit(text: str) -> tuple[int | None, str]:
    """"top 5" / "top-10" -> 5 / 10."""
    match = _LIMIT_RE.search(text)
    if match is None:
        return None, text
    return int(match.group(1)), (text[: match.start()] + text[match.end() :]).strip()


def extract_min_sample_size(text: str) -> tuple[int | None, str]:
    """"minimum 200 balls" / "min 300 balls" / "at least 50 innings" -> 200 / 300 / 50.
    The unit word (balls/innings/wickets) is descriptive only -- `registry.
    _qualification_for` already picks the right `Qualification` dimension from the
    operation's `stat_type`, so it isn't threaded through separately here."""
    match = _QUALIFICATION_RE.search(text)
    if match is None:
        return None, text
    return int(match.group(1)), (text[: match.start()] + text[match.end() :]).strip()


def extract_threshold(text: str) -> tuple[int | None, str]:
    """A single numeric threshold from one of the record-search phrasings this phase
    lists: "100+", "100 or more", "above 100", "4 or more wickets". Tries the most
    specific pattern first; returns the first match found (record-search questions in
    this phase's examples never combine more than one threshold phrasing)."""
    for pattern in (_OR_MORE_RE, _ABOVE_RE, _PLUS_THRESHOLD_RE):
        match = pattern.search(text)
        if match is not None:
            return int(match.group(1)), (text[: match.start()] + text[match.end() :]).strip()
    return None, text


def extract_metric_phrase(text: str) -> tuple[str | None, str]:
    """Longest `METRIC_PHRASES` entry present anywhere in `text` -> its canonical
    token, with the matched phrase removed. `query_engine.normalize.normalize_metric`
    still does the real validation when/if this value is attached to a
    `StructuredQuery` -- this only recognizes the phrase span."""
    match = _METRIC_PATTERN.search(text)
    if match is None:
        return None, text
    return METRIC_PHRASES[match.group(0)], (text[: match.start()] + text[match.end() :]).strip()


_FILLER_TOKENS = frozenset(
    {
        "how", "did", "does", "has", "do", "is", "was",
        "perform", "performed", "performs", "performance",
        "record", "stats", "career", "the", "of", "for", "in", "at",
    }
)
"""Deliberately excludes "a"/"an" (Phase 12 fix -- see docs/DECISIONS.md "Phase 12"):
every real Cricsheet player uses a single- or multi-letter first-initial + surname
display name, and 28 real IPL players in this dataset have the initial "A" (e.g. "A
Kumble", "A Mishra", "A Nehra") -- stripping a leading "a" as the English article
silently reduced every one of them to a bare surname, spuriously turning an
unambiguous, correctly-disambiguated name (Cricsheet's own initial+surname
convention exists precisely to disambiguate same-surname players) into a false
AMBIGUOUS_PLAYER result whenever that surname is shared. No real supported phrasing
in `tests/unit/test_nlu_rules.py` relies on stripping a literal leading/trailing "a"/
"an" from an extracted name/team/metric span -- `strip_fillers` is only ever applied
to an already-isolated entity span (see its call sites in `rules.py`), never a full
sentence, so this is safe to drop."""


def strip_fillers(text: str) -> str:
    """Removes leading/trailing filler words (never from the middle, so a real name
    is never touched) -- e.g. "how did kohli perform" -> "kohli"."""
    tokens = text.split()
    while tokens and tokens[0] in _FILLER_TOKENS:
        tokens.pop(0)
    while tokens and tokens[-1] in _FILLER_TOKENS:
        tokens.pop()
    return " ".join(tokens)


def collapse_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()
