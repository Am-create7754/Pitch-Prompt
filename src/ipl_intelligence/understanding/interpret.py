"""Semantic interpretation of a question the fixed-phrase parser didn't confidently
recognize.

    question -> analyze (lexicon terms, seasons, player/team/venue mentions via the
                Phase 5 resolvers, pronouns from the session)
             -> grounded readings ("frames"), each a `StructuredQuery`/`StoryRequest`
                of an existing, validated shape plus a canonical question text
             -> confidence (HIGH / MEDIUM / LOW / UNCLEAR)

Nothing here builds SQL (beyond the resolvers' identity-table lookups and the cached
involvement aggregate in `entities.player_facts`) and nothing computes a statistic:
the chosen frame is executed by the caller through `query_engine.pipeline
.execute_query` / `story.planner`, exactly like a parsed question.

Invariant (tests/unit/test_understanding.py): every canonical question written here
is itself understood -- by the Phase 6 parser or by this module -- with HIGH
confidence and the same query, so choosing a "Did you mean" option re-enters the
normal deterministic pipeline and lands on exactly that reading.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import duckdb

from ipl_intelligence.nlu.model import StoryRequest
from ipl_intelligence.query_engine.model import (
    DiscoveryRole,
    QueryIntent,
    Ranking,
    RankingDirection,
    StatType,
    StructuredQuery,
)
from ipl_intelligence.query_engine.normalize import normalize_season
from ipl_intelligence.query_engine.resolution import ResolutionStatus, resolve_player
from ipl_intelligence.story.models import StoryType
from ipl_intelligence.understanding.entities import Candidate, Mention, dominant_candidate, find_mentions, player_facts
from ipl_intelligence.understanding.lexicon import (
    AMBIGUOUS_METRICS,
    COMPARE_CUES,
    DISMISSAL_PHRASES,
    FILLER_WORDS,
    HIGH_WORDS,
    LOW_WORDS,
    LOWER_IS_BETTER,
    MATCHUP_PHRASES,
    METRIC_TERMS,
    PHASE_TERMS,
    PRONOUNS,
    RANK_WORDS,
    ROLE_WORDS,
    PEAK_PHRASES,
    STORY_PHRASES,
    TEAM_RESULT_WORDS,
    UNAVAILABLE,
    UNDEFINED_ROLES,
    WORST_WORDS,
    MetricTerm,
    phase_description,
)
from ipl_intelligence.understanding.model import Confidence, Interpretation, InterpretationOption

MAX_OPTIONS = 3
AMBIGUOUS = "__ambiguous__"
"""Marker on a frame's assumptions: this reading is one of several equally likely
ones -- the caller must ask instead of executing."""

METRIC_WORDS = {
    "runs": "runs", "wickets": "wickets", "sixes": "sixes", "fours": "fours", "hundreds": "hundreds",
    "fifties": "fifties", "highest_score": "highest individual score", "runs_conceded": "runs conceded",
    "economy": "economy", "average": "average", "strike_rate": "strike rate",
}
"""Canonical wording per metric -- every entry is itself a lexicon term, so a
canonical question re-analyzes to the same metric."""

PHASE_WORDS = {"powerplay": "the powerplay", "middle": "the middle overs", "death": "the death overs"}


# ---------------------------------------------------------------------------
# Analysis
# ---------------------------------------------------------------------------


@dataclass
class Analysis:
    text: str
    tokens: list[str]
    phase: str | None = None
    phase_exact: bool = True
    phase_phrase: str | None = None
    metric: MetricTerm | None = None
    ambiguous_metric: str | None = None
    season: str | None = None
    season_label: str | None = None
    invalid_season: str | None = None
    limit: int | None = None
    roles: set[str] = field(default_factory=set)
    rank_words: set[str] = field(default_factory=set)
    compare: bool = False
    matchup: bool = False
    dismissal: bool = False
    story: bool = False
    peak: str | None = None
    pronoun: str | None = None
    pronoun_player: Candidate | None = None
    unavailable: list[str] = field(default_factory=list)
    undefined_role: str | None = None
    team_results: bool = False
    mentions: list[Mention] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)

    def of(self, kind: str) -> list[Mention]:
        return [m for m in self.mentions if m.kind == kind]

    @property
    def role(self) -> str | None:
        return next(iter(self.roles)) if len(self.roles) == 1 else None


def normalize_question(question: str) -> str:
    text = question.strip().lower()
    text = re.sub(r"[’`]", "'", text)
    text = re.sub(r"'s\b", "", text)  # possessive: "kohli's" -> "kohli"
    text = re.sub(r"[?!,;:()\"]", " ", text)
    text = re.sub(r"(?<!\d)\.(?!\d)", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _find_phrase(tokens: list[str], taken: set[int], phrase: str) -> tuple[int, int] | None:
    words = phrase.split()
    n = len(words)
    for i in range(len(tokens) - n + 1):
        if tokens[i : i + n] == words and not any(j in taken for j in range(i, i + n)):
            return i, i + n
    return None


def analyze(question: str, connection: duckdb.DuckDBPyConnection, last_query: StructuredQuery | None = None) -> Analysis:
    text = normalize_question(question)
    tokens = text.split()
    a = Analysis(text=text, tokens=tokens)
    taken: set[int] = set()

    def claim(phrase: str) -> bool:
        span = _find_phrase(tokens, taken, phrase)
        if span is None:
            return False
        taken.update(range(*span))
        return True

    for item in UNAVAILABLE:
        for phrase in sorted(item.phrases, key=len, reverse=True):
            if claim(phrase):
                if item.reason not in a.unavailable:
                    a.unavailable.append(item.reason)
                if item.implies_role:
                    a.roles.add(item.implies_role)
    for word, reason in UNDEFINED_ROLES.items():
        if claim(word):
            a.undefined_role = "finisher" if word.startswith("finish") else ("opener" if word.startswith("opener") else "all-rounder")
            a.unavailable.append(f"{reason}.")
            break

    for term in sorted(PHASE_TERMS, key=lambda t: -len(t.phrase)):
        if a.phase is None and claim(term.phrase):
            a.phase, a.phase_exact, a.phase_phrase = term.phase, term.exact, term.phrase
    for term in sorted(METRIC_TERMS, key=lambda t: -len(t.phrase)):
        if a.metric is None and claim(term.phrase):
            a.metric = term
    if a.metric is None:
        for word in AMBIGUOUS_METRICS:
            if claim(word):
                a.ambiguous_metric = word
                break
    for phrase in sorted(PEAK_PHRASES, key=len, reverse=True):
        if claim(phrase):
            a.peak = a.peak or phrase
    for phrase in sorted(STORY_PHRASES, key=len, reverse=True):
        a.story = claim(phrase) or a.story
    for phrase in sorted(DISMISSAL_PHRASES, key=len, reverse=True):
        a.dismissal = claim(phrase) or a.dismissal
    for phrase in sorted(MATCHUP_PHRASES, key=len, reverse=True):
        while claim(phrase):
            a.matchup = True

    for i, tok in enumerate(tokens):
        if i in taken:
            continue
        if re.fullmatch(r"(?:19|20)\d\d", tok):
            try:
                a.season, a.season_label = normalize_season(tok, connection), tok
            except ValueError:
                a.invalid_season = tok
            taken.add(i)
        elif tok == "top" and i + 1 < len(tokens) and tokens[i + 1].isdigit() and 0 < int(tokens[i + 1]) <= 100:
            a.limit = int(tokens[i + 1])
            a.rank_words.add("top")
            taken.update({i, i + 1})
        elif tok in ROLE_WORDS:
            a.roles.add(ROLE_WORDS[tok])
            taken.add(i)
        elif tok in RANK_WORDS:
            a.rank_words.add(tok)
            a.compare = a.compare or tok == "better"
            taken.add(i)
        elif tok in COMPARE_CUES:
            a.compare = True
            taken.add(i)

    fillers = {i for i, t in enumerate(tokens) if t in FILLER_WORDS}
    a.mentions = find_mentions(tokens, taken | fillers, connection)
    for m in a.mentions:
        taken.update(range(m.start, m.end))

    if a.undefined_role == "finisher" and a.of("player") and a.phase is None:
        # A named player's "finishing": read as batting in the death overs (MEDIUM,
        # stated) rather than refusing -- the closest measurable reading.
        a.unavailable = [r for r in a.unavailable if "finisher" not in r]
        a.phase, a.phase_exact, a.phase_phrase = "death", False, "finishing"
        a.roles = {"batting"}
    a.team_results = any(t in TEAM_RESULT_WORDS for t in tokens)
    if a.team_results:
        taken.update(i for i, t in enumerate(tokens) if t in TEAM_RESULT_WORDS)

    a.pronoun = next((t for t in tokens if t in PRONOUNS), None)
    if not a.of("player") and last_query is not None and a.pronoun:
        name = last_query.player or last_query.batter or (last_query.players[0] if last_query.players and len(last_query.players) == 1 else None)
        if name:
            res = resolve_player(name, connection)
            if res.status == ResolutionStatus.RESOLVED:
                a.pronoun_player = Candidate(res.resolved.id, res.resolved.display_name)

    a.unknown = [t for i, t in enumerate(tokens) if i not in taken and t not in FILLER_WORDS and not t.isdigit()]
    return a


# ---------------------------------------------------------------------------
# Frames (grounded readings)
# ---------------------------------------------------------------------------


@dataclass
class Frame:
    question: str
    label: str
    query: StructuredQuery | None = None
    story: StoryRequest | None = None
    assumptions: list[str] = field(default_factory=list)
    alternatives: list[InterpretationOption] = field(default_factory=list)

    def option(self) -> InterpretationOption:
        return InterpretationOption(question=self.question, label=self.label)

    @property
    def ambiguous(self) -> bool:
        return AMBIGUOUS in self.assumptions


def _scope_words(a: Analysis) -> str:
    return (f" in {PHASE_WORDS[a.phase]}" if a.phase else "") + (f" in {a.season_label}" if a.season_label else "")


def _scope_label(a: Analysis) -> str:
    parts = ([f"in the {phase_description(a.phase)}"] if a.phase else []) + ([f"in IPL {a.season_label}"] if a.season_label else [])
    return (" " + ", ".join(parts)) if parts else ""


def _direction(metric: str, stat_type: str, a: Analysis) -> str | None:
    """The ranking order the wording asks for, or None for the metric's default."""
    if a.metric is not None and a.metric.metric == metric and a.metric.phrase == "economical":
        direction = "desc" if a.rank_words & (LOW_WORDS | WORST_WORDS) else "asc"
    elif a.metric is not None and a.metric.metric == metric and a.metric.direction:
        direction = a.metric.direction
    elif a.rank_words & WORST_WORDS:
        direction = "desc" if (stat_type, metric) in LOWER_IS_BETTER else "asc"
    elif a.rank_words & LOW_WORDS:
        direction = "asc"
    elif a.rank_words & HIGH_WORDS:
        direction = "desc"
    else:
        return None
    default = "asc" if (stat_type, metric) in LOWER_IS_BETTER else "desc"
    return None if direction == default else direction


