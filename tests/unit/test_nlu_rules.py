"""Unit tests for `ipl_intelligence.nlu.rules.parse` -- representative wording across
every supported question family, plus ambiguity/unsupported/malformed outcomes.
Uses the same `resolution_db` fixture as the Phase 5 query-engine tests (players V
Kohli/T Kohli/MS Dhoni/RG Sharma/R Sharma/SK Raina, teams csk/mi/rcb_old/rcb_new) since
`_try_vs_clause` consults real resolution to disambiguate MATCHUP vs. PLAYER_VS_TEAM.
"""

import pytest

from ipl_intelligence.nlu.model import ParseStatus
from ipl_intelligence.nlu.rules import parse
from ipl_intelligence.query_engine.model import DiscoveryRole, QueryIntent, StatType


# --- player stats --------------------------------------------------------------------


@pytest.mark.parametrize(
    "question, expected_season, expected_phase",
    [
        ("MS Dhoni stats", None, None),
        ("MS Dhoni career stats", None, None),
        ("MS Dhoni stats in 2016", "2016", None),
        ("How did MS Dhoni perform in 2016?", "2016", None),
    ],
)
def test_player_stats_career_and_season(resolution_db, question, expected_season, expected_phase):
    result = parse(question, resolution_db)
    assert result.status == ParseStatus.PARSED
    assert result.query.intent == QueryIntent.PLAYER_STATS
    assert result.query.player == "ms dhoni"
    assert result.query.season == expected_season
    assert result.query.phase == expected_phase


def test_phase_stats_defaults_batting_without_metric_word():
    result = parse("MS Dhoni death overs stats", None)
    assert result.status == ParseStatus.PARSED
    assert result.query.phase == "death"
    assert result.query.stat_type == StatType.BATTING


def test_phase_stats_infers_bowling_from_economy_word():
    result = parse("Bumrah death overs economy", None)
    assert result.status == ParseStatus.PARSED
    assert result.query.phase == "death"
    assert result.query.stat_type == StatType.BOWLING


# --- matchup / player-vs-team disambiguation ------------------------------------------


def test_matchup_when_right_side_resolves_as_player(resolution_db):
    result = parse("MS Dhoni vs SK Raina", resolution_db)
    assert result.status == ParseStatus.PARSED
    assert result.query.intent == QueryIntent.MATCHUP
    assert result.query.batter == "ms dhoni"
    assert result.query.bowler == "sk raina"


def test_matchup_with_phase(resolution_db):
    result = parse("MS Dhoni vs SK Raina in death overs", resolution_db)
    assert result.status == ParseStatus.PARSED
    assert result.query.intent == QueryIntent.MATCHUP
    assert result.query.phase == "death"


def test_player_vs_team_when_right_side_resolves_as_team(resolution_db):
    result = parse("MS Dhoni vs Chennai Super Kings", resolution_db)
    assert result.status == ParseStatus.PARSED
    assert result.query.intent == QueryIntent.PLAYER_VS_TEAM
    assert result.query.player == "ms dhoni"
    assert result.query.opponent_team == "chennai super kings"


def test_player_vs_team_via_nickname_and_how_does_phrasing(resolution_db):
    result = parse("How does MS Dhoni perform against Chennai?", resolution_db)
    assert result.status == ParseStatus.PARSED
    assert result.query.intent == QueryIntent.PLAYER_VS_TEAM
    assert result.query.opponent_team == "csk"


def test_vs_clause_ambiguous_intent_when_neither_side_resolves(resolution_db):
    result = parse("MS Dhoni vs Zzznotarealname", resolution_db)
    assert result.status == ParseStatus.AMBIGUOUS_INTENT
    assert set(result.intent_candidates) == {QueryIntent.PLAYER_VS_TEAM, QueryIntent.MATCHUP}


# --- leaderboards ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "question, stat_type, metric, phase",
    [
        ("most IPL runs", StatType.BATTING, "runs", None),
        ("highest strike rate", StatType.BATTING, "strike_rate", None),
        ("top wicket takers", StatType.BOWLING, "wickets", None),
        ("best death over hitters", StatType.BATTING, "strike_rate", "death"),
        ("highest death overs strike rate", StatType.BATTING, "strike_rate", "death"),
        ("best death bowler by economy", StatType.BOWLING, "economy", "death"),
    ],
)
def test_leaderboard_phrases(question, stat_type, metric, phase):
    result = parse(question, None)
    assert result.status == ParseStatus.PARSED
    assert result.query.intent == QueryIntent.LEADERBOARD
    assert result.query.stat_type == stat_type
    assert result.query.metric == metric
    assert result.query.phase == phase


