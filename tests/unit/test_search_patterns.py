"""Phase 13 Cricket Detective -- every pattern against hand-built synthetic matches
(tests/unit/detective_db.py): the positive case it exists to find, a near miss it
must NOT flag, threshold overrides, and the "why it matched" explanation."""

import pytest

import detective_db as D
from ipl_intelligence.match_intelligence.match import build_match_intelligence
from ipl_intelligence.search import patterns as P
from ipl_intelligence.search.patterns import PatternThresholds, PatternType


@pytest.fixture(scope="module")
def con():
    connection = D.build(D.ALL_MATCHES)
    yield connection
    connection.close()


def _found(con, pattern: PatternType, match_id: str, thresholds: PatternThresholds = P.DEFAULT_THRESHOLDS):
    return P.get_match_facts([match_id], con, thresholds)[match_id].patterns[pattern]


# --- COLLAPSE ------------------------------------------------------------------


def test_collapse_found_with_exact_score_states(con):
    [m] = _found(con, PatternType.COLLAPSE, "cr")
    assert m.innings_number == 1 and m.batting_team == D.CSK
    assert (m.metrics["start_score"], m.metrics["start_wickets"]) == (42, 0)
    assert (m.metrics["end_score"], m.metrics["end_wickets"]) == (48, 4)
    assert m.metrics["wickets_lost"] == 4 and m.metrics["runs_added"] == 6
    assert m.interval == (5.0, 6.0)
    assert m.strength == round(4 / 7, 3)
    assert [s.score for s in m.timeline] == ["42/0", "48/4", "168/4"]
    assert m.result == "won"
    assert "rule: >= 4 wickets for <= 25 runs" in m.why_matched[0]


def test_collapse_near_misses_are_not_flagged(con):
    """4 wickets for 26 runs (1 over the limit) and 3 wickets for 2 runs (1 short)."""
    assert _found(con, PatternType.COLLAPSE, "near") == []


def test_collapse_thresholds_are_configurable(con):
    loosened = PatternThresholds(collapse_max_runs=26)
    [m] = _found(con, PatternType.COLLAPSE, "near", loosened)
    assert m.metrics["wickets_lost"] == 4 and m.metrics["runs_added"] == 26
    assert "<= 26 runs" in m.why_matched[0]


def test_collapse_without_recovery(con):
    assert len(_found(con, PatternType.COLLAPSE, "co")) == 1
    assert _found(con, PatternType.RECOVERY, "co") == []
    assert _found(con, PatternType.COLLAPSE_AND_RECOVERY, "co") == []
    assert _found(con, PatternType.PARTNERSHIP_RESCUE, "co") == []


# --- RECOVERY / COLLAPSE AND RECOVERY ---------------------------------------------


def test_recovery_and_collapse_and_recovery(con):
    [r] = _found(con, PatternType.RECOVERY, "cr")
    [cr] = _found(con, PatternType.COLLAPSE_AND_RECOVERY, "cr")
    # overs 6-8 = 8+4+4 = 16 runs (5.33/over); overs 9-11 = 36 runs (12/over)
    assert r.metrics["run_rate_before"] == pytest.approx(5.33, abs=0.01)
    assert r.metrics["run_rate_after"] == 12.0
    assert r.strength == pytest.approx(6.667, abs=0.001)
    assert cr.strength == 168 - 48  # runs added after the collapse ended
    assert cr.metrics["runs_after_collapse"] == 120
    assert [s.label for s in cr.timeline] == ["Collapse began", "Collapse ended", "Acceleration", "Innings end"]
    assert cr.result == "won"


def test_recovery_needs_the_acceleration_after_the_collapse(con):
    """A higher acceleration threshold than this innings achieved -> no recovery."""
    strict = PatternThresholds(acceleration_min_run_rate_delta=7.0)
    assert _found(con, PatternType.RECOVERY, "cr", strict) == []
    assert len(_found(con, PatternType.COLLAPSE, "cr", strict)) == 1


# --- LATE COLLAPSE -------------------------------------------------------------------


def test_late_collapse(con):
    [m] = _found(con, PatternType.LATE_COLLAPSE, "late")
    assert m.interval[0] >= 15
    assert (m.metrics["start_score"], m.metrics["end_score"], m.metrics["end_wickets"]) == (153, 156, 4)
    assert any("death overs" in w for w in m.why_matched)


def test_early_collapse_is_not_late(con):
    assert _found(con, PatternType.LATE_COLLAPSE, "cr") == []


# --- SLOW START, ACCELERATION ----------------------------------------------------------


def test_slow_start_acceleration_only_for_a_slow_start(con):
    found = _found(con, PatternType.SLOW_START_ACCELERATION, "slow")
    assert [m.innings_number for m in found] == [1]  # innings 2 started at 9/over: fast, not slow
    m = found[0]
    assert (m.metrics["before_run_rate"], m.metrics["after_run_rate"], m.metrics["run_rate_delta"]) == (4.0, 11.0, 7.0)


def test_slow_start_threshold_override(con):
    found = _found(con, PatternType.SLOW_START_ACCELERATION, "slow", PatternThresholds(slow_start_max_run_rate=10.0))
    assert sorted(m.innings_number for m in found) == [1, 2]


# --- PARTNERSHIP RESCUE ----------------------------------------------------------------