def _leaderboard_frame(metric: str, stat_type: str, a: Analysis, direction: str | None) -> Frame:
    lower_better = (stat_type, metric) in LOWER_IS_BETTER
    ascending = (direction == "asc") if direction else lower_better
    words = METRIC_WORDS[metric]
    if metric == "economy":
        head = "best economy" if ascending else "worst economy"
    elif metric in ("average", "strike_rate"):
        head = f"{('best' if ascending else 'worst') if lower_better else ('lowest' if ascending else 'highest')} {stat_type} {words}"
    elif metric == "highest_score":
        head = "lowest individual score" if ascending else "highest individual score"
    else:
        head = f"{'fewest' if ascending else 'most'} {words}"
    prefix = f"top {a.limit} " if a.limit and a.limit != 10 else ""
    who = "Bowlers" if stat_type == "bowling" else "Batters"
    discipline = f"{stat_type} " if metric in ("average", "strike_rate") else ""
    label = f"{who} ranked by {discipline}{words}, {'lowest' if ascending else 'highest'} first{',' if a.phase or a.season_label else ''}{_scope_label(a)}"
    query = StructuredQuery(
        intent=QueryIntent.LEADERBOARD, stat_type=StatType(stat_type), metric=metric, phase=a.phase, season=a.season,
        ranking=Ranking(metric=metric, direction=RankingDirection(direction) if direction else None, limit=a.limit or 10),
    )
    return Frame(question=f"{prefix}{head}{_scope_words(a)}", label=label, query=query)


