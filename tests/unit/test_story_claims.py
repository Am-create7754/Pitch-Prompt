"""Unit tests for `story.claims` -- claim construction and the Phase 10 claim
validator (this phase's requirements 16-18)."""

from ipl_intelligence.story.claims import make_claim, validate_story_claims
from ipl_intelligence.story.models import Evidence


def _evidence(evidence_id="E1", values=None, sample_size=None, qualification_met=None, entities=None):
    return Evidence(
        evidence_id=evidence_id, evidence_type="DIMENSION", entities=entities or ["A", "B"],
        values=values or {"runs": {"A": 100, "B": 50}}, source_tool="test", sample_size=sample_size,
        qualification_met=qualification_met,
    )


def test_grounded_claim_produces_no_warnings():
    claims = []
    make_claim(claims, "A leads with 100 runs to B's 50.", ["E1"])
    warnings = validate_story_claims(claims, [_evidence(sample_size=200, qualification_met=True)])
    assert warnings == []


def test_unknown_evidence_id_is_flagged():
    claims = []
    make_claim(claims, "A leads.", ["E999"])
    warnings = validate_story_claims(claims, [_evidence()])
    assert any("unknown evidence" in w for w in warnings)


def test_unsupported_number_is_flagged():
    claims = []
    make_claim(claims, "A has scored 99999 runs.", ["E1"])
    warnings = validate_story_claims(claims, [_evidence()])
    assert any("99999" in w for w in warnings)


def test_bare_superlative_is_flagged():
    claims = []
    make_claim(claims, "A is the most dangerous batter in the league.", ["E1"])
    warnings = validate_story_claims(claims, [_evidence()])
    assert any("superlative" in w for w in warnings)


def test_qualified_superlative_is_not_flagged():
    claims = []
    make_claim(claims, "A has the highest strike rate among qualified batters.", ["E1"])
    warnings = validate_story_claims(claims, [_evidence()])
    assert not any("superlative" in w for w in warnings)


def test_strong_claim_on_tiny_sample_is_flagged():
    claims = []
    make_claim(claims, "A leads with 100 runs.", ["E1"], strength_override="strong")
    warnings = validate_story_claims(claims, [_evidence(sample_size=5)])
    assert any("small/unqualified sample" in w for w in warnings)


def test_strong_claim_on_unqualified_evidence_is_flagged():
    claims = []
    make_claim(claims, "A leads with 100 runs.", ["E1"], strength_override="strong")
    warnings = validate_story_claims(claims, [_evidence(qualification_met=False)])
    assert any("small/unqualified sample" in w for w in warnings)


def test_strong_claim_on_solid_evidence_is_not_flagged():
    claims = []
    make_claim(claims, "A leads with 100 runs.", ["E1"], strength_override="strong")
    warnings = validate_story_claims(claims, [_evidence(sample_size=500, qualification_met=True)])
    assert warnings == []


def test_counter_evidence_ids_are_also_checked():
    claims = []
    make_claim(claims, "A leads.", ["E1"], counter_evidence_ids=["E999"])
    warnings = validate_story_claims(claims, [_evidence()])
    assert any("unknown evidence" in w for w in warnings)


def test_entity_not_in_cited_evidence_is_flagged():
    claims = []
    make_claim(claims, "Rohit dominates this matchup.", ["E1"])
    warnings = validate_story_claims(claims, [_evidence(entities=["V Kohli", "JJ Bumrah"])], known_entities=["Rohit", "V Kohli"])
    assert any("not present" in w for w in warnings)


def test_make_claim_assigns_sequential_ids():
    claims = []
    c1 = make_claim(claims, "first", ["E1"])
    c2 = make_claim(claims, "second", ["E1"])
    assert c1.claim_id == "C1"
    assert c2.claim_id == "C2"


def test_make_claim_strength_defaults_to_evidence_count():
    claims = []
    c = make_claim(claims, "well supported", ["E1", "E2", "E3"])
    assert c.strength == "strong"
    claims2 = []
    c2 = make_claim(claims2, "weakly supported", ["E1"])
    assert c2.strength == "limited"
