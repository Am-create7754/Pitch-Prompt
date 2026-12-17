"""Controlled vocabulary for the NLU layer -- every phrase mapping here is a
deliberate, hand-authored decision, never inferred. Adding a new supported phrasing
means adding an entry here (or a rule in `rules.py`), not teaching the parser to
guess.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Phase language -- maps directly onto the phase text `query_engine.normalize.
# normalize_phase` already validates against `analytics.phases.VALID_PHASES`. No new
# phase boundary is introduced here (per this phase's explicit constraint) -- every
# value on the right is one of "powerplay"/"middle"/"death".
# ---------------------------------------------------------------------------

PHASE_PHRASES: dict[str, str] = {
    "powerplay": "powerplay",
    "power play": "powerplay",
    "middle overs": "middle",
    "middle over": "middle",
    "middle": "middle",
    "death overs": "death",
    "death over": "death",
    "death": "death",
    "last five overs": "death",
    "last 5 overs": "death",
    "last five over": "death",
}
"""Longest phrases first so a substring match (e.g. "death" inside "death overs")
never shadows the more specific one -- `slots.extract_phase` sorts by phrase length
before matching, so insertion order here doesn't matter."""

# ---------------------------------------------------------------------------
# Metric language -- short phrases that resolve to a canonical metric token, which is
# then re-validated by `query_engine.normalize.normalize_metric` against the real
# supported-metric sets. This layer is not the source of truth for what's a valid
# metric -- it only maps common English wording onto the same tokens Phase 5 already
# accepts (including its own alias table for "SR"/"avg"/"eco"/etc.).
# ---------------------------------------------------------------------------

METRIC_PHRASES: dict[str, str] = {
    "strike rate": "strike_rate",
    "batting average": "average",
    "bowling average": "average",
    "average": "average",
    "economy": "economy",
    "economy rate": "economy",
    "runs": "runs",
    "wickets": "wickets",
    "fours": "fours",
    "sixes": "sixes",
    "hundreds": "hundreds",
    "centuries": "hundreds",
    "fifties": "fifties",
    "highest score": "highest_score",
    "dot ball percentage": "dot_ball_percentage",
    "dot percentage": "dot_ball_percentage",
    "dots": "dot_ball_percentage",
}
"""`normalize_metric` (query_engine) does the real validation and its own SR/avg/eco
alias resolution -- these entries just cover multi-word phrases regex extraction needs
recognized as one span before that normalization runs."""

BOWLING_ONLY_METRIC_WORDS = frozenset({"economy", "wickets", "wicket-taking"})
"""Seeing one of these in a phase-stats question is the only signal Phase 6 has for
guessing `stat_type=bowling` instead of the default `batting` -- see `rules.py`
"phase stats" family docstring for why a real position lookup isn't available."""

# ---------------------------------------------------------------------------
# Leaderboard phrase -> (stat_type text, metric) -- deliberately explicit, not a
# generic "best X" -> arbitrary-formula translator. Checked longest-phrase-first.
# Every mapping here is a controlled, documented decision (this phase's "Translate
# vague words such as `best` only when an existing deterministic metric mapping is
# explicitly defined" requirement), not an invented ranking.
# ---------------------------------------------------------------------------

LEADERBOARD_PHRASES: list[tuple[str, str, str, str | None]] = [
    # (phrase, stat_type, metric, implied_phase) -- order matters: longer/more
    # specific first. A phrase that names a phase (e.g. "death") carries it as
    # `implied_phase` so it's resolved *with* the phrase match, before the generic
    # phase-word stripper (`slots.extract_phase`) would otherwise mangle a composite
    # phrase like "best death over hitters" into "best hitters".
    ("best death over hitters", "batting", "strike_rate", "death"),
    ("best death bowler by economy", "bowling", "economy", "death"),
    ("best death bowlers by economy", "bowling", "economy", "death"),
    # "best death(-over) bowlers" with no metric named: economy, the same metric the
    # explicit "... by economy" phrases above already use for death bowling (a
    # documented decision -- docs/DECISIONS.md "Ask works without AI credits"). The
    # default economy qualification (300 legal balls) is applied by the leaderboard.
    ("best death over bowlers", "bowling", "economy", "death"),
    ("best death overs bowlers", "bowling", "economy", "death"),
    ("best death bowlers", "bowling", "economy", "death"),
    ("best death bowler", "bowling", "economy", "death"),
    ("highest death overs strike rate", "batting", "strike_rate", "death"),
    ("highest death over strike rate", "batting", "strike_rate", "death"),
    ("highest death strike rate", "batting", "strike_rate", "death"),
    ("highest death sr", "batting", "strike_rate", "death"),
    ("top wicket takers", "bowling", "wickets", None),
    ("top wicket taker", "bowling", "wickets", None),
    ("most wickets", "bowling", "wickets", None),
    ("leading wicket takers", "bowling", "wickets", None),
    ("leading wicket taker", "bowling", "wickets", None),
    ("leading run scorers", "batting", "runs", None),
    ("leading run scorer", "batting", "runs", None),
    ("highest strike rate", "batting", "strike_rate", None),
    ("best strike rate", "batting", "strike_rate", None),
    ("top strike rate", "batting", "strike_rate", None),
    ("best economy", "bowling", "economy", None),
    ("lowest economy", "bowling", "economy", None),
    ("best bowling economy", "bowling", "economy", None),
    ("highest runs", "batting", "runs", None),
    ("most ipl runs", "batting", "runs", None),
    ("most runs", "batting", "runs", None),
    ("top run scorers", "batting", "runs", None),
    ("top run scorer", "batting", "runs", None),
    ("top scorers", "batting", "runs", None),
    ("top scorer", "batting", "runs", None),
]