def _stats_frame(player: Candidate, stat_type: str, a: Analysis) -> Frame:
    return Frame(
        question=f"{player.display_name} {stat_type} stats{_scope_words(a)}",
        label=f"{player.display_name}'s {stat_type} record{_scope_label(a)}",
        query=StructuredQuery(intent=QueryIntent.PLAYER_STATS, player=player.display_name, stat_type=StatType(stat_type), phase=a.phase, season=a.season),
    )


def _matches(c: Candidate, facts) -> int:
    return facts[c.id].matches if c.id in facts else 0


def _primary(c: Candidate, facts) -> str | None:
    return facts[c.id].primary_role if c.id in facts else None


def names_distinct(candidates: list[Candidate]) -> bool:
    """False when two different players share a display name (CLAUDE.md rule 13's
    "Harmeet Singh" case): a name can't then pick one of them, so no option or
    choice is built from it -- the pipeline's own ambiguity answer stands."""
    names = [c.display_name.lower() for c in candidates]
    return len(names) == len(set(names))


def _distinct_only(candidates: list[Candidate]) -> list[Candidate]:
    counts: dict[str, int] = {}
    for c in candidates:
        counts[c.display_name.lower()] = counts.get(c.display_name.lower(), 0) + 1
    return [c for c in candidates if counts[c.display_name.lower()] == 1]


