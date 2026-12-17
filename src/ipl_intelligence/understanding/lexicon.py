"""Cricket terminology the understanding layer can ground a question in. Every entry
is a hand-authored mapping onto a concept the EXISTING engine already computes (a
phase from `analytics.phases`, a metric from the batting/bowling leaderboard metric
sets, a role) -- or, for `UNAVAILABLE`, an honest statement of what the dataset can't
support. Nothing here computes a statistic.

An entry is `exact` when the phrase means the concept outright ("maximums" = sixes);
`exact=False` marks an approximation the user should confirm ("last few overs" = the
death overs), which lowers the interpretation's confidence to MEDIUM.
"""

from __future__ import annotations

from dataclasses import dataclass

from ipl_intelligence.analytics.phases import PHASE_OVER_RANGES


@dataclass(frozen=True)
class PhaseTerm:
    phrase: str
    phase: str
    exact: bool


@dataclass(frozen=True)
class MetricTerm:
    phrase: str
    metric: str
    stat_type: str | None
    """"batting" / "bowling" when the phrase implies a discipline, else None."""
    exact: bool = True
    direction: str | None = None
    """"asc"/"desc" when the phrase itself fixes the ranking order ("most expensive"
    = economy, highest first); None leaves it to the ranking word / metric default."""


PHASE_NAMES = {"powerplay": "powerplay", "middle": "middle overs", "death": "death overs"}


def phase_description(phase: str) -> str:
    """"death overs (overs 16-20)" -- from `analytics.phases`, the one place phase
    boundaries are defined (0-indexed there, shown 1-indexed here)."""
    lo, hi = PHASE_OVER_RANGES[phase]
    return f"{PHASE_NAMES[phase]} (overs {lo + 1}–{hi + 1})"


PHASE_TERMS: list[PhaseTerm] = [
    # Exact: the phrase names the phase (or its exact over range).
    *(PhaseTerm(p, "death", True) for p in (
        "death overs", "death over", "at the death", "in the death", "death",
        "overs 16 to 20", "overs 16-20", "last five overs", "last 5 overs", "final five overs",
    )),
    *(PhaseTerm(p, "powerplay", True) for p in (
        "powerplay overs", "powerplay", "power play", "pp overs",
        "first six overs", "first 6 overs", "overs 1 to 6", "overs 1-6",
    )),
    *(PhaseTerm(p, "middle", True) for p in (
        "middle overs", "middle over", "middle phase", "overs 7 to 15", "overs 7-15",
    )),
    # Approximations: common wording for roughly that phase -- confirmed with the user.
    *(PhaseTerm(p, "death", False) for p in (
        "end overs", "the end overs", "closing overs", "final overs", "slog overs", "last few overs",
        "last overs", "end of the innings", "end of an innings", "at the end", "the death",
    )),
    *(PhaseTerm(p, "powerplay", False) for p in (
        "opening overs", "early overs", "start of the innings", "first few overs", "fielding restrictions", "new ball",
    )),
]

