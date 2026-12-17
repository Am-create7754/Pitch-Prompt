"""Deterministic visualization recommender (this phase's requirement 14): given a
result TYPE, suggest which chart(s) add analytical value -- never every chart that
happens to be available. `result_type` uses the same string values as
`query_engine.model.QueryIntent` (plus `"match_intelligence"` for Phase 8), so a
caller already holding a `CanonicalQuery`/`MatchIntelligence` can call this with no
translation: `recommend(canonical_query.intent.value, query_result.data)`.

Returns recommendations only -- never chart data. Building the actual
`VisualizationSpec` is a separate step (`builders.py`) so a caller can inspect what's
recommended before paying to construct it.
"""

from __future__ import annotations

from ipl_intelligence.match_intelligence.models import MatchIntelligence, VisualizationRecommendation

_STATIC_RECOMMENDATIONS: dict[str, list[VisualizationRecommendation]] = {
    "player_stats": [
        VisualizationRecommendation(spec_type="season_trend", title="Season trend", reason="Shows how this player's figures have moved across seasons."),
    ],
    "player_vs_team": [
        VisualizationRecommendation(spec_type="player_comparison", title="Vs. team breakdown", reason="A single-player result compares cleanly as a small bar chart."),
    ],
    "player_at_venue": [
        VisualizationRecommendation(spec_type="player_comparison", title="At-venue breakdown", reason="A single-player result compares cleanly as a small bar chart."),
    ],
    "matchup": [
        VisualizationRecommendation(spec_type="matchup", title="Matchup comparison", reason="A compact bar chart of the head-to-head metrics, with sample size shown."),
    ],
    "matchup_discovery": [
        VisualizationRecommendation(spec_type="leaderboard", title="Ranked opponents", reason="A ranked list of opponents is a horizontal-bar leaderboard shape."),
    ],
    "compare_players": [
        VisualizationRecommendation(spec_type="player_comparison", title="Comparison bars", reason="Grouped bars compare players on the same metrics under the same filters."),
        VisualizationRecommendation(spec_type="season_trend", title="Season trend", reason="Adds a progression view if season-by-season data is fetched too."),
    ],
    "leaderboard": [
        VisualizationRecommendation(spec_type="leaderboard", title="Ranking bars", reason="A horizontal ranking chart is the standard, readable shape for a qualified leaderboard."),
    ],
    "record_search": [
        VisualizationRecommendation(spec_type="leaderboard", title="Matching records", reason="A ranked list of matching innings/records reads well as a horizontal bar chart."),
    ],
}


def recommend(result_type: str, result: object = None) -> list[VisualizationRecommendation]:
    """No chart is recommended for a `result_type` this function doesn't recognize, or
    for an empty/None result -- an empty recommendation list is the honest answer,
    never a guess."""
    if result_type == "match_intelligence" and isinstance(result, MatchIntelligence):
        return result.visualization_recommendations
    if result is None:
        return []
    if isinstance(result, list) and not result:
        return []
    return _STATIC_RECOMMENDATIONS.get(result_type, [])
