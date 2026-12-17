"""Unit tests for `match_intelligence.match.build_match_intelligence` -- the
top-level orchestrator -- against `match_intelligence_db`, plus `MatchNotFoundError`
and a from-scratch zero-event (no wickets, no chase) scenario."""

import pytest

from ipl_intelligence.analytics.matches import MatchNotFoundError
from ipl_intelligence.match_intelligence.match import build_match_intelligence
from ipl_intelligence.match_intelligence.models import MatchIntelligence


def test_build_match_intelligence_end_to_end(match_intelligence_db):
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    assert isinstance(mi, MatchIntelligence)
    assert mi.teams == ["Home", "Away"]
    assert mi.winner == "Away"
    assert len(mi.innings) == 2
    assert mi.innings[0].runs == 36 and mi.innings[0].wickets == 2
    assert mi.innings[1].runs == 37 and mi.innings[1].wickets == 1
    assert mi.innings[1].is_chase is True
    assert mi.innings[1].chase_successful is True
    assert len(mi.partnerships) == 5
    assert len(mi.chase_pressure) == 4
    assert len(mi.turning_points) > 0


def test_build_match_intelligence_unknown_match_raises(match_intelligence_db):
    with pytest.raises(MatchNotFoundError):
        build_match_intelligence("does-not-exist", connection=match_intelligence_db)


def test_match_intelligence_does_not_embed_the_full_delivery_dump(match_intelligence_db):
    """This phase's requirement 11: `MatchIntelligence` composes summaries, never a
    duplicated per-delivery dump."""
    assert "deliveries" not in MatchIntelligence.model_fields
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    # over_states is the compact per-over summary (8 rows for this fixture), not the
    # 48-delivery full reconstruction.
    assert len(mi.over_states) == 8


def test_visualization_recommendations_reflect_match_content(match_intelligence_db):
    from ipl_intelligence.match_intelligence.models import CollapseCriteria

    # The fixture's innings only ever loses 1-2 wickets total, below the module
    # default (min_wickets=4) -- pass a criterion matching this fixture's scale to
    # exercise the "collapse detected -> recommend collapse_highlight" behavior.
    mi = build_match_intelligence(
        "mi1", connection=match_intelligence_db, collapse_criteria=CollapseCriteria(min_wickets=2, max_runs=5)
    )
    spec_types = {r.spec_type for r in mi.visualization_recommendations}
    assert "score_progression" in spec_types
    assert "chase_pressure" in spec_types  # this match had a chase
    assert "partnerships" in spec_types
    assert "collapse_highlight" in spec_types  # a collapse was detected under this criterion


def test_no_recommendation_for_a_default_criteria_collapse_below_threshold(match_intelligence_db):
    """The fixture's innings only ever lose 1-2 wickets -- below the module's default
    `min_wickets=4` -- so no `collapse_highlight` recommendation under the default."""
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    spec_types = {r.spec_type for r in mi.visualization_recommendations}
    assert mi.collapses == []
    assert "collapse_highlight" not in spec_types