METRIC_TERMS: list[MetricTerm] = [
    # batting
    MetricTerm("run scorers", "runs", "batting"), MetricTerm("run scorer", "runs", "batting"),
    MetricTerm("run getters", "runs", "batting"), MetricTerm("run getter", "runs", "batting"),
    MetricTerm("run-getters", "runs", "batting"), MetricTerm("run makers", "runs", "batting"),
    MetricTerm("runs scored", "runs", "batting"), MetricTerm("runs", "runs", "batting"),
    MetricTerm("strike rate", "strike_rate", None), MetricTerm("strike-rate", "strike_rate", None),
    MetricTerm("sr", "strike_rate", None), MetricTerm("scoring rate", "strike_rate", "batting", exact=False),
    MetricTerm("batting average", "average", "batting"), MetricTerm("bowling average", "average", "bowling"),
    MetricTerm("average", "average", None), MetricTerm("avg", "average", None),
    MetricTerm("sixes", "sixes", "batting"), MetricTerm("six", "sixes", "batting"),
    MetricTerm("sixers", "sixes", "batting"), MetricTerm("maximums", "sixes", "batting"),
    MetricTerm("maximum", "sixes", "batting"), MetricTerm("6s", "sixes", "batting"),
    MetricTerm("fours", "fours", "batting"), MetricTerm("four", "fours", "batting"), MetricTerm("4s", "fours", "batting"),
    MetricTerm("hundreds", "hundreds", "batting"), MetricTerm("centuries", "hundreds", "batting"),
    MetricTerm("century", "hundreds", "batting"), MetricTerm("tons", "hundreds", "batting"),
    MetricTerm("ton", "hundreds", "batting"), MetricTerm("100s", "hundreds", "batting"),
    MetricTerm("half centuries", "fifties", "batting"), MetricTerm("half-centuries", "fifties", "batting"),
    MetricTerm("half century", "fifties", "batting"), MetricTerm("half-century", "fifties", "batting"),
    MetricTerm("fifties", "fifties", "batting"), MetricTerm("50s", "fifties", "batting"),
    MetricTerm("highest individual score", "highest_score", "batting"),
    MetricTerm("highest score", "highest_score", "batting"), MetricTerm("top score", "highest_score", "batting"),
    MetricTerm("best score", "highest_score", "batting"),
    # bowling
    MetricTerm("wicket takers", "wickets", "bowling"), MetricTerm("wicket taker", "wickets", "bowling"),
    MetricTerm("wicket-takers", "wickets", "bowling"), MetricTerm("wicket-taker", "wickets", "bowling"),
    MetricTerm("wickets", "wickets", "bowling"), MetricTerm("wicket", "wickets", "bowling"),
    MetricTerm("wkts", "wickets", "bowling"), MetricTerm("scalps", "wickets", "bowling"),
    MetricTerm("economy rate", "economy", "bowling"), MetricTerm("economy", "economy", "bowling"),
    MetricTerm("econ", "economy", "bowling"), MetricTerm("eco", "economy", "bowling"),
    MetricTerm("economical", "economy", "bowling"),
    MetricTerm("runs per over conceded", "economy", "bowling"),
    MetricTerm("runs per over", "economy", "bowling", exact=False),
    MetricTerm("tightest", "economy", "bowling", exact=False),
    MetricTerm("most expensive", "economy", "bowling", exact=False, direction="desc"),
    MetricTerm("expensive", "economy", "bowling", exact=False, direction="desc"),
    MetricTerm("runs conceded", "runs_conceded", "bowling"),
    MetricTerm("bowling strike rate", "strike_rate", "bowling"),
]

AMBIGUOUS_METRICS: dict[str, list[tuple[str, str]]] = {
    # A word that names more than one computed metric -> offered as options.
    "boundaries": [("fours", "batting"), ("sixes", "batting")],
    "boundary": [("fours", "batting"), ("sixes", "batting")],
}

LOWER_IS_BETTER = frozenset({("bowling", "economy"), ("bowling", "average"), ("bowling", "strike_rate")})
"""Metrics whose leaderboard ranks ascending by default -- mirrors
`analytics.bowling.bowling_leaderboard`'s own default (economy/average/strike_rate);
every batting metric ranks descending."""

ROLE_WORDS: dict[str, str] = {
    **{w: "batting" for w in ("batter", "batters", "batsman", "batsmen", "hitter", "hitters", "batting", "bat", "bats", "scorer", "scorers")},
    **{w: "bowling" for w in ("bowler", "bowlers", "bowling", "bowl", "bowls", "bowled")},
}

QUALITY_WORDS = frozenset({"best", "top", "leading", "greatest", "finest", "good", "better", "great"})
""""Best" in the metric's own sense (ascending for economy, descending for runs)."""
WORST_WORDS = frozenset({"worst", "poorest", "weakest"})
HIGH_WORDS = frozenset({"most", "highest", "biggest", "maximum", "max", "more", "many"})
LOW_WORDS = frozenset({"lowest", "fewest", "least", "minimum", "min", "cheapest"})
RANK_WORDS = QUALITY_WORDS | WORST_WORDS | HIGH_WORDS | LOW_WORDS

