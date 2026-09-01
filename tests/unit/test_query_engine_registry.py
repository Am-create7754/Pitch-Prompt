"""Unit tests for `ipl_intelligence.query_engine.registry` -- the operation registry
itself (every `QueryIntent` has a spec, required fields are as documented) and the
small pure helpers that translate a `CanonicalQuery` into `AnalyticsFilters`/
`Qualification`/ranking args. Routing to a real analytics handler end-to-end is
covered by the golden tests (tests/golden/test_query_engine_reference.py), which run
against the real dataset rather than a synthetic one.
"""

import pytest

from ipl_intelligence.analytics.filters import AnalyticsFilters
from ipl_intelligence.query_engine.model import CanonicalQuery, QueryIntent, Ranking, RankingDirection, StatType
from ipl_intelligence.query_engine.registry import (
    OPERATIONS,
    _qualification_for,
    _ranking_ascending,
    _ranking_limit,
    _to_filters,
    get_operation,
)


def test_every_query_intent_has_an_operation():
    for intent in QueryIntent:
        assert intent in OPERATIONS


def test_get_operation_returns_spec_for_known_intent():
    spec = get_operation(QueryIntent.LEADERBOARD)
    assert spec.intent == QueryIntent.LEADERBOARD
    assert spec.required_fields == ("stat_type", "metric")


def test_get_operation_raises_for_unknown_intent():
    with pytest.raises(KeyError):
        get_operation("not_a_real_intent")


def test_matchup_required_fields_are_batter_and_bowler():
    spec = get_operation(QueryIntent.MATCHUP)
    assert spec.required_fields == ("batter", "bowler")
    assert spec.supports_stat_type is False


def test_record_search_required_fields():
    spec = get_operation(QueryIntent.RECORD_SEARCH)
    assert spec.required_fields == ("search_target", "search_thresholds")


def test_to_filters_maps_canonical_query_fields():
    query = CanonicalQuery(
        intent=QueryIntent.PLAYER_STATS,
        team_id="csk",
        opponent_team_id="mi",
        venue_id="wankhede",
        season="2016",
        phase="death",
    )
    filters = _to_filters(query, player_id="p1")
    assert filters == AnalyticsFilters(
        player_id="p1", team_id="csk", opponent_team_id="mi", venue_id="wankhede", season="2016", phase="death"
    )


def test_qualification_for_none_sample_size_defers_to_the_metrics_own_default():
    """`None` (not `NO_QUALIFICATION`) is the correct return here -- it lets
    `batting_leaderboard`/`bowling_leaderboard`'s own `qualification is None ->
    DEFAULT_QUALIFICATIONS[metric]` fallback fire for a plain "highest strike rate"
    question with no explicit "minimum N balls" phrase. Returning the concrete
    `NO_QUALIFICATION` object here (as this test used to assert) silently defeated
    that fallback for every real LEADERBOARD caller (CLI/API/agent) -- found and
    fixed in Phase 12, see docs/DECISIONS.md."""
    query = CanonicalQuery(intent=QueryIntent.LEADERBOARD, stat_type=StatType.BATTING)
    assert _qualification_for(query) is None


def test_qualification_for_batting_uses_balls_faced():
    query = CanonicalQuery(intent=QueryIntent.LEADERBOARD, stat_type=StatType.BATTING, min_sample_size=200)
    qualification = _qualification_for(query)
    assert qualification.min_balls_faced == 200


def test_qualification_for_bowling_uses_legal_balls_bowled():
    query = CanonicalQuery(intent=QueryIntent.LEADERBOARD, stat_type=StatType.BOWLING, min_sample_size=120)
    qualification = _qualification_for(query)
    assert qualification.min_legal_balls_bowled == 120


def test_ranking_ascending_none_when_no_ranking():
    query = CanonicalQuery(intent=QueryIntent.LEADERBOARD)
    assert _ranking_ascending(query) is None


def test_ranking_ascending_reflects_direction():
    query = CanonicalQuery(
        intent=QueryIntent.LEADERBOARD, ranking=Ranking(metric="economy", direction=RankingDirection.ASC)
    )
    assert _ranking_ascending(query) is True


def test_ranking_limit_defaults_to_ten():
    query = CanonicalQuery(intent=QueryIntent.LEADERBOARD)
    assert _ranking_limit(query) == 10


def test_ranking_limit_uses_ranking_value():
    query = CanonicalQuery(intent=QueryIntent.LEADERBOARD, ranking=Ranking(metric="runs", limit=5))
    assert _ranking_limit(query) == 5
