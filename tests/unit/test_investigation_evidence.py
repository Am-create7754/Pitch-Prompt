"""Unit tests for `investigation.evidence` -- evidence composition and ID assignment,
against `match_intelligence_db`."""

from ipl_intelligence.investigation.evidence import (
    EvidenceCollector,
    add_chase_pressure_evidence,
    add_collapse_evidence,
    add_over_evidence,
    add_partnership_evidence,
    add_phase_evidence,
    add_player_performance_evidence,
    add_turning_point_evidence,
)
from ipl_intelligence.match_intelligence.match import build_match_intelligence
from ipl_intelligence.match_intelligence.models import CollapseCriteria


def test_evidence_collector_assigns_sequential_ids():
    collector = EvidenceCollector("m1")
    a = collector.add("COLLAPSE", source_tool="x")
    b = collector.add("PARTNERSHIP", source_tool="y")
    assert a.evidence_id == "E1"
    assert b.evidence_id == "E2"
    assert collector.items == [a, b]


def test_add_partnership_evidence_sorted_by_runs(match_intelligence_db):
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    collector = EvidenceCollector(mi.match_id)
    items = add_partnership_evidence(collector, mi, innings_number=1)
    assert [i.values["runs"] for i in items] == [18, 16, 2]
    assert items[0].evidence_type == "PARTNERSHIP"
    assert items[0].visualization_ref == "partnerships"


def test_add_collapse_evidence_requires_matching_criteria(match_intelligence_db):
    mi_default = build_match_intelligence("mi1", connection=match_intelligence_db)
    collector = EvidenceCollector(mi_default.match_id)
    assert add_collapse_evidence(collector, mi_default, innings_number=1) == []

    mi_custom = build_match_intelligence("mi1", connection=match_intelligence_db, collapse_criteria=CollapseCriteria(min_wickets=2, max_runs=5))
    collector2 = EvidenceCollector(mi_custom.match_id)
    items = add_collapse_evidence(collector2, mi_custom, innings_number=1)
    assert len(items) == 1
    assert items[0].values["wickets_lost"] == 2
    assert items[0].visualization_ref == "collapse_highlight"
    assert items[0].highlight_range == (1.0, 2.0)


def test_add_chase_pressure_evidence_is_compact(match_intelligence_db):
    """Compact by design -- start, biggest spike, end -- not all per-over points."""
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    collector = EvidenceCollector(mi.match_id)
    items = add_chase_pressure_evidence(collector, mi)
    assert 1 <= len(items) <= 3
    assert all(i.evidence_type == "CHASE_PRESSURE" for i in items)


def test_add_turning_point_evidence_wraps_existing_candidates(match_intelligence_db):
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    collector = EvidenceCollector(mi.match_id)
    items = add_turning_point_evidence(collector, mi, top_n=5)
    assert len(items) == len(mi.turning_points[:5])
    for item, tp in zip(items, mi.turning_points[:5], strict=True):
        assert item.significance == tp.description
        assert item.values["kind"] == tp.kind


def test_add_phase_evidence(match_intelligence_db):
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    collector = EvidenceCollector(mi.match_id)
    item = add_phase_evidence(collector, mi, innings_number=1)
    assert item is not None
    assert item.values["powerplay"]["runs"] + item.values["middle"]["runs"] + item.values["death"]["runs"] == 36


def test_add_over_evidence_top_n(match_intelligence_db):
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    collector = EvidenceCollector(mi.match_id)
    items = add_over_evidence(collector, mi, innings_number=1, top_n=1)
    assert len(items) == 1
    assert items[0].values["runs"] == 16


def test_add_player_performance_evidence(match_intelligence_db):
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    collector = EvidenceCollector(mi.match_id)
    items = add_player_performance_evidence(collector, mi, innings_number=1)
    assert any("runs" in i.values for i in items)
    assert any("wickets" in i.values for i in items)


def test_evidence_never_exceeds_source_data_none_invented(match_intelligence_db):
    """Every evidence value must trace to a real match_intelligence field -- spot
    check that partnership evidence's runs match the actual Partnership objects."""
    mi = build_match_intelligence("mi1", connection=match_intelligence_db)
    collector = EvidenceCollector(mi.match_id)
    items = add_partnership_evidence(collector, mi, innings_number=1, top_n=10)
    real_runs = sorted((p.runs for p in mi.partnerships if p.innings_number == 1), reverse=True)
    assert [i.values["runs"] for i in items] == real_runs