COMPARE_CUES = frozenset({"compare", "comparison", "compared", "better", "or", "versus"})
MATCHUP_PHRASES = ("head to head", "head-to-head", "h2h", "vs", "versus", "against", "facing", "faced", "face")
"""No bare "v": it is also the initial in display names ("V Kohli")."""
DISMISSAL_PHRASES = (
    "dismissed", "dismiss", "dismisses", "dismissing", "got out to", "gets out to", "get out to", "out to",
    "troubled", "trouble", "nemesis", "bunny", "removed",
)
STORY_PHRASES = ("career story", "career journey", "journey", "story", "evolve", "evolved", "over the years", "season by season", "progression")
PEAK_PHRASES = ("at their peaks", "at their peak", "at his peak", "at her peak", "at their best", "at his best", "at her best",
                "peak seasons", "peak season", "best seasons", "best season", "peaks", "peak", "prime")
"""A player's best seasons -- answered by the career story's peak-season evidence."""

FILLER_WORDS = frozenset({
    # question/grammar words
    "who", "whom", "whose", "which", "what", "whats", "what's", "how", "is", "are", "was", "were", "be", "been", "being",
    "has", "have", "had", "do", "does", "did", "done", "doing", "can", "could", "would", "will", "should",
    "the", "a", "an", "of", "for", "in", "at", "on", "to", "by", "with", "and", "from", "during", "over", "across",
    "all", "time", "ever", "ipl", "overall", "total", "so", "far", "till", "now", "until", "this", "that", "these",
    "me", "my", "i", "you", "your", "please", "tell", "show", "give", "list", "find", "get", "let", "know", "want",
    "about", "like", "look", "looks", "there", "any", "some", "player", "players", "guy", "guys", "one", "ones",
    "his", "her", "their", "its", "he", "she", "they", "him", "them", "it",
    "in", "season", "seasons", "year", "years", "matches", "match", "games", "game", "history",
    # performance wording ("how did X do", "X's numbers")
    "perform", "performed", "performs", "performance", "performances", "stats", "statistics", "stat", "numbers",
    "record", "records", "figures", "profile", "fare", "fared", "faring", "go", "went", "play", "played", "plays",
    "form", "career", "summary", "overview", "details", "info", "information", "really",
    "hit", "hits", "scored", "score", "scores", "taken", "took", "take", "takes", "got", "gets", "made", "make",
    "claimed", "given", "gave", "give", "away", "conceded", "concede", "per", "rate", "much",
    "overs", "over", "many", "times",
})

TEAM_RESULT_WORDS = frozenset({"won", "win", "wins", "winning", "lost", "losses", "titles", "title", "trophies", "trophy", "champions", "championships"})
"""Wording about team results -- team records aren't an Ask question type yet."""

PRONOUNS = frozenset({"he", "him", "his", "she", "her", "they", "them", "their"})

COMMON_WORDS = FILLER_WORDS | RANK_WORDS | frozenset({
    # Real English words that are ALSO some IPL player's surname in this dataset
    # (confirmed: "head" -> TM Head, "short" -> DJM/MW Short, "green" -> C/CJ Green,
    # "salt" -> PD Salt). A single one of these is never read as a player name.
    "head", "short", "green", "salt", "hope", "wood", "stone", "mann", "rain", "bell", "king", "young",
    "white", "cook", "hunt", "fine", "patel", "roy", "gill",
    "end", "death", "powerplay", "middle", "overs", "over", "innings", "runs", "run", "wickets", "wicket",
    "strike", "economy", "average", "sixes", "fours", "bowler", "bowlers", "batter", "batters", "finisher", "finishers",
    "vs", "against", "versus", "compare", "dismissed", "most", "best", "top", "last", "first", "few", "new", "ball",
    "two", "three", "five", "ten", "team", "teams", "side", "sides", "bat", "run", "out",
})
"""Tokens that must never, on their own, be taken as a player-name mention. "gill"
and "roy" are real surnames too, but are kept OUT of this list's effect for
multi-word spans -- only a lone common word is rejected (see `entities.py`)."""
COMMON_WORDS = COMMON_WORDS - {"gill", "roy", "patel"}


