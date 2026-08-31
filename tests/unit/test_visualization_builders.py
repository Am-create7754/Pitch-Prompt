"""Unit tests for `visualization.spec`/`builders` -- spec schema, correct series
values, wicket markers, phase boundaries, target lines, annotations, partnership
values, collapse highlights, qualification/sample-size metadata, empty-data behavior,
and unsupported-visualization behavior (this phase's requirement 34). Tests figure
STRUCTURE/DATA, never pixels -- no screenshot comparison anywhere in this file.
"""

from ipl_intelligence.analytics.models import BattingStats, Matchup
from ipl_intelligence.match_intelligence.match import build_match_intelligence
from ipl_intelligence.match_intelligence.models import CollapseCriteria
from ipl_intelligence.visualization import builders as b
from ipl_intelligence.visualization.spec import VisualizationSpec


def _mi(match_intelligence_db, **kwargs):
    return build_match_intelligence("mi1", connection=match_intelligence_db, **kwargs)


# --- score progression -----------------------------------------------------------------


def test_score_progression_has_one_series_per_innings(match_intelligence_db):
    spec = b.build_score_progression_spec(_mi(match_intelligence_db))
    assert isinstance(spec, VisualizationSpec)
    assert spec.supported is True
    assert {s.name for s in spec.series} == {"Home", "Away"}
    home_series = next(s for s in spec.series if s.name == "Home")
    assert home_series.points[-1].y == 36  # final score, matches match_intelligence


def test_score_progression_has_a_target_reference_line(match_intelligence_db):
    spec = b.build_score_progression_spec(_mi(match_intelligence_db))
    assert any(line.value == 37 for line in spec.reference_lines)


def test_score_progression_has_wicket_annotations(match_intelligence_db):
    spec = b.build_score_progression_spec(_mi(match_intelligence_db))
    wicket_annotations = [a for a in spec.annotations if a.kind == "wicket"]
    assert len(wicket_annotations) == 3  # 2 in innings 1, 1 in innings 2


def test_phase_boundary_annotations_at_expected_overs():
    """The fixture's 4-over innings never reaches a real phase boundary (powerplay
    ends at over 6) -- tested directly against the helper instead with a realistic
    20-over span."""
    annotations = b._phase_boundary_annotations(20)
    boundary_overs = {a.x for a in annotations}
    assert {6, 15, 20} <= boundary_overs


def test_score_progression_collapse_highlighting(match_intelligence_db):
    mi = _mi(match_intelligence_db, collapse_criteria=CollapseCriteria(min_wickets=2, max_runs=5))
    spec = b.build_score_progression_spec(mi, highlight_collapses=True)
    assert any(a.kind == "collapse" for a in spec.annotations)


def test_collapse_highlight_unsupported_when_no_collapse_detected(match_intelligence_db):
    spec = b.build_collapse_highlight_spec(_mi(match_intelligence_db))  # default criteria -> no collapse
    assert spec.supported is False
    assert spec.unsupported_reason


def test_collapse_highlight_supported_when_a_collapse_exists(match_intelligence_db):
    mi = _mi(match_intelligence_db, collapse_criteria=CollapseCriteria(min_wickets=2, max_runs=5))
    spec = b.build_collapse_highlight_spec(mi)
    assert spec.supported is True


# --- chase pressure ---------------------------------------------------------------------


def test_chase_pressure_dual_axis(match_intelligence_db):
    spec = b.build_chase_pressure_spec(_mi(match_intelligence_db))
    axes = {s.axis for s in spec.series}
    assert axes == {"y", "y2"}  # run rate and wickets-remaining kept on separate axes
    wickets_series = next(s for s in spec.series if s.name == "Wickets remaining")
    assert [pt.y for pt in wickets_series.points] == [10, 10, 9, 9]


def test_chase_pressure_unsupported_when_no_chase(match_intelligence_db):
    from ipl_intelligence.match_intelligence.models import MatchIntelligence

    mi = _mi(match_intelligence_db)
    no_chase = mi.model_copy(update={"chase_pressure": []})
    spec = b.build_chase_pressure_spec(no_chase)
    assert spec.supported is False


# --- over-by-over runs -------------------------------------------------------------------