def _pick_player(m: Mention, facts) -> tuple[Candidate | None, list[str], list[Candidate]]:
    """(chosen, assumptions, other candidates) for one player mention."""
    if m.resolved:
        return m.resolved, [], []
    ranked = sorted(m.candidates, key=lambda c: _matches(c, facts), reverse=True)
    chosen = dominant_candidate(m.candidates, facts)
    if chosen is None:
        return None, [], ranked
    others = [c for c in ranked if c.id != chosen.id]
    names = ", ".join(c.display_name for c in ranked[:4]) + ("…" if len(ranked) > 4 else "")
    return chosen, [f"“{m.text}” matches more than one player ({names}); I used {chosen.display_name}, who has by far the most IPL appearances."], others


def _role_for(player: Candidate, a: Analysis, facts) -> tuple[str, list[str], bool]:
    """(stat_type, assumptions, inferred): an explicit role word, else the metric's
    discipline, else the player's primary role in the data, else batting."""
    if a.role:
        return a.role, [], False
    if a.metric is not None and a.metric.stat_type:
        return a.metric.stat_type, [], False
    info = facts.get(player.id)
    if info is None:
        return "batting", [], False
    if info.primary_role == "bowling":
        return "bowling", [f"{player.display_name} mainly bowls in the IPL data, so this shows the bowling record."], True
    if info.primary_role is None and info.legal_balls_bowled and info.balls_faced:
        return "batting", [f"{player.display_name} both bats and bowls; this shows the batting record."], True
    return "batting", [], False


def _general_assumptions(a: Analysis) -> list[str]:
    notes = []
    if a.phase and not a.phase_exact:
        notes.append(f"“{a.phase_phrase}” read as the {phase_description(a.phase)}.")
    if a.metric is not None and not a.metric.exact:
        notes.append(f"“{a.metric.phrase}” read as {METRIC_WORDS.get(a.metric.metric, a.metric.metric)}.")
    if a.pronoun_player is not None:
        notes.append(f"“{a.pronoun}” taken to mean {a.pronoun_player.display_name}, from your previous question.")
    return notes


def build_frames(a: Analysis, connection: duckdb.DuckDBPyConnection) -> tuple[list[Frame], list[str]]:
    """Grounded readings, best first, plus notes explaining why none could be built.
    A frame carrying the `AMBIGUOUS` marker is one of several equally likely readings."""
    facts = player_facts(connection)
    players: list[tuple[Candidate, list[str], list[Candidate]]] = []
    for m in a.of("player"):
        if not names_distinct(m.candidates):
            # Players sharing a display name can't be told apart by name (rule 13):
            # only the distinctly-named candidates can be offered, and never auto-picked.
            distinct = _distinct_only(m.candidates)
            if not distinct:
                return [], [f"“{m.text}” is the display name of more than one player, so the name alone can't tell them apart."]
            ranked = sorted(distinct, key=lambda c: _matches(c, facts), reverse=True)
            frames = [_rebind(a, m, c, connection) for c in ranked[:MAX_OPTIONS]]
            for f in frames:
                f.assumptions.append(AMBIGUOUS)
            return frames, []
        chosen, notes, others = _pick_player(m, facts)
        if chosen is None:
            frames = [_rebind(a, m, c, connection) for c in others[:MAX_OPTIONS]]
            for f in frames:
                f.assumptions.append(AMBIGUOUS)
            return frames, []
        players.append((chosen, notes, others))
    if not players and a.pronoun_player is not None:
        players.append((a.pronoun_player, [], []))

    teams, venues = a.of("team"), a.of("venue")
    general = _general_assumptions(a)

    if len(players) == 1 and not teams and not venues:
        return [_one_player_frame(players[0], a, facts, general)], []
    if len(players) == 2 and not teams and not venues:
        return _two_player_frames(players[0], players[1], a, facts, general), []
    if len(players) == 1 and teams:
        return _player_vs_team_frames(players[0], teams[0], a, facts, general), []
    if len(players) == 1 and venues:
        player, notes, _ = players[0]
        venue = venues[0].candidates[0]
        stat_type, role_notes, _ = _role_for(player, a, facts)
        role_word = " bowling" if stat_type == "bowling" else ""
        return [Frame(
            question=f"{player.display_name}{role_word} at {venue.display_name}{_scope_words(a)}",
            label=f"{player.display_name}'s {stat_type} record at {venue.display_name}{_scope_label(a)}",
            query=StructuredQuery(intent=QueryIntent.PLAYER_AT_VENUE, player=player.display_name, venue=venue.display_name,
                                  stat_type=StatType(stat_type), phase=a.phase, season=a.season),
            assumptions=notes + general + role_notes,
        )], []
    if a.team_results and not players:
        return [], ["Team results (wins, losses, titles) aren't answered in Ask yet — Universal Search can find a team's innings and matches, and match investigations explain a single result."]
    if not players and not teams and not venues:
        return _leaderboard_frames(a, general), []
    if teams and not players:
        names = ", ".join(m.candidates[0].display_name for m in teams if m.candidates)
        return [], [f"Team records (wins, losses) for {names} aren't answered in Ask yet — Universal Search can find that team's innings and matches."]
    return [], []