def test_zero_event_innings_produces_no_collapses_or_swings():
    """An innings with no wickets and flat scoring should produce zero collapse/swing
    events, not spurious ones -- constructed as a minimal standalone scenario."""
    import duckdb

    con = duckdb.connect(":memory:")
    deliveries = []
    score = 0
    for over in range(2):
        for seq in range(6):
            idx = over * 6 + seq
            score += 4
            deliveries.append(
                dict(
                    match_id="zero1", innings_number=1, delivery_id=f"zero1_1_{idx}", delivery_index=idx,
                    over_number=over, delivery_sequence_in_over=seq, is_legal_delivery=True,
                    legal_ball_number=idx + 1, batter_id="Z1", non_striker_id="Z2", bowler_id="ZB",
                    batter_runs=4, total_runs=4, is_wicket=False,
                    innings_runs_after_delivery=score, innings_wickets_after_delivery=0,
                    batting_team_id="home", bowling_team_id="away", venue_id="test_venue",
                    season_raw="2023", start_date="2023-04-01", counts_as_batter_ball=True,
                    non_boundary=False, bowler_runs_conceded=4, is_super_over=False,
                )
            )
    con.execute("CREATE TABLE deliveries_resolved AS SELECT unnest(?, recursive := true)", [deliveries])
    con.execute(
        "CREATE TABLE dismissals_resolved (match_id VARCHAR, innings_number BIGINT, delivery_id VARCHAR, "
        "kind VARCHAR, player_out_id VARCHAR, bowler_id VARCHAR, is_bowler_wicket BOOLEAN, is_team_wicket BOOLEAN)"
    )
    con.execute(
        "CREATE TABLE players AS SELECT * FROM (VALUES ('Z1','Zero One',[]),('Z2','Zero Two',[]),('ZB','Zero Bowler',[])) "
        "AS t(player_id, display_name, known_aliases)"
    )
    con.execute("CREATE TABLE teams AS SELECT * FROM (VALUES ('home','Home'),('away','Away')) AS t(team_id, raw_name)")
    con.execute("CREATE TABLE venues AS SELECT * FROM (VALUES ('test_venue','Test Venue',['Test Venue'],'City')) AS t(venue_id, display_name, raw_names, city)")
    con.execute(
        "CREATE TABLE matches AS SELECT * FROM (VALUES ("
        "'zero1','2023','2023-04-01','test_venue',['Home','Away'],'Home','bat',NULL,NULL,NULL,'no result',NULL,false,NULL,NULL"
        ")) AS t(match_id, season_raw, start_date, venue_id, teams, toss_winner, toss_decision, winner, win_by_runs, "
        "win_by_wickets, result_special, eliminator_winner, dls_applied, stage, player_of_match)"
    )
    con.execute(
        "CREATE TABLE innings_state AS SELECT * FROM (VALUES "
        "('zero1', 1, 'Home', false, 48, 0, 12, '2.0', NULL, NULL)"
        ") AS t(match_id, innings_number, batting_team, is_super_over, rules_total_runs, rules_team_wickets, "
        "legal_balls_bowled, overs_display, target_runs, target_overs)"
    )

    mi = build_match_intelligence("zero1", connection=con)
    assert mi.result_special == "no result"  # an incomplete/no-result match
    assert mi.collapses == []
    assert mi.swings == []  # a flat 4-run-per-ball rate never crosses the default swing threshold
    assert len(mi.partnerships) == 1
    assert mi.partnerships[0].ended_by_dismissal is False
    con.close()


def test_batch_builder_equals_single_builder(match_intelligence_db):
    """Phase 13: `build_match_intelligence_batch` runs the same `_assemble` as the
    single-match builder; only the documented top_scorer/top_bowler are omitted."""
    from ipl_intelligence.match_intelligence.match import build_match_intelligence_batch

    single = build_match_intelligence("mi1", connection=match_intelligence_db).model_dump()
    for inn in single["innings"]:
        inn["top_scorer"] = inn["top_bowler"] = None
    batch = build_match_intelligence_batch(["mi1", "does-not-exist"], match_intelligence_db)
    assert list(batch) == ["mi1"]  # unknown ids are skipped, never raised for
    assert batch["mi1"].model_dump() == single


def test_collapse_reports_start_and_end_wickets(match_intelligence_db):
    from ipl_intelligence.match_intelligence.models import CollapseCriteria

    mi = build_match_intelligence("mi1", connection=match_intelligence_db, collapse_criteria=CollapseCriteria(min_wickets=2, max_runs=10))
    [c] = [c for c in mi.collapses if c.innings_number == 1]
    # 18/0 just before the P2 run-out (over 1), 20/2 once P1 is caught (over 2)
    assert (c.start_score, c.start_wickets, c.end_score, c.end_wickets) == (18, 0, 20, 2)