def test_over_by_over_runs_values(match_intelligence_db):
    spec = b.build_over_by_over_runs_spec(_mi(match_intelligence_db), innings_number=1)
    series = spec.series[0]
    assert [pt.y for pt in series.points] == [12, 6, 2, 16]


# --- partnerships -------------------------------------------------------------------------


def test_partnerships_spec_values_and_metadata(match_intelligence_db):
    spec = b.build_partnerships_spec(_mi(match_intelligence_db), innings_number=1)
    runs = sorted(pt.x for pt in spec.series[0].points)
    assert runs == [2, 16, 18]
    unbeaten = [pt for pt in spec.series[0].points if pt.meta["unbeaten"]]
    assert len(unbeaten) == 1


def test_partnerships_unsupported_for_empty_match():
    from ipl_intelligence.match_intelligence.models import MatchIntelligence

    empty = MatchIntelligence(
        match_id="empty", season_raw="2023", start_date="2023-01-01", venue_id="v", venue_display_name=None,
        teams=["A", "B"], toss_winner=None, toss_decision=None, winner=None, eliminator_winner=None, win_by_runs=None, win_by_wickets=None,
        result_special=None, dls_applied=False, innings=[], over_states=[], partnerships=[], collapses=[],
        swings=[], chase_pressure=[], turning_points=[], visualization_recommendations=[],
    )
    spec = b.build_partnerships_spec(empty)
    assert spec.supported is False


# --- matchup --------------------------------------------------------------------------------


def test_matchup_spec_shows_sample_size():
    matchup = Matchup(
        batter_id="p1", batter_display_name="P One", bowler_id="p2", bowler_display_name="P Two",
        matches=2, innings=2, runs=20, balls=10, strike_rate=200.0, strike_rate_undefined_reason=None,
        dismissals=1, dot_balls=3, dot_ball_percentage=30.0, fours=2, sixes=1, boundary_runs=14, sample_size=10,
    )
    spec = b.build_matchup_spec(matchup)
    assert spec.source["sample_size"] == 10
    assert spec.source["small_sample"] is True  # below _MATCHUP_MIN_SAMPLE_BALLS
    assert "10 balls" in spec.subtitle


def test_matchup_unsupported_for_never_faced_pair():
    matchup = Matchup(
        batter_id="p1", batter_display_name="P One", bowler_id="p2", bowler_display_name="P Two",
        matches=0, innings=0, runs=0, balls=0, strike_rate=None, strike_rate_undefined_reason="no_balls_faced",
        dismissals=0, dot_balls=0, dot_ball_percentage=None, fours=0, sixes=0, boundary_runs=0, sample_size=0,
    )
    spec = b.build_matchup_spec(matchup)
    assert spec.supported is False


# --- leaderboard ----------------------------------------------------------------------------


def _batting_stats(name: str, runs: int, meets_qualification: bool) -> BattingStats:
    return BattingStats(
        player_id=name, display_name=name, matches=10, innings=10, not_outs=1, runs=runs, balls_faced=100,
        highest_score=50, highest_score_is_not_out=False, average=20.0, average_undefined_reason=None,
        strike_rate=120.0, strike_rate_undefined_reason=None, fours=5, sixes=2, dot_balls=30,
        dot_ball_percentage=30.0, thirties_plus=2, fifties=1, hundreds=0, meets_qualification=meets_qualification,
    )


def test_leaderboard_preserves_qualification_metadata():
    rows = [_batting_stats("A", 500, True), _batting_stats("B", 400, False)]
    spec = b.build_leaderboard_spec("runs", rows)
    assert spec.source["qualification_met"] == {"A": True, "B": False}
    assert [pt.x for pt in spec.series[0].points] == [500, 400]


def test_leaderboard_unsupported_for_empty_result():
    spec = b.build_leaderboard_spec("runs", [])
    assert spec.supported is False


# --- player comparison -----------------------------------------------------------------------


def test_player_comparison_sample_sizes():
    rows = [_batting_stats("A", 500, True), _batting_stats("B", 400, True)]
    spec = b.build_player_comparison_spec(rows)
    assert spec.source["sample_sizes"] == {"A": 100, "B": 100}
    metric_names = {s.name for s in spec.series}
    assert {"runs", "average", "strike rate"} <= metric_names