def _one_player_frame(entry, a: Analysis, facts, general: list[str]) -> Frame:
    player, notes, others = entry
    if a.dismissal:
        f = Frame(
            question=f"who dismissed {player.display_name} most",
            label=f"Bowlers who dismissed {player.display_name} most often",
            query=StructuredQuery(intent=QueryIntent.MATCHUP_DISCOVERY, player=player.display_name, discovery_role=DiscoveryRole.BATTER,
                                  metric="dismissals", ranking=Ranking(metric="dismissals", limit=a.limit or 10)),
        )
    elif a.story or a.peak:
        f = _story_frame(player, a, facts)
        if a.peak:
            f.assumptions.append(f"“{a.peak}” answered with {player.display_name}'s career story, which shows the peak seasons.")
    else:
        stat_type, role_notes, inferred = _role_for(player, a, facts)
        f = _stats_frame(player, stat_type, a)
        f.assumptions = role_notes
        if inferred:
            f.alternatives.append(_stats_frame(player, "batting" if stat_type == "bowling" else "bowling", a).option())
    f.assumptions = notes + general + f.assumptions
    # The other players the name could mean, asked the same way.
    f.alternatives += [_one_player_frame((c, [], []), a, facts, []).option() for c in others[:2]]
    return f


def _story_frame(player: Candidate, a: Analysis, facts) -> Frame:
    stat_type, role_notes, _ = _role_for(player, a, facts)
    return Frame(
        question=f"tell me {player.display_name}'s ipl {'bowling ' if stat_type == 'bowling' else ''}career story",
        label=f"{player.display_name}'s {stat_type} career story, with peak seasons",
        story=StoryRequest(story_type=StoryType.PLAYER_CAREER, players=[player.display_name], role=stat_type),
        assumptions=list(role_notes),
    )


def _two_player_frames(e1, e2, a: Analysis, facts, general: list[str]) -> list[Frame]:
    (p1, n1, _), (p2, n2, _) = e1, e2
    notes = n1 + n2 + general
    if a.peak or a.story:
        # "compare X and Y at their peaks": each player's peak seasons live in their
        # own career story -- offered alongside the plain side-by-side comparison.
        frames = [_story_frame(p1, a, facts), _story_frame(p2, a, facts)]
    roles = {_primary(p1, facts), _primary(p2, facts)}
    compare_type = a.role or (a.metric.stat_type if a.metric and a.metric.stat_type else ("bowling" if roles == {"bowling"} else "batting"))
    compare = Frame(
        question=f"compare {p1.display_name} and {p2.display_name}{' bowling' if compare_type == 'bowling' else ''}{_scope_words(a)}",
        label=f"{p1.display_name} and {p2.display_name} side by side ({compare_type}){_scope_label(a)}",
        query=StructuredQuery(intent=QueryIntent.COMPARE_PLAYERS, players=[p1.display_name, p2.display_name], stat_type=StatType(compare_type), phase=a.phase, season=a.season),
        assumptions=list(notes),
    )
    if a.peak or a.story:
        frames.append(compare)
        for f in frames:
            f.assumptions.append(AMBIGUOUS)
        return frames
    batter, bowler = (p2, p1) if (_primary(p1, facts), _primary(p2, facts)) == ("bowling", "batting") else (p1, p2)
    matchup = Frame(
        question=f"{batter.display_name} vs {bowler.display_name}{_scope_words(a)}",
        label=f"Head-to-head: {batter.display_name} batting against {bowler.display_name}{_scope_label(a)}",
        query=StructuredQuery(intent=QueryIntent.MATCHUP, batter=batter.display_name, bowler=bowler.display_name, phase=a.phase, season=a.season),
        assumptions=list(notes),
    )
    if batter.id != p1.id:
        matchup.assumptions.append(f"{batter.display_name} mainly bats and {bowler.display_name} mainly bowls, so this is {batter.display_name} batting against {bowler.display_name}.")
    roles_differ = roles == {"batting", "bowling"}
    if (a.dismissal or a.matchup) and roles_differ and not a.compare:
        matchup.alternatives = [compare.option()]
        return [matchup]
    if a.compare and not a.matchup and not a.dismissal:
        compare.alternatives = [matchup.option()]
        return [compare]
    # Two players and no clear cue (or "X vs Y" between two batters): ask.
    compare.assumptions.append(AMBIGUOUS)
    matchup.assumptions.append(AMBIGUOUS)
    return [compare, matchup]