@dataclass(frozen=True)
class Unavailable:
    phrases: tuple[str, ...]
    reason: str
    implies_role: str | None = None
    """A missing-data term that still names a discipline ("spinners" are bowlers), so
    the closest grounded alternatives offered stay on that discipline."""


UNAVAILABLE: list[Unavailable] = [
    Unavailable(("wagon wheel", "shot direction", "where he hits", "scoring zones", "shot map", "shot selection"),
                "Shot direction isn't in the Cricsheet ball-by-ball data, so where a batter hits the ball can't be shown."),
    Unavailable(("pitch map", "line and length", "line & length", "yorker", "yorkers", "bouncer", "bouncers", "length ball", "good length"),
                "Where each ball pitched (line, length, yorkers, bouncers) isn't recorded in the ball-by-ball data."),
    Unavailable(("fastest ball", "ball speed", "bowling speed", "kph", "km/h", "mph", "quickest delivery", "fastest delivery"),
                "Ball speed isn't recorded in the ball-by-ball data."),
    Unavailable(("spinner", "spinners", "spin bowler", "spin bowlers", "spin", "pacer", "pacers", "pace bowler", "pace bowlers",
                 "fast bowler", "fast bowlers", "seamer", "seamers", "quicks", "leg spinner", "off spinner", "left-arm", "left arm"),
                "Bowling style isn't in the dataset, so spin and pace bowlers can't be told apart.", implies_role="bowling"),
    Unavailable(("left-handed", "left handed", "left-hander", "left hander", "lefties", "right-handed", "right handed", "right-hander"),
                "Batting hand isn't in the dataset.", implies_role="batting"),
    Unavailable(("auction", "salary", "price tag", "bought for", "sold for", "retained"),
                "Auction and salary information isn't part of the dataset."),
    Unavailable(("age", "born", "birthday", "nationality", "which country", "height"),
                "Biographical details (age, birthplace, nationality) aren't in the dataset."),
    Unavailable(("weather", "dew", "crowd", "attendance", "temperature", "humidity"),
                "Weather and crowd information isn't recorded."),
    Unavailable(("captain", "captains", "captaincy", "captained"),
                "Captaincy isn't recorded in the dataset."),
    Unavailable(("catches", "catch", "fielding", "fielder", "fielders", "stumpings", "stumping"),
                "Fielders are recorded on each dismissal, but fielding statistics (catches, stumpings) aren't computed yet."),
    Unavailable(("toss", "tosses"),
                "Toss results are recorded per match, but toss analysis isn't computed yet."),
    Unavailable(("player of the match", "man of the match", "potm", "motm"),
                "Player-of-the-match awards are recorded per match, but not computed into rankings yet."),
]

UNDEFINED_ROLES: dict[str, str] = {
    "finisher": "There's no fixed definition of a \"finisher\" in the data",
    "finishers": "There's no fixed definition of a \"finisher\" in the data",
    "finishing": "There's no fixed definition of a \"finisher\" in the data",
    "all-rounder": "There's no fixed definition of an \"all-rounder\" in the data",
    "all-rounders": "There's no fixed definition of an \"all-rounder\" in the data",
    "allrounder": "There's no fixed definition of an \"all-rounder\" in the data",
    "allrounders": "There's no fixed definition of an \"all-rounder\" in the data",
    "opener": "Batting positions aren't computed yet, so openers can't be singled out",
    "openers": "Batting positions aren't computed yet, so openers can't be singled out",
}