def test_leaderboard_qualification():
    result = parse("top strike rate minimum 500 balls", None)
    assert result.status == ParseStatus.PARSED
    assert result.query.min_sample_size == 500


def test_leaderboard_at_venue():
    result = parse("top scorers at Wankhede", None)
    assert result.status == ParseStatus.PARSED
    assert result.query.intent == QueryIntent.LEADERBOARD
    assert result.query.venue == "wankhede"


# --- comparisons -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "question",
    ["compare MS Dhoni and SK Raina", "MS Dhoni vs SK Raina comparison", "compare MS Dhoni and SK Raina in 2019"],
)
def test_compare(question):
    result = parse(question, None)
    assert result.status == ParseStatus.PARSED
    assert result.query.intent == QueryIntent.COMPARE_PLAYERS
    assert result.query.players == ["ms dhoni", "sk raina"]


# --- venue ---------------------------------------------------------------------------------


def test_player_at_venue():
    result = parse("MS Dhoni at Wankhede", None)
    assert result.status == ParseStatus.PARSED
    assert result.query.intent == QueryIntent.PLAYER_AT_VENUE
    assert result.query.player == "ms dhoni"
    assert result.query.venue == "wankhede"


# --- record search -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "question, search_target, threshold_field, threshold_value",
    [
        ("MS Dhoni innings above 100", "batting_innings", "min_runs", 100),
        ("show matches where SK Raina scored 100+", "batting_innings", "min_runs", 100),
        ("Bumrah spells with 4+ wickets", "bowling_innings", "min_wickets", 4),
        ("matches with 400+ aggregate runs", "match_aggregate_runs", "min_total_runs", 400),
        ("show successful chases above 200", "successful_chases", "min_runs", 200),
    ],
)
def test_record_search(question, search_target, threshold_field, threshold_value):
    result = parse(question, None)
    assert result.status == ParseStatus.PARSED
    assert result.query.intent == QueryIntent.RECORD_SEARCH
    assert result.query.search_target.value == search_target
    assert getattr(result.query.search_thresholds, threshold_field) == threshold_value


# --- matchup discovery -----------------------------------------------------------------------


def test_matchup_discovery_who_dismissed_most():
    result = parse("Who dismissed SK Raina most?", None)
    assert result.status == ParseStatus.PARSED
    assert result.query.intent == QueryIntent.MATCHUP_DISCOVERY
    assert result.query.player == "sk raina"
    assert result.query.discovery_role == DiscoveryRole.BATTER
    assert result.query.metric == "dismissals"


# --- Hinglish ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "question, intent",
    [
        ("MS Dhoni ne 2016 me kitne runs banaye?", QueryIntent.PLAYER_STATS),
        ("MS Dhoni death overs me kaisa perform karta hai?", QueryIntent.PLAYER_STATS),
        ("SK Raina ko sabse zyada kis bowler ne out kiya?", QueryIntent.MATCHUP_DISCOVERY),
        ("MS Dhoni aur SK Raina ko compare karo", QueryIntent.COMPARE_PLAYERS),
        ("SK Raina ke against MS Dhoni ka record batao", QueryIntent.MATCHUP),
    ],
)
def test_hinglish_examples(question, intent):
    result = parse(question, None)
    assert result.status == ParseStatus.PARSED
    assert result.query.intent == intent


def test_hinglish_season_extracted():
    result = parse("MS Dhoni ne 2016 me kitne runs banaye?", None)
    assert result.query.season == "2016"


# --- ambiguity / unsupported / malformed --------------------------------------------------------


def test_single_letter_initial_a_is_not_stripped_as_the_article():
    """Phase 12 regression: "A" is a genuine Cricsheet first-initial for 28 real
    players in this dataset (e.g. "A Kumble", "A Mishra", "A Nehra") -- `strip_fillers`
    used to also treat a leading "a" as the English article and strip it, silently
    reducing "A Mishra" to a bare "mishra" and turning an unambiguous, correctly
    disambiguated name into a false ambiguous-player result. See docs/DECISIONS.md
    "Phase 12"."""
    result = parse("A Mishra wickets stats", None)
    assert result.status == ParseStatus.PARSED
    assert result.query.player == "a mishra"


def test_bare_surname_is_still_parsed_but_defers_ambiguity_to_phase5():
    """Phase 6 doesn't second-guess an entity span it extracted -- "Singh stats" is a
    well-formed PLAYER_STATS parse; Phase 5's real ambiguous-player result (42
    candidates for "Singh") is what actually surfaces the ambiguity when executed."""
    result = parse("Singh stats", None)
    assert result.status == ParseStatus.PARSED
    assert result.query.player == "singh"