def _player_vs_team_frames(entry, team: Mention, a: Analysis, facts, general: list[str]) -> list[Frame]:
    player, notes, _ = entry
    stat_type, role_notes, _ = _role_for(player, a, facts)
    role_word = " bowling" if stat_type == "bowling" else ""
    frames = []
    for cand in team.candidates[:MAX_OPTIONS]:
        frames.append(Frame(
            question=f"{player.display_name}{role_word} vs {cand.display_name}{_scope_words(a)}",
            label=f"{player.display_name}'s {stat_type} record against {cand.display_name}{_scope_label(a)}",
            query=StructuredQuery(intent=QueryIntent.PLAYER_VS_TEAM, player=player.display_name, opponent_team=cand.display_name,
                                  stat_type=StatType(stat_type), phase=a.phase, season=a.season),
            assumptions=notes + general + role_notes + ([AMBIGUOUS] if len(team.candidates) > 1 else []),
        ))
    return frames


def _rebind(a: Analysis, mention: Mention, cand: Candidate, connection) -> Frame:
    """The same question with an ambiguous name replaced by one candidate, re-analyzed
    from scratch so each option is a complete, independently grounded reading."""
    tokens = list(a.tokens)
    tokens[mention.start : mention.end] = cand.display_name.lower().split()
    frames, _ = build_frames(analyze(" ".join(tokens), connection), connection)
    if frames:
        f = frames[0]
        f.assumptions = [x for x in f.assumptions if x != AMBIGUOUS]
        return f
    return Frame(question=f"{cand.display_name} batting stats", label=f"{cand.display_name}'s batting record",
                 query=StructuredQuery(intent=QueryIntent.PLAYER_STATS, player=cand.display_name, stat_type=StatType.BATTING))


def _leaderboard_frames(a: Analysis, general: list[str]) -> list[Frame]:
    wants_ranking = (
        bool(a.rank_words) or any(t in ("who", "which") for t in a.tokens)
        or (a.metric is not None and (a.metric.direction is not None or bool(a.roles)))
    )
    if not wants_ranking or a.team_results:
        return []

    if a.ambiguous_metric:
        frames = [_leaderboard_frame(m, s, a, _direction(m, s, a)) for m, s in AMBIGUOUS_METRICS[a.ambiguous_metric]]
        for f in frames:
            f.assumptions = general + [AMBIGUOUS]
        return frames

    if a.metric is not None:
        metric = a.metric.metric
        stat_type = a.metric.stat_type or a.role
        if stat_type is None:
            # "best average" / "highest strike rate" with no discipline: the batting
            # reading first (as the fixed-phrase parser already does), bowling offered.
            batting = _leaderboard_frame(metric, "batting", a, _direction(metric, "batting", a))
            bowling = _leaderboard_frame(metric, "bowling", a, _direction(metric, "bowling", a))
            batting.assumptions = general + [f"“{a.metric.phrase}” read as the batting {METRIC_WORDS[metric]}."]
            batting.alternatives = [bowling.option()]
            return [batting]
        f = _leaderboard_frame(metric, stat_type, a, _direction(metric, stat_type, a))
        f.assumptions = list(general)
        return [f]

    role = a.role
    if a.undefined_role == "finisher":
        role = "batting"
        if a.phase is None:
            a.phase, a.phase_exact, a.phase_phrase = "death", False, "finishers"
    if role == "bowling" and a.phase == "death" and a.undefined_role is None:
        # Same documented choice as the fixed-phrase "best death bowlers": economy.
        f = _leaderboard_frame("economy", "bowling", a, _direction("economy", "bowling", a))
        f.assumptions = general + ["“Best” death-over bowlers ranked by economy, as for “best death bowlers”."]
        f.alternatives = [_leaderboard_frame("wickets", "bowling", a, None).option()]
        return [f]
    if role is None and a.undefined_role is None and a.phase is None:
        return []
    if a.undefined_role == "all-rounder":
        choices = [("runs", "batting"), ("wickets", "bowling")]
    elif role == "batting":
        choices = [("runs", "batting"), ("strike_rate", "batting")] + ([] if a.phase else [("average", "batting")])
    elif role == "bowling":
        choices = [("wickets", "bowling"), ("economy", "bowling")]
    else:
        choices = [("runs", "batting"), ("strike_rate", "batting"), ("economy", "bowling")]
    frames = [_leaderboard_frame(m, s, a, _direction(m, s, a)) for m, s in choices]
    for f in frames:
        f.assumptions = general + [AMBIGUOUS]
    return frames


