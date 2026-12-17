"""Deterministic natural-language -> `CricketQuery` parsing (brief section 8, tier 1).
No AI call, no database access.

A small compositional grammar rather than a list of fixed sentences:

  1. normalize the text (case, punctuation, "strike-rate" -> "strike rate", ...);
  2. strip a leading command ("find", "show me all", "which", ...);
  3. extract scope SLOTS wherever they appear -- a Detective pattern phrase, dates /
     season, phase, innings role ("while chasing"), opponent ("against MI"), team
     (vocabulary: abbreviations, names, city nicknames), venue ("at Wankhede"),
     player ("innings by Kohli"), limit ("top 5"), sort ("sorted by runs");
  4. recognize the TARGET noun, which may imply conditions ("successful 180+
     chases" -> chase_successful = true, target_runs >= 180);
  5. parse every remaining clause (split on and / but / commas) with one generic
     comparison grammar over the registry's field vocabulary ("economy below 8",
     "at least 100 runs", "took 5+ wickets", "4 wickets fell before 50", "was below
     100 strike rate after 20 balls", "and won", ...).

If ANY meaningful word is left unexplained, the parser declines (`None`) rather than
guess -- the caller then reports "could not interpret" or tries the AI-assisted
parser. Every query produced here still goes through `validator.validate_query`
(brief section 8: "AST MUST PASS THE SAME VALIDATOR"); entity text is resolved
against the dataset only at execution time.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ipl_intelligence.search.model import Checkpoint, ComparisonOp, Condition, CricketQuery, SearchTarget, SortSpec
from ipl_intelligence.search.patterns import PATTERN_PHRASE_MAP

# ---------------------------------------------------------------------------
# Vocabulary
# ---------------------------------------------------------------------------

UNSUPPORTED_SEARCH_CONCEPTS: dict[str, str] = {
    r"\bspinners?\b|\bspin bowl(?:ers?|ing)\b|\bleg[- ]?spinners?\b|\boff[- ]?spinners?\b": "the dataset has no bowling-style data, so spinners can't be told apart from other bowlers",
    r"\bpacers?\b|\bfast bowlers?\b|\bseamers?\b|\bquicks\b|\bpace bowl(?:ers?|ing)\b": "the dataset has no bowling-style data, so pace bowlers can't be told apart from other bowlers",
    r"\bleft[- ]arm(?:ers?)?\b|\bright[- ]arm(?:ers?)?\b|\bleft[- ]handed\b|\bright[- ]handed\b|\bleft[- ]handers?\b": "the dataset has no batting/bowling handedness data",
    r"\bwagon wheel\b|\bshot direction\b|\bpitch map\b|\bline and length\b|\bwhere (?:the ball|he) (?:pitched|hit)\b": "Cricsheet has no shot-direction or pitch-position data (CLAUDE.md rule 16)",
    r"\byorkers?\b|\bbouncers?\b|\bslower balls?\b|\bgooglys?\b|\bcover drives?\b|\bpull shots?\b|\bsweeps?\b": "the dataset records outcomes, not delivery or shot types",
    r"\bwin probability\b|\bwin prob\b|\bwin predictor\b|\bchances? of winning\b": "win probability isn't computed -- only measurable chase state (runs required, required rate, wickets) is (CLAUDE.md rule 17)",
    r"\bmomentum\b": "\"momentum\" has no deterministic definition -- try a Detective pattern like a pressure spike or acceleration",
    r"\bclutch\b|\bchokers?\b|\bchoked\b|\bunderrated\b|\boverrated\b|\bgoat\b|\bgreatest\b|\bmost valuable\b|\bimpact players?\b": "subjective judgments have no deterministic definition in this dataset",
    r"\bcaptains?\b|\bcaptaincy\b|\bwicket[- ]?keepers?\b|\bkeepers?\b|\ball[- ]?rounders?\b|\bopeners?\b|\bfinishers?\b|\bmiddle[- ]order\b|\btop[- ]order\b": "player roles (captain, keeper, opener, finisher, ...) aren't recorded as searchable attributes",
    r"\bcatches\b|\bstumpings?\b|\bfielders?\b|\bfielding\b": "fielding statistics aren't part of Universal Search yet",
    r"\bweather\b|\bdew\b|\btoss\b|\bcrowd\b|\battendance\b|\bpitch report\b|\bumpires?\b": "that information isn't part of the searchable dataset",
}

_TEAM_ABBREVIATIONS = ("csk", "mi", "kkr", "srh", "rr", "gt", "lsg", "dd", "kxip", "pbks", "gl", "pw", "rps", "rcb", "dc")
_TEAM_WORDS: dict[str, str] = {
    **{a: a for a in _TEAM_ABBREVIATIONS},
    "chennai super kings": "Chennai Super Kings", "mumbai indians": "Mumbai Indians", "kolkata knight riders": "Kolkata Knight Riders",
    "sunrisers hyderabad": "Sunrisers Hyderabad", "rajasthan royals": "Rajasthan Royals", "gujarat titans": "Gujarat Titans",
    "lucknow super giants": "Lucknow Super Giants", "delhi daredevils": "Delhi Daredevils", "delhi capitals": "Delhi Capitals",
    "kings xi punjab": "Kings XI Punjab", "punjab kings": "Punjab Kings", "gujarat lions": "Gujarat Lions", "pune warriors": "Pune Warriors",
    "rising pune supergiants": "Rising Pune Supergiants", "rising pune supergiant": "Rising Pune Supergiant",
    "royal challengers bangalore": "Royal Challengers Bangalore", "royal challengers bengaluru": "Royal Challengers Bengaluru",
    "deccan chargers": "Deccan Chargers", "kochi tuskers kerala": "Kochi Tuskers Kerala",
    # city/nickname words -> the abbreviation Phase 5's resolver already understands
    # (same mapping as nlu.vocab.TEAM_NICKNAME_WORDS, plus franchise nicknames)
    "chennai": "csk", "mumbai": "mi", "kolkata": "kkr", "hyderabad": "srh", "rajasthan": "rr", "gujarat": "gt",
    "lucknow": "lsg", "punjab": "pbks", "bangalore": "rcb", "bengaluru": "rcb", "delhi": "dc",
    "super kings": "csk", "knight riders": "kkr", "sunrisers": "srh", "royal challengers": "rcb", "daredevils": "dd",
    "super giants": "lsg",
}
_TEAM_ALT = "|".join(re.escape(k) for k in sorted(_TEAM_WORDS, key=len, reverse=True))

# Field phrases -> canonical registry names ("balls" is resolved per target below).
_FIELD_PHRASES: dict[str, str] = {
    "runs conceded": "runs_conceded", "runs given": "runs_conceded",
    "strike rate": "strike_rate", "strike-rate": "strike_rate", "sr": "strike_rate", "batting strike rate": "strike_rate", "bowling strike rate": "strike_rate",
    "economy rate": "economy", "economy": "economy", "econ": "economy", "eco": "economy",
    "batting average": "average", "bowling average": "average", "average": "average", "avg": "average",
    "required run rate": "required_run_rate", "required rate": "required_run_rate", "asking rate": "required_run_rate", "rrr": "required_run_rate",
    "runs required": "runs_required", "runs needed": "runs_required",
    "chase target": "target_runs", "targets": "target_runs", "target": "target_runs",
    "balls faced": "balls_faced", "balls bowled": "legal_balls", "legal balls": "legal_balls", "deliveries": "balls", "balls": "balls", "ball": "balls",
    "innings total": "runs", "totals": "runs", "total": "runs", "scores": "runs", "score": "runs", "runs": "runs", "run": "runs",
    "wickets": "wickets", "wicket": "wickets", "wkts": "wickets",
    "dismissals": "dismissals", "fours": "fours", "sixes": "sixes", "centuries": "hundreds", "hundreds": "hundreds",
    "fifties": "fifties", "half centuries": "fifties", "innings": "innings", "matches": "matches", "games": "matches",
}
_FIELD_ALT = "|".join(re.escape(k) for k in sorted(_FIELD_PHRASES, key=len, reverse=True))

_VERB_FIELDS: dict[str, str] = {
    "scored": "runs", "scoring": "runs", "made": "runs", "making": "runs", "posted": "runs", "posting": "runs",
    "took": "wickets", "taking": "wickets", "picked up": "wickets", "claimed": "wickets",
    "conceded": "runs_conceded", "conceding": "runs_conceded", "gave away": "runs_conceded", "giving away": "runs_conceded",
    "faced": "balls_faced", "facing": "balls_faced", "bowled": "legal_balls", "bowling": "legal_balls",
    "struck at": "strike_rate", "striking at": "strike_rate", "hit": "runs", "hitting": "runs",
    "chased": "target_runs", "chasing down": "target_runs", "chasing": "target_runs",
    "lost": "wickets", "losing": "wickets",
    "dismissed": "dismissals", "got out": "dismissals",
}
_VERB_ALT = "|".join(re.escape(k) for k in sorted(_VERB_FIELDS, key=len, reverse=True))

_NUM = r"\d+(?:\.\d+)?"
_GTE_WORDS = r"at least|no fewer than|no less than|minimum of|minimum|min|>=|a minimum of"
_GT_WORDS = r"more than|greater than|higher than|over|above|exceeding|>"
_LTE_WORDS = r"at most|no more than|maximum of|maximum|max|<=|up to"
_LT_WORDS = r"less than|fewer than|lower than|under|below|<"
_EQ_WORDS = r"exactly|equal to|=|of"

_FILLER = frozenset({
    "a", "an", "the", "team", "teams", "side", "sides", "they", "their", "it", "its", "he", "she", "his", "her", "them",
    "was", "were", "is", "are", "had", "have", "has", "been", "be", "that", "which", "who", "whose", "where", "with", "when",
    "in", "of", "ipl", "all", "any", "every", "while", "still", "did", "do", "does", "there", "some", "one", "ones", "those",
    "these", "by", "for", "me", "us", "please", "cases", "instances", "examples", "times", "ever", "both",
    "finished", "ended", "finishing", "ending",
})

# ---------------------------------------------------------------------------
# Targets (noun phrases). Order matters: longest/most specific first.
# ---------------------------------------------------------------------------


@dataclass
class _Target:
    target: SearchTarget
    role: str | None = None
    innings: int | None = None
    conditions: list[Condition] = field(default_factory=list)
    default_field: str | None = None
    """The field a bare number attaches to ("chases above 180" -> target_runs)."""


def _gte(field_name: str, value) -> Condition:
    return Condition(field=field_name, op=ComparisonOp.GTE, value=value)


_TARGET_NOUNS: list[tuple[str, callable]] = [
    (r"successful (?:run )?chases?|chases? that (?:succeeded|were successful|were completed)|completed chases?|won chases?",
     lambda: _Target(SearchTarget.MATCH, innings=2, conditions=[Condition(field="chase_successful", op=ComparisonOp.EQ, value=True)], default_field="target_runs")),
    (r"(?:failed|unsuccessful|lost) (?:run )?chases?|chases? that failed",
     lambda: _Target(SearchTarget.MATCH, innings=2, conditions=[Condition(field="chase_successful", op=ComparisonOp.EQ, value=False)], default_field="target_runs")),
    (r"(?:run )?chases?", lambda: _Target(SearchTarget.MATCH, innings=2, default_field="target_runs")),
    (r"team innings|team totals?|innings totals?|team scores?|totals", lambda: _Target(SearchTarget.TEAM_INNINGS, default_field="runs")),
    (r"teams?", lambda: _Target(SearchTarget.TEAM_INNINGS, default_field="runs")),
    (r"matches|match|games|game|fixtures", lambda: _Target(SearchTarget.MATCH, default_field="runs")),
    (r"(?:century|hundred|100[- ]run) (?:partnerships?|stands?)", lambda: _Target(SearchTarget.PARTNERSHIP, conditions=[_gte("runs", 100)], default_field="runs")),
    (r"(?:fifty|50[- ]run) (?:partnerships?|stands?)", lambda: _Target(SearchTarget.PARTNERSHIP, conditions=[_gte("runs", 50)], default_field="runs")),
    (r"partnerships?|stands?", lambda: _Target(SearchTarget.PARTNERSHIP, default_field="runs")),
    (r"(?:five|5)[- ]?(?:wicket hauls?|wicket innings|fors?)|fifers?",
     lambda: _Target(SearchTarget.PLAYER_INNINGS, role="bowling", conditions=[_gte("wickets", 5)], default_field="wickets")),
    (r"(?:four|4)[- ]?(?:wicket hauls?|fors?)", lambda: _Target(SearchTarget.PLAYER_INNINGS, role="bowling", conditions=[_gte("wickets", 4)], default_field="wickets")),
    (r"(?:bowling )?spells?|bowling innings|bowling figures|bowling performances?",
     lambda: _Target(SearchTarget.PLAYER_INNINGS, role="bowling", default_field="wickets")),
    (r"centuries|century|hundreds|tons", lambda: _Target(SearchTarget.PLAYER_INNINGS, role="batting", conditions=[_gte("runs", 100)], default_field="runs")),
    (r"fifties|half[- ]centuries|50s",
     lambda: _Target(SearchTarget.PLAYER_INNINGS, role="batting", conditions=[Condition(field="runs", op=ComparisonOp.BETWEEN, value=50, value2=99)], default_field="runs")),
    (r"(?:individual |batting )?innings|knocks?|individual scores?|batting performances?",
     lambda: _Target(SearchTarget.PLAYER_INNINGS, role="batting", default_field="runs")),
    (r"batters|batsmen|batsman|batter|batting players|hitters", lambda: _Target(SearchTarget.BATTER, role="batting", default_field="runs")),
    (r"bowlers|bowler", lambda: _Target(SearchTarget.BOWLER, role="bowling", default_field="wickets")),
    (r"match-?ups?|head[- ]to[- ]heads?|batter vs bowler (?:match-?ups?|pairs?)", lambda: _Target(SearchTarget.MATCHUP, default_field="runs")),
]


# ---------------------------------------------------------------------------
# Normalization + slot extraction
# ---------------------------------------------------------------------------


def _normalize(text: str) -> str:
    t = text.strip().lower().replace("’", "'").replace("‘", "'")
    t = t.replace("≥", " >= ").replace("≤", " <= ").replace("—", " ").replace("–", "-")
    t = re.sub(r"[?!.;]+$", "", t)
    t = re.sub(r"\bstrike-rate\b", "strike rate", t)
    t = re.sub(r"\brun-rate\b", "run rate", t)
    t = re.sub(r"\bwkts?\b", "wickets", t)
    t = re.sub(r"\bs/r\b", "sr", t)
    t = re.sub(r"(\d)\s*\+", r"\1+", t)
    t = re.sub(r"\b(\d+)\s*plus\b", r"\1+", t)
    t = re.sub(r"\bthe ipl\b|\bipl\b", " ", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip()


def detect_unsupported(question: str) -> str | None:
    """A recognized concept the dataset genuinely can't answer -> an honest reason
    (never sent to the AI parser, which could only guess)."""
    text = _normalize(question)
    for pattern, reason in UNSUPPORTED_SEARCH_CONCEPTS.items():
        if re.search(pattern, text):
            return f"Not searchable: {reason}."
    return None


_LEAD_RE = re.compile(
    r"^(?:please\s+|can you\s+|could you\s+|i want to\s+|i'd like to\s+)*"
    r"(?:find|show|list|search(?:\s+for)?|get|give|fetch|display|look for|look up|which|what)\b\s*"
    r"(?:me\s+|us\s+)?(?:all\s+(?:the\s+)?|the\s+|any\s+|every\s+|some\s+)?(?:ipl\s+)?"
)


@dataclass
class _Slots:
    team: str | None = None
    opponent: str | None = None
    venue: str | None = None
    player: str | None = None
    season: str | None = None
    date_from: str | None = None
    date_to: str | None = None
    phase: str | None = None
    innings: int | None = None
    pattern: str | None = None
    limit: int | None = None
    sort: SortSpec | None = None


def _cut(text: str, m: re.Match) -> str:
    return re.sub(r"\s+", " ", (text[: m.start()] + " " + text[m.end():])).strip()


_YEAR = r"(20[0-3]\d)"


def _extract_dates(text: str, slots: _Slots) -> str:
    patterns: list[tuple[str, callable]] = [
        (rf"\b(?:between|from)\s+{_YEAR}\s+(?:and|to|-)\s+{_YEAR}\b",
         lambda m: {"date_from": f"{m.group(1)}-01-01", "date_to": f"{m.group(2)}-12-31"}),
        (rf"\b(?:after|post)\s+(?:the\s+)?{_YEAR}(?:\s+season)?\b", lambda m: {"date_from": f"{int(m.group(1)) + 1}-01-01"}),
        (rf"\b(?:since|from)\s+(?:the\s+)?{_YEAR}(?:\s+season)?(?:\s+onwards?)?\b", lambda m: {"date_from": f"{m.group(1)}-01-01"}),
        (rf"\b(?:before|prior to|pre)\s+(?:the\s+)?{_YEAR}(?:\s+season)?\b", lambda m: {"date_to": f"{int(m.group(1)) - 1}-12-31"}),
        (rf"\b(?:up to|until|till|through)\s+(?:the\s+)?{_YEAR}(?:\s+season)?\b", lambda m: {"date_to": f"{m.group(1)}-12-31"}),
        (rf"\b(?:in|during|of|for)\s+(?:the\s+)?{_YEAR}(?:/\d{{2}})?(?:\s+season|\s+edition)?\b", lambda m: {"season": m.group(1)}),
        (rf"\b(?:the\s+)?{_YEAR}(?:/\d{{2}})?\s+(?:season|edition)\b", lambda m: {"season": m.group(1)}),
    ]
    for pattern, apply in patterns:
        while (m := re.search(pattern, text)) is not None:
            for k, v in apply(m).items():
                setattr(slots, k, v)
            text = _cut(text, m)
    return text


_PHASE_RE = re.compile(r"\b(?:in\s+the\s+|during\s+the\s+|at\s+the\s+|in\s+)?(death(?:[- ]overs?)?|powerplay|power[- ]play|middle[- ]overs?)\b")


def _extract_phase(text: str, slots: _Slots) -> str:
    m = _PHASE_RE.search(text)
    if m:
        word = m.group(1)
        slots.phase = "death" if word.startswith("death") else ("powerplay" if word.startswith("power") else "middle")
        text = _cut(text, m)
    return text


_INNINGS_ROLE = [
    (r"\b(?:while|when)\s+chasing\b|\bbatting\s+second\b|\b(?:in\s+the\s+)?(?:second|2nd)\s+innings\b", 2),
    (r"\b(?:while|when)\s+(?:defending|setting a target|batting first)\b|\bbatting\s+first\b|\b(?:in\s+the\s+)?(?:first|1st)\s+innings\b|\bdefending\b", 1),
]


def _extract_innings_role(text: str, slots: _Slots) -> str:
    for pattern, innings in _INNINGS_ROLE:
        m = re.search(pattern, text)
        if m:
            slots.innings = innings
            text = _cut(text, m)
    return text


def _extract_pattern(text: str, slots: _Slots) -> str:
    for phrase, pattern in sorted(PATTERN_PHRASE_MAP.items(), key=lambda kv: -len(kv[0])):
        m = re.search(rf"\b(?:(?:with|had|having|featuring|involving|there was|there were|showing)\s+)?(?:an?\s+)?{re.escape(phrase)}\b", text)
        if m:
            slots.pattern = pattern.value
            return _cut(text, m)
    return text


def _team_value(word: str) -> str:
    return _TEAM_WORDS[word]


def _extract_teams(text: str, slots: _Slots) -> str:
    m = re.search(rf"\b(?:against|vs\.?|versus|v)\s+(?:the\s+)?({_TEAM_ALT})\b", text)
    if m:
        slots.opponent = _team_value(m.group(1))
        text = _cut(text, m)
    m = re.search(rf"\b(?:(?:for|by|of|from|involving|featuring)\s+(?:the\s+)?)?({_TEAM_ALT})(?:'s?)?(?:\s+only)?\b", text)
    if m:
        slots.team = _team_value(m.group(1))
        text = _cut(text, m)
    return text


_VENUE_STOP = r"(?=\s+(?:in|during|after|since|before|between|with|where|that|and|for|against|while|when|who|which|batting|chasing|sorted|top)\b|$|,)"
_VENUE_RE = re.compile(rf"\b(?:at|in)\s+(?:the\s+)?(?!least\b|most\b|over\b|a\b|an\b|the death\b|death\b|powerplay\b|which\b|what\b)(?P<venue>[a-z][a-z .'-]*?(?:stadium|ground|oval|park|gardens|garden|wankhede|chinnaswamy|chepauk|eden|kotla|brabourne|narendra modi|motera|mohali|dharamsala|sharjah|dubai|abu dhabi))" + _VENUE_STOP)
_AT_VENUE_RE = re.compile(rf"\bat\s+(?:the\s+)?(?!least\b|most\b|over\b|a\b|an\b|the death\b|death\b|powerplay\b)(?P<venue>[a-z][a-z .'-]{{2,60}}?)" + _VENUE_STOP)


def _extract_venue(text: str, slots: _Slots) -> str:
    m = _VENUE_RE.search(text) or _AT_VENUE_RE.search(text)
    if m:
        slots.venue = m.group("venue").strip()
        text = _cut(text, m)
    return text


_NAME = r"[a-z][a-z.' -]*?[a-z.]"
_PLAYER_NOUN = r"innings|knocks?|centuries|hundreds|fifties|spells?|partnerships?|stands?|scores?|performances?"


def _extract_player(text: str, slots: _Slots) -> str:
    m = re.search(rf"\b(?P<noun>{_PLAYER_NOUN})\s+(?:by|of|from|involving|featuring)\s+(?P<name>{_NAME})(?=\s+(?:with|where|that|in|during|after|since|before|between|against|at|when|while|who|which|and|sorted|top)\b|$|,)", text)
    if m:
        slots.player = m.group("name").strip()
        # keep the noun (it's the target), drop only "by <name>"
        return re.sub(r"\s+", " ", text[: m.start("noun")] + m.group("noun") + text[m.end():]).strip()
    m = re.match(rf"^(?P<name>{_NAME})(?:'s|s')?\s+(?P<noun>(?:batting\s+|bowling\s+)?(?:{_PLAYER_NOUN}))\b", text)
    if m and not re.match(rf"^(?:{_TEAM_ALT}|successful|failed|unsuccessful|team|individual|batting|bowling|century|fifty|five|four|\d)", m.group("name")):
        slots.player = m.group("name").strip()
        return (m.group("noun") + text[m.end():]).strip()
    return text


def _extract_limit_sort(text: str, slots: _Slots) -> str:
    m = re.search(r"\b(?:top|first|only)\s+(\d{1,3})\b(?!\s*(?:overs?|balls?|runs?|wickets?|innings))", text)
    if m:
        slots.limit = int(m.group(1))
        text = _cut(text, m)
    m = re.search(rf"\b(?:sorted|sort|ordered|order|ranked|rank)\s+by\s+(?:the\s+)?(?:highest\s+|lowest\s+)?(?P<field>{_FIELD_ALT}|pattern strength|strength)(?:\s+(?P<dir>asc|ascending|desc|descending|highest first|lowest first))?\b", text)
    if m:
        f = m.group("field")
        name = "pattern_strength" if f in ("pattern strength", "strength") else _FIELD_PHRASES[f]
        direction = "asc" if (m.group("dir") or "").startswith(("asc", "lowest")) or " lowest " in f" {m.group(0)} " else "desc"
        slots.sort = SortSpec(field=name, direction=direction)
        text = _cut(text, m)
    return text


# ---------------------------------------------------------------------------
# Clause grammar
# ---------------------------------------------------------------------------


def _num(s: str):
    return float(s) if "." in s else int(s)


def _resolve_field(phrase_field: str, target: _Target) -> str:
    if phrase_field != "balls":
        if phrase_field == "runs" and target.role == "bowling":
            return "runs_conceded"
        return phrase_field
    if target.target == SearchTarget.MATCHUP:
        return "balls"
    if target.role == "bowling" or target.target in (SearchTarget.BOWLER, SearchTarget.PARTNERSHIP):
        return "legal_balls"
    return "balls_faced"


def _op_for(word: str) -> ComparisonOp:
    for words, op in ((_GTE_WORDS, ComparisonOp.GTE), (_GT_WORDS, ComparisonOp.GT), (_LTE_WORDS, ComparisonOp.LTE), (_LT_WORDS, ComparisonOp.LT), (_EQ_WORDS, ComparisonOp.EQ)):
        if re.fullmatch(words, word):
            return op
    raise ValueError(word)


_CMP = rf"(?P<cmp>{_GTE_WORDS}|{_GT_WORDS}|{_LTE_WORDS}|{_LT_WORDS}|{_EQ_WORDS})"
_SUFFIX_CMP = r"(?P<suffix>\+|\s+or more|\s+or above|\s+and above|\s+or higher|\s+or less|\s+or fewer|\s+or below|\s+and below)?"


def _suffix_op(suffix: str | None, default: ComparisonOp) -> ComparisonOp:
    if not suffix:
        return default
    suffix = suffix.strip()
    if suffix in ("+", "or more", "or above", "and above", "or higher"):
        return ComparisonOp.GTE
    return ComparisonOp.LTE


_CHECKPOINT_SUFFIX = (
    r"(?:\s+(?:after|in|within|off|from|by the end of)\s+(?:the\s+)?(?:first\s+)?(?P<balls>\d+)\s+balls?(?:\s+faced)?"
    r"|\s+(?:after|in|within|by the end of|at the end of|by)\s+(?:the\s+)?(?:first\s+)?(?P<overs>\d+)\s+overs?"
    r"|\s+(?:after|at|by|at the end of)\s+over\s+(?P<over_n>\d+)"
    r"|\s+(?:in|during)\s+the\s+powerplay(?P<pp>))?"
)


def _checkpoint_from(m: re.Match) -> Checkpoint | None:
    gd = m.groupdict()
    if gd.get("balls"):
        return Checkpoint(after_balls=int(gd["balls"]))
    if gd.get("overs"):
        return Checkpoint(after_over=int(gd["overs"]) - 1)
    if gd.get("over_n"):
        return Checkpoint(after_over=int(gd["over_n"]) - 1)
    if gd.get("pp") is not None and "powerplay" in m.group(0):
        return Checkpoint(after_over=5)
    return None


def _clause_patterns():
    field = rf"(?P<field>{_FIELD_ALT})"
    verb = rf"(?P<verb>{_VERB_ALT})"
    num = rf"(?P<num>{_NUM})"
    return [
        # "4 wickets fell before 50" / "lost 3 wickets before reaching 50" / "3 down before 50"
        ("wkts_before", re.compile(
            rf"^(?:(?:lost|losing)\s+)?(?:(?P<cmp>{_GTE_WORDS}|{_GT_WORDS}|{_LTE_WORDS}|{_LT_WORDS}|exactly)\s+)?(?P<num>\d+){_SUFFIX_CMP}\s+(?:wickets?\s+)?"
            r"(?:fell|down|were lost|had fallen|went down|gone|lost|fall)?\s*before\s+(?:reaching\s+|the score reached\s+|they reached\s+|scoring\s+)?(?P<score>\d+)(?:\s+runs)?$")),
        # "needed 50+ (runs) after 15 overs" / "needed 30 off the last 3 overs"
        ("needed_last", re.compile(rf"^(?:needed|required|needing|requiring)\s+(?:(?P<cmp>{_GTE_WORDS}|{_GT_WORDS}|{_LTE_WORDS}|{_LT_WORDS})\s+)?(?P<num>\d+){_SUFFIX_CMP}(?:\s+runs)?\s+(?:off|from|in)\s+the\s+(?:last|final)\s+(?P<last>\d+)\s+overs?$")),
        ("needed_after", re.compile(rf"^(?:needed|required|needing|requiring)\s+(?:(?P<cmp>{_GTE_WORDS}|{_GT_WORDS}|{_LTE_WORDS}|{_LT_WORDS})\s+)?(?P<num>\d+){_SUFFIX_CMP}(?:\s+runs)?(?:\s+(?:after|at the end of)\s+(?:(?P<overs>\d+)\s+overs?|over\s+(?P<over_n>\d+)))$")),
        # "required rate crossed/reached/went above 12 (after 10 overs)"
        ("rrr", re.compile(rf"^(?:the\s+)?(?:required run rate|required rate|asking rate|rrr)\s+(?:crossed|reached|hit|went (?:above|over|past)|rose (?:above|past|to)|climbed (?:above|to)|was|of|exceeded|(?P<cmp>{_GTE_WORDS}|{_GT_WORDS}|{_LTE_WORDS}|{_LT_WORDS}))\s+(?P<num>{_NUM}){_SUFFIX_CMP}"
                            rf"(?:\s+(?:after|at the end of|at)\s+(?:(?P<overs>\d+)\s+overs?|over\s+(?P<over_n>\d+)))?$")),
        # "was below 100 strike rate after 20 balls"  (cmp num field [checkpoint])
        ("cmp_num_field", re.compile(rf"^(?:{verb}\s+)?{_CMP}\s+{num}{_SUFFIX_CMP}\s+{field}{_CHECKPOINT_SUFFIX}$")),
        # "100+ runs", "5 or more wickets", "30 balls" (num field)
        ("num_field", re.compile(rf"^(?:{verb}\s+)?{num}{_SUFFIX_CMP}\s+{field}{_CHECKPOINT_SUFFIX}$")),
        # "economy below 8", "a strike rate of 200+", "strike rate below 100 after 20 balls"
        ("field_cmp_num", re.compile(rf"^(?:an?\s+|the\s+|their\s+|his\s+)?{field}\s+(?:of\s+)?(?:(?:was|is|were|stayed|remained)\s+)?(?:{_CMP}\s+)?{num}{_SUFFIX_CMP}{_CHECKPOINT_SUFFIX}$")),
        # "between 50 and 99 runs"
        ("between_field", re.compile(rf"^between\s+(?P<lo>{_NUM})\s*~\s*(?P<hi>{_NUM})\s+{field}$")),
        # "field between 50 and 99"
        ("field_between", re.compile(rf"^(?:an?\s+|the\s+)?{field}\s+(?:of\s+)?between\s+(?P<lo>{_NUM})\s*~\s*(?P<hi>{_NUM})$")),
        # "scored 100+", "took at least 4", "conceded under 20" (verb [cmp] num [field])
        ("verb_num", re.compile(rf"^{verb}\s+(?:{_CMP}\s+)?{num}{_SUFFIX_CMP}(?:\s+{field})?{_CHECKPOINT_SUFFIX}$")),
        # bare comparison: "above 180", "180+", "at least 200" -> the target's default field
        ("bare", re.compile(rf"^(?:of\s+(?=(?:{_GTE_WORDS}|{_GT_WORDS}|{_LTE_WORDS}|{_LT_WORDS})\s+\d))?(?:{_CMP}\s+)?{num}{_SUFFIX_CMP}$")),
        # "finished above 150" / "ended with a strike rate over 150" -> the last field mentioned, final value
        ("finished", re.compile(rf"^(?:finished|ended|finishing|ending)\s+(?:with\s+)?(?:an?\s+)?(?:(?P<field>{_FIELD_ALT})\s+)?(?:of\s+)?{_CMP}?\s*{num}{_SUFFIX_CMP}$")),
    ]


_CLAUSES = _clause_patterns()

_RESULT_CLAUSES = [
    (r"^(?:and\s+)?(?:still\s+|went on to\s+|eventually\s+|ultimately\s+)?(?:won|win|wins|winning)(?:\s+the\s+(?:match|game))?$", "win"),
    (r"^(?:and\s+)?(?:still\s+|went on to\s+|eventually\s+)?(?:lost|lose|losing)(?:\s+the\s+(?:match|game))?$", "loss"),
    (r"^(?:and\s+)?(?:ended\s+in\s+a\s+|was\s+a\s+)?(?:tie|tied)$", "tie"),
]


def _strip_glue(clause: str) -> str:
    prev = None
    while prev != clause:
        prev = clause
        clause = re.sub(
            r"^(?:and|but|with|where|when|in which|which|that|who|whose|having|had|have|has|there were|there was|then|also|"
            r"they|the team|a team|the side|a side|it|he|she|their|his|her|was|were|is|are|been|while|yet|still)\s+",
            "", clause,
        ).strip()
    return clause


def _parse_clause(clause: str, target: _Target, last_field: list[str]) -> list[Condition] | None:
    clause = _strip_glue(clause)
    if not clause:
        return []
    for pattern, value in _RESULT_CLAUSES:
        if re.match(pattern, clause):
            return [Condition(field="result", op=ComparisonOp.EQ, value=value)]
    if re.fullmatch(r"(?:the\s+)?chasing (?:team|side) won|(?:the\s+)?chase (?:succeeded|was successful)", clause):
        return [Condition(field="chase_successful", op=ComparisonOp.EQ, value=True)]

    for kind, rx in _CLAUSES:
        m = rx.match(clause)
        if m is None:
            continue
        gd = m.groupdict()
        if kind == "wkts_before":
            op = _op_for(gd["cmp"]) if gd.get("cmp") and gd["cmp"] != "exactly" else (ComparisonOp.EQ if gd.get("cmp") == "exactly" else _suffix_op(gd.get("suffix"), ComparisonOp.GTE))
            last_field[:] = ["wickets"]
            return [Condition(field="wickets", op=op, value=int(gd["num"]), checkpoint=Checkpoint(before_score=int(gd["score"])))]
        if kind == "needed_last":
            op = _op_for(gd["cmp"]) if gd.get("cmp") else _suffix_op(gd.get("suffix"), ComparisonOp.GTE)
            last = int(gd["last"])
            if not 1 <= last <= 19:
                return None
            return [Condition(field="runs_required", op=op, value=int(gd["num"]), checkpoint=Checkpoint(after_over=20 - last - 1))]
        if kind == "needed_after":
            op = _op_for(gd["cmp"]) if gd.get("cmp") else _suffix_op(gd.get("suffix"), ComparisonOp.GTE)
            over = int(gd["overs"] or gd["over_n"]) - 1
            return [Condition(field="runs_required", op=op, value=int(gd["num"]), checkpoint=Checkpoint(after_over=over))]
        if kind == "rrr":
            op = _op_for(gd["cmp"]) if gd.get("cmp") else _suffix_op(gd.get("suffix"), ComparisonOp.GTE)
            over = gd.get("overs") or gd.get("over_n")
            cp = Checkpoint(at_over=int(over) - 1) if over else None
            last_field[:] = ["required_run_rate"]
            return [Condition(field="required_run_rate", op=op, value=float(gd["num"]), checkpoint=cp)]
        if kind in ("field_between", "between_field"):
            f = _resolve_field(_FIELD_PHRASES[gd["field"]], target)
            last_field[:] = [f]
            return [Condition(field=f, op=ComparisonOp.BETWEEN, value=_num(gd["lo"]), value2=_num(gd["hi"]))]
        if kind == "finished":
            f = _resolve_field(_FIELD_PHRASES[gd["field"]], target) if gd.get("field") else (last_field[0] if last_field else None)
            if f is None:
                return None
            op = _op_for(gd["cmp"]) if gd.get("cmp") else _suffix_op(gd.get("suffix"), ComparisonOp.EQ)
            return [Condition(field=f, op=op, value=_num(gd["num"]))]
        if gd.get("cmp") == "of":
            gd["cmp"] = None  # "of 150+" / "of 150": the suffix (or equality) decides
            if not gd.get("suffix"):
                gd["cmp"] = "exactly"
        if kind == "bare":
            if target.default_field is None:
                return None
            op = _op_for(gd["cmp"]) if gd.get("cmp") else _suffix_op(gd.get("suffix"), ComparisonOp.EQ)
            if op == ComparisonOp.EQ and not gd.get("cmp") and not gd.get("suffix"):
                return None
            f = target.default_field
            if f == "runs" and target.role == "bowling":
                f = "runs_conceded"
            return [Condition(field=f, op=op, value=_num(gd["num"]))]

        # comparison families (cmp_num_field / num_field / field_cmp_num / verb_num)
        f_phrase = gd.get("field")
        verb = gd.get("verb")
        if f_phrase:
            f = _resolve_field(_FIELD_PHRASES[f_phrase], target)
        elif verb:
            f = _resolve_field(_VERB_FIELDS[verb], target)
        else:
            return None
        if verb and f_phrase is None and verb in ("hit", "hitting"):
            return None  # "hit 5" -- fours? sixes? runs? too ambiguous to guess
        if gd.get("cmp"):
            op = _op_for(gd["cmp"])
            if gd.get("suffix"):
                return None
        else:
            # A bare count in a search ("took 5 wickets", "innings with 10 sixes",
            # "lost 4 wickets in the powerplay") means AT LEAST that many; "exactly"
            # (handled above as a comparator) is how a caller asks for equality.
            op = _suffix_op(gd.get("suffix"), ComparisonOp.GTE if kind in ("num_field", "verb_num") else ComparisonOp.EQ)
        cp = _checkpoint_from(m)
        last_field[:] = [f]
        return [Condition(field=f, op=op, value=_num(gd["num"]), checkpoint=cp)]
    return None


def _split_clauses(text: str) -> list[str]:
    text = re.sub(rf"\bbetween\s+({_NUM})\s+and\s+({_NUM})\b", r"between \1~\2", text)
    # "... runs off fewer than 25 balls": "off" joins a runs clause to a balls clause;
    # a bare "40 off 15 balls" means AT MOST 15 balls (cricket usage)
    text = re.sub(r"\s+off\s+(?=\d+\s+(?:balls?|deliveries)\b)", " and at most ", text)
    text = re.sub(rf"\s+off\s+(?=(?:(?:{_GTE_WORDS}|{_GT_WORDS}|{_LTE_WORDS}|{_LT_WORDS})\s+)?\d+\+?\s+(?:balls?|deliveries)\b)", " and ", text)
    parts = re.split(r"\s*,\s*|\s+(?:and|but|then|while|with|having|where|when)\s+(?=\S)", text)
    return [p.strip() for p in parts if p.strip()]


# ---------------------------------------------------------------------------
# Top-level parse
# ---------------------------------------------------------------------------


def _find_target(text: str) -> tuple[_Target | None, str]:
    """The target noun, optionally preceded by adjectives/number ("successful 180+
    chases"). Searched from the START of the text only (after slot extraction) so a
    noun buried in a clause ("...faced 30 balls in the innings") isn't mistaken for
    the target."""
    for noun_pattern, factory in _TARGET_NOUNS:
        m = re.match(
            rf"^(?P<pre>(?:successful|failed|unsuccessful)\s+)?(?P<num>\d+)?(?P<plus>\+)?(?:[- ]run)?\s*(?:(?:successful|failed|unsuccessful)\s+)?(?:{noun_pattern})\b",
            text,
        )
        if m is None:
            continue
        tgt = factory()
        rest = text[m.end():].strip()
        if tgt.innings == 2 and not tgt.conditions:
            # "chases that failed ..." / "chases which were successful ..."
            outcome = re.match(r"^(?:that\s+|which\s+)?(?:(?P<fail>failed|fell short|were unsuccessful|were lost)|(?P<ok>succeeded|were successful|were won|were completed))\b", rest)
            if outcome:
                tgt.conditions.append(Condition(field="chase_successful", op=ComparisonOp.EQ, value=outcome.group("ok") is not None))
                rest = rest[outcome.end():].strip()
        pre = (m.group("pre") or "") + m.group(0)
        if re.search(r"\b(?:failed|unsuccessful)\b", pre) and tgt.innings == 2 and not tgt.conditions:
            tgt.conditions.append(Condition(field="chase_successful", op=ComparisonOp.EQ, value=False))
        elif re.search(r"\bsuccessful\b", pre) and tgt.innings == 2 and not tgt.conditions:
            tgt.conditions.append(Condition(field="chase_successful", op=ComparisonOp.EQ, value=True))
        if m.group("num"):
            if tgt.default_field is None:
                return None, text
            op = ComparisonOp.GTE if m.group("plus") else ComparisonOp.EQ
            f = "runs_conceded" if tgt.default_field == "runs" and tgt.role == "bowling" else tgt.default_field
            tgt.conditions.append(Condition(field=f, op=op, value=int(m.group("num"))))
        return tgt, rest
    return None, text


_MATCHUP_DISMISSED_RE = re.compile(
    rf"^(?:bowlers?\s+(?:who\s+|that\s+)?|who\s+)(?:(?:have|has)\s+)?(?:dismissed|got out|removed|took the wicket of)\s+(?P<name>{_NAME})\s+"
    rf"(?:(?P<cmp>{_GTE_WORDS}|{_GT_WORDS}|exactly)\s+)?(?P<num>\d+){_SUFFIX_CMP}\s+times?$"
)


def _try_matchup_dismissed(text: str) -> CricketQuery | None:
    m = _MATCHUP_DISMISSED_RE.match(text)
    if m is None:
        return None
    gd = m.groupdict()
    op = ComparisonOp.EQ if gd.get("cmp") == "exactly" else (_op_for(gd["cmp"]) if gd.get("cmp") else _suffix_op(gd.get("suffix"), ComparisonOp.GTE))
    return CricketQuery(
        target=SearchTarget.MATCHUP, batter=gd["name"].strip(),
        conditions=[Condition(field="dismissals", op=op, value=int(gd["num"]))], sort=SortSpec(field="dismissals", direction="desc"),
    )


def _leftover_ok(text: str) -> bool:
    return all(tok in _FILLER for tok in re.findall(r"[a-z0-9']+", text))


def _apply_powerplay_checkpoints(query: CricketQuery) -> CricketQuery:
    """For a team-level (match/innings) search, "in the powerplay" is a state
    checkpoint (after over 5), not an analytics phase filter."""
    if query.phase != "powerplay" or query.target not in (SearchTarget.MATCH, SearchTarget.INNINGS, SearchTarget.TEAM_INNINGS):
        return query
    conditions = [
        c.model_copy(update={"checkpoint": Checkpoint(after_over=5)}) if c.field in ("runs", "wickets") and (c.checkpoint is None or not c.checkpoint.is_set()) else c
        for c in query.conditions
    ]
    if conditions == query.conditions:
        return query
    return query.model_copy(update={"conditions": conditions, "phase": None})


def parse(question: str, *, require_command: bool = False) -> CricketQuery | None:
    """The full compositional parse, or `None` when any meaningful part of the
    question is unexplained. `require_command=True` (used by `/api/ask`'s routing,
    which tries this BEFORE the Phase 6 parser) additionally requires a leading
    "find/show/list/search/which/what" so a Phase 6 question is never swallowed."""
    text = _normalize(question)
    lead = _LEAD_RE.match(text)
    if lead:
        text = text[lead.end():].strip()
    elif require_command:
        return None
    if not text:
        return None

    matchup = _try_matchup_dismissed(text)
    if matchup is not None:
        return matchup

    slots = _Slots()
    text = _extract_pattern(text, slots)
    text = _extract_limit_sort(text, slots)
    text = _extract_dates(text, slots)
    text = _extract_innings_role(text, slots)
    text = _extract_phase(text, slots)
    text = _extract_player(text, slots)
    text = _extract_teams(text, slots)
    text = _extract_venue(text, slots)

    target, rest = _find_target(text)
    if target is None:
        if slots.pattern is None:
            return None
        target, rest = _Target(SearchTarget.MATCH), text
    if slots.pattern is not None and target.target not in (SearchTarget.MATCH, SearchTarget.INNINGS, SearchTarget.TEAM_INNINGS):
        return None

    conditions = list(target.conditions)
    last_field: list[str] = [conditions[-1].field] if conditions else []
    leftover = []
    for clause in _split_clauses(rest):
        parsed = _parse_clause(clause, target, last_field)
        if parsed is None:
            leftover.append(clause)
            continue
        conditions.extend(parsed)
    if leftover and not all(_leftover_ok(c) for c in leftover):
        return None
    if not conditions and slots.pattern is None and not any((slots.player, slots.team, slots.season, slots.date_from, slots.date_to, slots.venue, slots.opponent)):
        return None  # a bare noun ("find matches") is not a search

    # "innings where the team was 3 down before 30": a bare "innings" whose
    # conditions are TEAM state (score/wickets checkpoints, chase fields, result) is
    # a team innings, not one batter's innings.
    team_level = any(
        (c.checkpoint is not None and (c.checkpoint.before_score is not None or c.checkpoint.after_over is not None or c.checkpoint.at_over is not None))
        or c.field in ("result", "target_runs", "chase_successful", "required_run_rate", "runs_required")
        for c in conditions
    )
    if target.target == SearchTarget.PLAYER_INNINGS and target.role == "batting" and team_level and not slots.player and not target.conditions:
        target = _Target(SearchTarget.TEAM_INNINGS, default_field="runs")

    innings = slots.innings if slots.innings is not None else target.innings
    query = CricketQuery(
        target=target.target, role=target.role, conditions=conditions, innings=innings,
        player=slots.player, team=slots.team, opponent_team=slots.opponent, venue=slots.venue,
        season=slots.season, date_from=slots.date_from, date_to=slots.date_to, phase=slots.phase,
        pattern=slots.pattern, sort=slots.sort, limit=slots.limit or 20,
    )
    if query.target == SearchTarget.MATCH and query.innings == 2 and query.sort is None and any(c.field == "target_runs" for c in conditions):
        query = query.model_copy(update={"sort": SortSpec(field="target_runs", direction="desc")})
    return _apply_powerplay_checkpoints(query)


# ---------------------------------------------------------------------------
# Follow-up refinement
# ---------------------------------------------------------------------------

_REFINE_LEAD = re.compile(
    r"^(?:(?:ok(?:ay)?|now|and|but|also|then|great|nice|cool)[,]?\s+)*"
    r"(?:(?:please\s+)?(?:only|just|show only|show me only|show just|show|filter (?:to|by|for)|restrict (?:it |them )?to|limit (?:it |them )?to|narrow (?:it |them )?(?:down )?to|keep only|what about|how about)\s+)?"
)
_REMOVE_RE = re.compile(r"^(?:remove|clear|drop|ignore|without)\s+(?:the\s+)?(?P<what>team|season|date|dates|year|venue|opponent|phase|innings|pattern)(?:\s+filter)?$")
_ALL_RE = re.compile(r"^(?:all|any)\s+(?P<what>seasons|teams|venues|years|opponents)$")


def parse_refinement(text: str, previous: CricketQuery) -> CricketQuery | None:
    """A terse follow-up ("Only after 2020", "Only RCB", "Where 3 wickets fell
    before 50", "sorted by target", "top 5") applied to `previous` -- brief section 30.
    The ENTIRE follow-up must be explained by refinement slots/clauses (otherwise
    `None`, so a genuinely new question reaches the normal parsers). Semantics:
    a date refinement replaces the season and vice versa; a condition on a field (and
    checkpoint) the previous query already constrains REPLACES that condition; other
    conditions are ADDED."""
    t = _normalize(text)
    t = _REFINE_LEAD.sub("", t, count=1).strip()
    t = re.sub(r"\s+only$", "", t).strip()
    if not t:
        return None

    m = _REMOVE_RE.match(t)
    if m:
        what = m.group("what")
        fields = {"team": ["team"], "season": ["season"], "year": ["season"], "date": ["date_from", "date_to"], "dates": ["date_from", "date_to"],
                  "venue": ["venue"], "opponent": ["opponent_team"], "phase": ["phase"], "innings": ["innings"], "pattern": ["pattern", "pattern_thresholds", "min_pattern_strength"]}[what]
        return previous.model_copy(update={f: None for f in fields})
    m = _ALL_RE.match(t)
    if m:
        what = m.group("what")
        fields = {"seasons": ["season", "date_from", "date_to"], "years": ["season", "date_from", "date_to"], "teams": ["team"], "venues": ["venue"], "opponents": ["opponent_team"]}[what]
        return previous.model_copy(update={f: None for f in fields})

    slots = _Slots()
    t = _extract_limit_sort(t, slots)
    t = _extract_dates(t, slots)
    t = _extract_innings_role(t, slots)
    t = _extract_phase(t, slots)
    had_pattern_before = slots.pattern
    t = _extract_pattern(t, slots)
    t = _extract_teams(t, slots)
    t = _extract_venue(t, slots)
    if re.fullmatch(r"(?:the\s+)?(?:chases?|chasing|run chases)", t):
        slots.innings, t = 2, ""
    elif re.fullmatch(r"(?:the\s+)?(?:first innings|batting first|defences|defenses)", t):
        slots.innings, t = 1, ""

    target = _Target(previous.target, role=previous.role, default_field=_default_field_for(previous))
    new_conditions: list[Condition] = []
    last_field: list[str] = [previous.conditions[-1].field] if previous.conditions else []
    for clause in _split_clauses(t):
        parsed = _parse_clause(clause, target, last_field)
        if parsed is None:
            if not _leftover_ok(clause):
                return None
            continue
        new_conditions.extend(parsed)

    update: dict = {}
    if slots.season is not None:
        update.update(season=slots.season, date_from=None, date_to=None)
    if slots.date_from is not None or slots.date_to is not None:
        update.update(season=None, date_from=slots.date_from if slots.date_from is not None else previous.date_from,
                      date_to=slots.date_to if slots.date_to is not None else previous.date_to)
    for name, value in (("team", slots.team), ("opponent_team", slots.opponent), ("venue", slots.venue), ("phase", slots.phase),
                        ("innings", slots.innings), ("limit", slots.limit), ("sort", slots.sort)):
        if value is not None:
            update[name] = value
    if slots.pattern is not None and slots.pattern != had_pattern_before:
        update["pattern"] = slots.pattern
    if new_conditions:
        def key(c: Condition):
            return (c.field, c.checkpoint.model_dump_json() if c.checkpoint is not None and c.checkpoint.is_set() else None)
        replaced = {key(c) for c in new_conditions}
        update["conditions"] = [c for c in previous.conditions if key(c) not in replaced] + new_conditions
    if not update:
        return None
    return _apply_powerplay_checkpoints(previous.model_copy(update=update))


def _default_field_for(query: CricketQuery) -> str | None:
    if query.target == SearchTarget.MATCH and query.innings == 2:
        return "target_runs"
    return {
        SearchTarget.MATCH: "runs", SearchTarget.INNINGS: "runs", SearchTarget.TEAM_INNINGS: "runs", SearchTarget.PARTNERSHIP: "runs",
        SearchTarget.PLAYER_INNINGS: "wickets" if query.role == "bowling" else "runs", SearchTarget.BATTER: "runs", SearchTarget.BOWLER: "wickets",
    }.get(query.target)