# ---------------------------------------------------------------------------
# Unsupported analytical concepts -- recognized well enough to name what's missing,
# never silently guessed at. Every future addition here should stay a real, named
# concept (typically match-intelligence, Phase 5-of-ROADMAP.md territory) rather than
# a catch-all.
# ---------------------------------------------------------------------------

UNSUPPORTED_CONCEPTS: dict[str, str] = {
    "clutch": "no deterministic definition of \"clutch\" performance exists yet",
    # "momentum"/"turning point"/"partnership"/"collapse"/"pressure" were listed here
    # through Phase 7 as not-yet-implemented -- all five are now genuinely supported
    # (Phase 8's match_intelligence, Phase 9's investigation family) and were removed
    # from this list; see docs/DECISIONS.md "Phase 9: stale unsupported-concept
    # keywords removed." A question using one of these words that doesn't match any
    # recognized pattern still falls through to MALFORMED (or the AI route), which is
    # correct -- it's no longer a *named*, confirmed-absent capability.
    "why did": "causal match explanations are not implemented (match intelligence, future phase)",
    "why does": "causal match explanations are not implemented (match intelligence, future phase)",
    "why was": "causal match explanations are not implemented (match intelligence, future phase)",
    "why is": "causal match explanations are not implemented (match intelligence, future phase)",
    "why has": "causal match explanations are not implemented (match intelligence, future phase)",
    "underrated": "\"underrated\" has no deterministic definition",
    "greatest of all time": "\"greatest ever\" has no deterministic definition",
    "goat": "\"GOAT\" has no deterministic definition",
}

# ---------------------------------------------------------------------------
# Hinglish controlled vocabulary -- a small, fixed set of marker words used only to
# (a) decide whether to try the Hinglish rules in `rules.py` at all, and (b) as
# literal tokens inside those rules' regexes. Not a translator: no attempt is made to
# handle Hindi grammar/word order beyond the exact phrasings this phase lists.
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Team nickname/city words -> the abbreviation `resolution.TEAM_ABBREVIATIONS`
# already understands. `resolution.resolve_team` only does exact-name and
# abbreviation matching (no substring matching, unlike venues) -- "Chennai" alone
# doesn't exactly match "Chennai Super Kings". This is a text normalization aid
# (the same pattern as `query_engine.normalize.METRIC_ALIASES`), not a second
# resolver: it maps a common city word onto the exact abbreviation string Phase 5's
# real resolver already accepts, and still defers entirely to Phase 5 for the actual
# id lookup (including staying correctly AMBIGUOUS for "bangalore"/"delhi", whose
# abbreviations span more than one historical franchise).
# ---------------------------------------------------------------------------

TEAM_NICKNAME_WORDS: dict[str, str] = {
    "chennai": "csk",
    "mumbai": "mi",
    "kolkata": "kkr",
    "hyderabad": "srh",
    "rajasthan": "rr",
    "gujarat": "gt",
    "lucknow": "lsg",
    "punjab": "pbks",
    "bangalore": "rcb",
    "bengaluru": "rcb",
    "delhi": "dc",
}

HINGLISH_MARKERS = frozenset(
    {"ne", "kitne", "banaye", "kaisa", "karta", "hai", "ko", "sabse", "zyada", "kis", "kiya", "aur", "karo", "ke", "batao", "me"}
)