# ---------------------------------------------------------------------------
# Confidence + public entry point
# ---------------------------------------------------------------------------


@dataclass
class Understanding:
    interpretation: Interpretation
    frame: Frame | None = None
    """The reading to execute (HIGH/MEDIUM only)."""
    unknown_words: list[str] = field(default_factory=list)
    """Content words no lexicon term or dataset entity explained."""
    hard_unavailable: bool = False
    """The question hinges on data the dataset doesn't have (ball speed, bowling
    style, ...): never handed to an AI provider, always explained."""
    context: str = ""
    """What was grounded in the question (entities by dataset name, mapped terms,
    candidate readings, unavailable data) -- handed to the AI route as retrieved
    context when one is used. Names and definitions only, never a statistic."""


def _context_note(a: Analysis, frames: list[Frame]) -> str:
    lines = []
    for kind in ("player", "team", "venue"):
        for m in a.of(kind):
            names = ", ".join(c.display_name for c in m.candidates[:5])
            lines.append(f"- {kind} mention “{m.text}” -> dataset name(s): {names}")
    if a.pronoun_player:
        lines.append(f"- “{a.pronoun}” refers to {a.pronoun_player.display_name} (previous question)")
    if a.phase:
        lines.append(f"- phase: {phase_description(a.phase)} (from “{a.phase_phrase}”)")
    if a.metric:
        lines.append(f"- metric: {a.metric.metric} (from “{a.metric.phrase}”)")
    if a.season:
        lines.append(f"- season: {a.season}")
    for reason in a.unavailable:
        lines.append(f"- not derivable: {reason}")
    for f in frames[:MAX_OPTIONS]:
        lines.append(f"- candidate reading: {f.label} (ask as: “{f.question}”)")
    if not lines:
        return ""
    return "Retrieved context (grounded in the dataset; names/definitions only, no statistics):\n" + "\n".join(lines)


def _dedupe(options: list[InterpretationOption], exclude: str | None = None) -> list[InterpretationOption]:
    seen, out = {exclude}, []
    for o in options:
        if o.question not in seen:
            seen.add(o.question)
            out.append(o)
    return out[:MAX_OPTIONS]


def understand(question: str, connection: duckdb.DuckDBPyConnection, last_query: StructuredQuery | None = None) -> Understanding:
    a = analyze(question, connection, last_query)

    if a.invalid_season:
        return Understanding(hard_unavailable=True, interpretation=Interpretation(
            confidence=Confidence.UNCLEAR, unavailable=[f"There's no IPL season {a.invalid_season} in the dataset."],
            needed="A season the dataset covers.",
        ))

    frames, blocking = build_frames(a, connection)
    context = _context_note(a, frames)

    # Team results ("who won the most matches") aren't computable by any tool; a
    # question naming a specific match ("why did X lose match 123") is left to the
    # investigation tools, which the AI route can call.
    hard = bool(a.unavailable) or (a.team_results and not re.search(r"\bmatch\s+\S+", a.text))

    def done(interpretation: Interpretation, frame: Frame | None = None) -> Understanding:
        return Understanding(interpretation, frame, unknown_words=list(a.unknown), hard_unavailable=hard, context=context)

    if a.unavailable:
        # The question hinges on something the dataset can't provide: never answer a
        # different question silently -- explain, and offer the closest grounded ones.
        options = _dedupe([f.option() for f in frames])
        return done(Interpretation(
            confidence=Confidence.LOW if options else Confidence.UNCLEAR, unavailable=a.unavailable, options=options,
            needed=None if options else "Ask about something the data records — runs, wickets, strike rate, economy, phases, seasons, players, teams or venues.",
        ))

    if not frames:
        return done(Interpretation(confidence=Confidence.UNCLEAR, unavailable=blocking, needed=_needed(a)))

    if a.unknown and (a.matchup or a.compare or a.dismissal) and len(a.of("player")) < 2:
        # "how does rohit fare against narine": the second name couldn't be matched,
        # so any single-player answer would silently drop half the question.
        words = ", ".join("“" + w + "”" for w in a.unknown)
        return done(Interpretation(
            confidence=Confidence.LOW, options=_dedupe([f.option() for f in frames]),
            needed=f"I couldn't match {words} to a player. The dataset names players by initials and surname — for example “RG Sharma” or “V Kohli”.",
        ))

    unknown_note = [f"I couldn't place {', '.join('“' + w + '”' for w in a.unknown)} in the question, so I left it out."] if a.unknown else []
    if any(f.ambiguous for f in frames) or len(a.unknown) > 1:
        for f in frames:
            f.assumptions = [x for x in f.assumptions if x != AMBIGUOUS]
        return done(Interpretation(
            confidence=Confidence.LOW, options=_dedupe([f.option() for f in frames] + frames[0].alternatives), assumptions=unknown_note,
        ))

    top = frames[0]
    assumptions = top.assumptions + unknown_note
    if not assumptions:
        return done(Interpretation(confidence=Confidence.HIGH, canonical_question=top.question), frame=top)
    return done(
        Interpretation(
            confidence=Confidence.MEDIUM, interpreted_as=top.label, canonical_question=top.question, assumptions=assumptions,
            options=_dedupe(top.alternatives + [f.option() for f in frames[1:]], exclude=top.question),
        ),
        top,
    )