@pytest.mark.parametrize(
    "question, concept",
    [
        ("Who is the most clutch IPL player ever?", "clutch"),
        # "Why did RCB lose this match?" and "What was the turning point of the
        # match?" moved to tests/unit/test_nlu_investigation.py as of Phase 9 -- both
        # are now recognized, supported investigation questions, not unsupported
        # concepts (see docs/DECISIONS.md "Phase 9: stale unsupported-concept
        # keywords removed"). "why did the umpire" below stays a genuine unsupported
        # causal question (no investigation template covers umpiring decisions).
        ("Why did the umpire give that decision?", "why did"),
    ],
)
def test_unsupported_concepts(question, concept):
    result = parse(question, None)
    assert result.status == ParseStatus.UNSUPPORTED
    assert result.unsupported_concept == concept


@pytest.mark.parametrize("question", ["", "   ", "12345", "####", "asdkjf qwerty zzz foo bar baz qux"])
def test_malformed(question):
    result = parse(question, None)
    assert result.status == ParseStatus.MALFORMED


# --- explicit role words ("batting"/"bowling") are a stat_type slot, not part of a name ---


@pytest.mark.parametrize(
    "question, player, stat_type, season",
    [
        ("Virat Kohli batting stats", "virat kohli", StatType.BATTING, None),
        ("Kohli batting stats", "kohli", StatType.BATTING, None),
        ("V Kohli batting stats in 2016", "v kohli", StatType.BATTING, "2016"),
        ("MS Dhoni bowling stats", "ms dhoni", StatType.BOWLING, None),
        ("batting stats of MS Dhoni", "ms dhoni", StatType.BATTING, None),
        ("bowling record of RG Sharma", "rg sharma", StatType.BOWLING, None),
        ("A Kumble bowling stats", "a kumble", StatType.BOWLING, None),  # the initial "A" survives
    ],
)
def test_role_word_is_extracted_not_left_in_the_name(question, player, stat_type, season):
    result = parse(question, None)
    assert result.status == ParseStatus.PARSED and result.matched_rule == "player_stats_fallback"
    assert result.query.intent == QueryIntent.PLAYER_STATS
    assert result.query.player == player
    assert result.query.stat_type == stat_type
    assert result.query.season == season


def test_explicit_role_overrides_metric_inference():
    """An explicit "batting" wins over the bowling-word inference default."""
    result = parse("MS Dhoni batting stats", None)
    assert result.query.stat_type == StatType.BATTING


# --- leaderboards behind a question lead-in and/or with a phase / season -------------


@pytest.mark.parametrize(
    "question, stat_type, metric, phase, season",
    [
        ("Who has the best economy in the death overs?", StatType.BOWLING, "economy", "death", None),
        ("best economy in the death overs", StatType.BOWLING, "economy", "death", None),
        ("who has the lowest economy in the powerplay", StatType.BOWLING, "economy", "powerplay", None),
        ("who has the most runs in 2016", StatType.BATTING, "runs", None, "2016"),
        ("most runs in 2016", StatType.BATTING, "runs", None, "2016"),
        ("who has scored the most runs", StatType.BATTING, "runs", None, None),
        ("which bowler has taken the most wickets", StatType.BOWLING, "wickets", None, None),
        ("who has the highest strike rate in the death overs", StatType.BATTING, "strike_rate", "death", None),
    ],
)
def test_leaderboard_with_lead_in_phase_or_season(question, stat_type, metric, phase, season):
    result = parse(question, None)
    assert result.status == ParseStatus.PARSED and result.matched_rule == "leaderboard"
    assert result.query.intent == QueryIntent.LEADERBOARD
    assert result.query.stat_type == stat_type
    assert result.query.metric == metric
    assert result.query.phase == phase
    assert result.query.season == season


@pytest.mark.parametrize(
    "question",
    [
        "who has the best",  # a lead-in with no known leaderboard phrase
        "who has the best death over hitters in the powerplay",  # contradictory phases -- never guessed
        "who has the most",
    ],
)
def test_question_words_never_become_a_player_name(question):
    result = parse(question, None)
    assert result.status != ParseStatus.PARSED or result.query.intent != QueryIntent.PLAYER_STATS


def test_existing_phrasings_unchanged():
    assert parse("MS Dhoni stats", None).query.player == "ms dhoni"
    assert parse("best economy", None).query.phase is None
    assert parse("most runs", None).query.metric == "runs"
