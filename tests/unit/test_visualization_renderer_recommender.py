"""Unit tests for `visualization.plotly_renderer`/`recommender`/`svg` -- figure
STRUCTURE/data (trace counts, x/y values, layout), never pixels."""

import plotly.graph_objects as go

from ipl_intelligence.match_intelligence.match import build_match_intelligence
from ipl_intelligence.match_intelligence.models import MatchIntelligence, VisualizationRecommendation
from ipl_intelligence.visualization import builders as b
from ipl_intelligence.visualization.plotly_renderer import render
from ipl_intelligence.visualization.recommender import recommend
from ipl_intelligence.visualization.spec import unsupported_spec
from ipl_intelligence.visualization.svg import build_innings_flow_svg


def test_render_produces_a_figure_with_correct_trace_count(match_intelligence_db):
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    spec = b.build_score_progression_spec(mi)
    fig = render(spec)
    assert isinstance(fig, go.Figure)
    assert len(fig.data) == 2  # two innings series


def test_render_dual_axis_chart_sets_yaxis2(match_intelligence_db):
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    spec = b.build_chase_pressure_spec(mi)
    fig = render(spec)
    assert fig.layout.yaxis2 is not None


def test_render_unsupported_spec_never_raises_and_shows_reason():
    spec = unsupported_spec("wagon_wheel", "Cricsheet does not provide shot-direction coordinates.")
    fig = render(spec)
    assert isinstance(fig, go.Figure)
    assert len(fig.data) == 0
    assert "shot-direction" in fig.layout.annotations[0].text


def test_render_horizontal_bar_orientation(match_intelligence_db):
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    spec = b.build_partnerships_spec(mi)
    fig = render(spec)
    assert fig.data[0].orientation == "h"


def test_render_horizontal_bar_does_not_swap_x_and_y():
    """Regression test: a horizontal-bar `DataSeries` stores its numeric value in
    `SeriesPoint.x` and its category label in `y` -- the renderer must map `x`
    straight to Plotly's numeric `x` (bar length) and `y` straight to Plotly's
    categorical `y`, matching Plotly's own `orientation="h"` convention with no swap.
    An earlier version of `_trace_for_series` swapped them, which made every
    horizontal chart (leaderboard, partnerships) render with player/pair names on the
    numeric axis and run values on the categorical axis -- caught by inspecting a real
    generated leaderboard chart, not by this test file, which is exactly why this
    checks the actual trace values now rather than only the `orientation` flag."""
    from ipl_intelligence.analytics.models import BattingStats

    rows = [
        BattingStats(
            player_id="p1", display_name="Player One", matches=1, innings=1, not_outs=0, runs=500, balls_faced=100,
            highest_score=100, highest_score_is_not_out=False, average=50.0, average_undefined_reason=None,
            strike_rate=130.0, strike_rate_undefined_reason=None, fours=10, sixes=5, dot_balls=20,
            dot_ball_percentage=20.0, thirties_plus=2, fifties=1, hundreds=1, meets_qualification=True,
        ),
        BattingStats(
            player_id="p2", display_name="Player Two", matches=1, innings=1, not_outs=0, runs=300, balls_faced=90,
            highest_score=80, highest_score_is_not_out=False, average=30.0, average_undefined_reason=None,
            strike_rate=110.0, strike_rate_undefined_reason=None, fours=8, sixes=2, dot_balls=25,
            dot_ball_percentage=25.0, thirties_plus=1, fifties=1, hundreds=0, meets_qualification=True,
        ),
    ]
    spec = b.build_leaderboard_spec("runs", rows)
    fig = render(spec)
    trace = fig.data[0]
    assert list(trace.x) == [500, 300]  # numeric run values on Plotly's x
    assert list(trace.y) == ["Player One", "Player Two"]  # player names on Plotly's y


# --- recommender ------------------------------------------------------------------------


def test_recommend_for_match_intelligence_reuses_its_own_recommendations(match_intelligence_db):
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    recs = recommend("match_intelligence", mi)
    assert recs == mi.visualization_recommendations


def test_recommend_for_leaderboard():
    recs = recommend("leaderboard", [1])  # non-empty placeholder result
    assert any(r.spec_type == "leaderboard" for r in recs)


def test_recommend_empty_result_returns_nothing():
    assert recommend("leaderboard", []) == []
    assert recommend("leaderboard", None) == []


def test_recommend_unknown_result_type_returns_nothing():
    assert recommend("not_a_real_intent", [1]) == []


# --- SVG diagrams ------------------------------------------------------------------------


def test_innings_flow_svg_contains_partnership_data(match_intelligence_db):
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    svg = build_innings_flow_svg(mi, 1)
    assert svg.startswith("<svg")
    assert "18" in svg  # first partnership's runs
    assert "Player One" in svg


def test_innings_flow_svg_handles_no_partnerships():
    empty = MatchIntelligence(
        match_id="empty", season_raw="2023", start_date="2023-01-01", venue_id="v", venue_display_name=None,
        teams=["A", "B"], toss_winner=None, toss_decision=None, winner=None, eliminator_winner=None, win_by_runs=None, win_by_wickets=None,
        result_special=None, dls_applied=False, innings=[], over_states=[], partnerships=[], collapses=[],
        swings=[], chase_pressure=[], turning_points=[], visualization_recommendations=[],
    )
    svg = build_innings_flow_svg(empty, 1)
    assert svg.startswith("<svg")
    assert "No partnerships" in svg