def test_partnership_rescue(con):
    [m] = _found(con, PatternType.PARTNERSHIP_RESCUE, "cr")
    assert m.metrics["partnership_runs"] == 120  # 48 -> 168, unbeaten
    assert m.metrics["partnership_start_score"] == 48
    assert m.strength == 120 / 50
    assert m.chart == "partnerships"


def test_partnership_rescue_threshold(con):
    assert _found(con, PatternType.PARTNERSHIP_RESCUE, "cr", PatternThresholds(rescue_min_partnership_runs=121)) == []


# --- SUCCESSFUL COMEBACK -------------------------------------------------------------------


def test_successful_comeback(con):
    [m] = _found(con, PatternType.SUCCESSFUL_COMEBACK, "comeback")
    assert m.metrics["starting_required_rate"] == 8.5  # 170 / 20
    assert m.metrics["peak_required_rate"] >= 11
    assert m.result == "won"


def test_big_target_chased_evenly_is_not_a_comeback(con):
    """Start RRR 11.55 (231 off 20) chased at a steady 12/over: the required rate
    never rose 2+ above where it started. The pre-completion rule ("peak >= 11") would
    have flagged every 220+ chase."""
    assert _found(con, PatternType.SUCCESSFUL_COMEBACK, "big_even") == []


def test_failed_chase_is_never_a_comeback(con):
    assert _found(con, PatternType.SUCCESSFUL_COMEBACK, "cr") == []


# --- CHASE PRESSURE SPIKE ---------------------------------------------------------------------


def test_chase_pressure_spike(con):
    [m] = _found(con, PatternType.CHASE_PRESSURE_SPIKE, "spike")
    # after over 15 (index): 144 scored, need 37 off 24 = 9.25; maiden over 16 -> 37 off 18 = 12.33
    assert m.interval == (15.0, 16.0)
    assert m.metrics["rrr_before"] == 9.25 and m.metrics["rrr_after"] == pytest.approx(12.33, abs=0.01)
    assert m.metrics["runs_in_over"] == 0


def test_steady_chase_has_no_spike(con):
    assert _found(con, PatternType.CHASE_PRESSURE_SPIKE, "big_even") == []


# --- CLOSE FINISH --------------------------------------------------------------------------------


def test_close_finish_by_runs_by_last_ball_and_tie(con):
    [runs] = _found(con, PatternType.CLOSE_FINISH, "close_runs")
    assert runs.strength == pytest.approx(0.8)
    [ball] = _found(con, PatternType.CLOSE_FINISH, "close_ball")
    assert "0 ball(s) to spare" in ball.why_matched[0]
    [tie] = _found(con, PatternType.CLOSE_FINISH, "tie")
    assert tie.strength == 1.0 and tie.result == "tied (won super over)"


def test_comfortable_win_is_not_close(con):
    assert _found(con, PatternType.CLOSE_FINISH, "not_close") == []


# --- LOW-SCORING WIN ---------------------------------------------------------------------------------


def test_low_scoring_win_only_in_full_length_non_dls_matches(con):
    [m] = _found(con, PatternType.LOW_SCORING_WIN, "low")
    assert m.metrics["winning_total"] == 120 and m.innings_number == 1
    assert _found(con, PatternType.LOW_SCORING_WIN, "low_dls") == []
    assert _found(con, PatternType.LOW_SCORING_WIN, "low_short") == []


# --- Cross-cutting ------------------------------------------------------------------------------------


def test_every_pattern_is_defined_documented_and_detected():
    assert set(P.PATTERN_DEFINITIONS) == set(PatternType) == set(P.PATTERN_DETECTORS)
    fields = set(PatternThresholds.model_fields)
    for d in P.PATTERN_DEFINITIONS.values():
        assert d.definition and d.strength and d.phrases
        assert set(d.thresholds) <= fields


def test_thresholds_are_validated():
    with pytest.raises(ValueError):
        PatternThresholds(collapse_min_wickets=0)
    with pytest.raises(ValueError):
        PatternThresholds(not_a_threshold=3)


def test_no_probability_language_in_any_explanation(con):
    facts = P.get_match_facts([m.match_id for m in D.ALL_MATCHES], con)
    for f in facts.values():
        for matches in f.patterns.values():
            for m in matches:
                text = " ".join([m.description, *m.why_matched]).lower()
                assert "probab" not in text and "%" not in text and "momentum" not in text


def test_in_memory_databases_are_never_cached(con):
    before = dict(P._FACT_CACHE)
    P.get_match_facts(["cr"], con)
    assert P._FACT_CACHE == before


def test_batch_scan_matches_single_match_detection(con):
    """scan_patterns (batched, cached path) == running the detector on a per-match
    build_match_intelligence -- the batching changes speed, never results."""
    ids = [m.match_id for m in D.ALL_MATCHES]
    singles = {mid: build_match_intelligence(mid, connection=con) for mid in ids}
    facts = P.get_match_facts(ids, con)
    for pattern, detector in P.PATTERN_DETECTORS.items():
        batched = {(m.match_id, m.innings_number, m.strength) for mid in ids for m in facts[mid].patterns[pattern]}
        single = {(m.match_id, m.innings_number, m.strength) for mid in ids for m in detector(singles[mid])}
        assert batched == single, pattern


def test_warm_fact_cache_counts_every_match(con):
    assert P.warm_fact_cache(con) == len(D.ALL_MATCHES)