def _needed(a: Analysis) -> str:
    if a.team_results:
        return "Ask about players or rankings here — e.g. “most runs in 2016” — or use Universal Search for a team's matches, e.g. “successful chases by Chennai Super Kings”."
    if a.of("team"):
        return "Name a player, or ask Universal Search about the team's innings — e.g. “successful chases by Mumbai Indians”."
    if a.metric or a.phase or a.rank_words or a.roles:
        return "Say whose numbers you want (a player's name), or ask for a ranking — e.g. “most wickets in the death overs”."
    return "Name a player, a statistic (runs, wickets, strike rate, economy …), a phase or a season — e.g. “V Kohli batting stats in 2016” or “best economy in the death overs”."


# ---------------------------------------------------------------------------
# Ambiguous names after a CONFIDENT parse ("compare kohli and rohit sharma")
# ---------------------------------------------------------------------------


def disambiguate_names(
    question: str, names: list[str], connection: duckdb.DuckDBPyConnection
) -> tuple[dict[str, str] | None, Interpretation] | None:
    """For player names a confidently-parsed question used ambiguously ("compare
    kohli and rohit"): either `(replacements, MEDIUM interpretation)` -- each
    ambiguous name mapped to the candidate with by far the most IPL appearances,
    the others offered as alternatives -- or `(None, LOW interpretation)` with one
    option per candidate when no candidate clearly dominates. None when no name is
    ambiguous."""
    facts = player_facts(connection)
    replacements: dict[str, str] = {}
    notes: list[str] = []
    alternatives: list[InterpretationOption] = []
    canonical = question
    for value in names:
        res = resolve_player(value, connection)
        if res.status != ResolutionStatus.AMBIGUOUS:
            continue
        mention = Mention("player", value, 0, 0, [Candidate(c.id, c.display_name) for c in res.candidates or []])
        if not names_distinct(mention.candidates):
            return None
        chosen, pick_notes, others = _pick_player(mention, facts)
        if chosen is None:
            options = [
                InterpretationOption(question=_replace(question, value, c.display_name), label=f"{c.display_name} ({_describe(c, facts)})")
                for c in others[:MAX_OPTIONS]
            ]
            return None, Interpretation(
                confidence=Confidence.LOW, options=options,
                needed=f"“{value}” matches {len(mention.candidates)} players — which one did you mean?",
            )
        replacements[value] = chosen.display_name
        notes += pick_notes
        alternatives += [
            InterpretationOption(question=_replace(canonical, value, c.display_name), label=f"{c.display_name} ({_describe(c, facts)})")
            for c in others[:2]
        ]
        canonical = _replace(canonical, value, chosen.display_name)
    if not replacements:
        return None
    return replacements, Interpretation(
        confidence=Confidence.MEDIUM, canonical_question=canonical, assumptions=notes, options=alternatives[:MAX_OPTIONS],
    )


def query_player_names(query: StructuredQuery) -> list[str]:
    return [v for v in (query.player, query.batter, query.bowler, *(query.players or [])) if v]


def apply_replacements(query: StructuredQuery, replacements: dict[str, str]) -> StructuredQuery:
    def sub(v):
        return replacements.get(v, v) if v else v

    return query.model_copy(update={
        "player": sub(query.player), "batter": sub(query.batter), "bowler": sub(query.bowler),
        "players": [sub(p) for p in query.players] if query.players else query.players,
    })


def _replace(question: str, old: str, new: str) -> str:
    pattern = re.compile(r"\b" + re.escape(old) + r"\b", re.IGNORECASE)
    return pattern.sub(new, question, count=1) if pattern.search(question) else question


def _describe(c: Candidate, facts) -> str:
    info = facts.get(c.id)
    if info is None:
        return "no IPL appearances in the data"
    role = {"batting": "mainly a batter", "bowling": "mainly a bowler"}.get(info.primary_role or "", "bats and bowls")
    return f"{role}; batted or bowled in {info.matches} IPL {'match' if info.matches == 1 else 'matches'}"
