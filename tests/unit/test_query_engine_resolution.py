"""Unit tests for `ipl_intelligence.query_engine.resolution` against the deliberately
ambiguous `resolution_db` fixture (see tests/conftest.py) -- covers exact/alias/case/
surname/partial/ambiguous/not-found resolution for players, teams, and venues.
"""

from ipl_intelligence.query_engine.model import ResolutionStatus
from ipl_intelligence.query_engine.resolution import resolve_player, resolve_team, resolve_venue


# --- players -----------------------------------------------------------------------


def test_resolve_player_exact_display_name(resolution_db):
    result = resolve_player("MS Dhoni", resolution_db)
    assert result.status == ResolutionStatus.RESOLVED
    assert result.resolved.id == "p3"


def test_resolve_player_exact_alias(resolution_db):
    result = resolve_player("Mahi", resolution_db)
    assert result.status == ResolutionStatus.RESOLVED
    assert result.resolved.id == "p3"


def test_resolve_player_case_and_whitespace_insensitive(resolution_db):
    result = resolve_player("  ms   dhoni  ", resolution_db)
    assert result.status == ResolutionStatus.RESOLVED
    assert result.resolved.id == "p3"


def test_resolve_player_surname_unambiguous(resolution_db):
    result = resolve_player("Raina", resolution_db)
    assert result.status == ResolutionStatus.RESOLVED
    assert result.resolved.id == "p6"


def test_resolve_player_full_name_narrows_ambiguous_surname(resolution_db):
    """"Kohli" alone is ambiguous (p1 "V Kohli", p2 "T Kohli") but "Virat Kohli" must
    narrow to p1 via first-initial matching -- see resolution.py's documented
    real-data rationale."""
    result = resolve_player("Virat Kohli", resolution_db)
    assert result.status == ResolutionStatus.RESOLVED
    assert result.resolved.id == "p1"


def test_resolve_player_bare_surname_stays_ambiguous(resolution_db):
    result = resolve_player("Kohli", resolution_db)
    assert result.status == ResolutionStatus.AMBIGUOUS
    assert {c.id for c in result.candidates} == {"p1", "p2"}


def test_resolve_player_shared_first_initial_stays_ambiguous(resolution_db):
    """"R Sharma" and "RG Sharma" share both surname and first initial -- "Sharma"
    alone cannot be narrowed further and must stay AMBIGUOUS rather than guess."""
    result = resolve_player("Sharma", resolution_db)
    assert result.status == ResolutionStatus.AMBIGUOUS
    assert {c.id for c in result.candidates} == {"p4", "p5"}


def test_resolve_player_not_found(resolution_db):
    result = resolve_player("xyzrandomplayer", resolution_db)
    assert result.status == ResolutionStatus.NOT_FOUND


def test_resolve_player_empty_text_not_found(resolution_db):
    result = resolve_player("   ", resolution_db)
    assert result.status == ResolutionStatus.NOT_FOUND


# --- teams -------------------------------------------------------------------------


def test_resolve_team_exact_full_name(resolution_db):
    result = resolve_team("Chennai Super Kings", resolution_db)
    assert result.status == ResolutionStatus.RESOLVED
    assert result.resolved.id == "csk"


def test_resolve_team_unambiguous_abbreviation(resolution_db):
    result = resolve_team("MI", resolution_db)
    assert result.status == ResolutionStatus.RESOLVED
    assert result.resolved.id == "mi"


def test_resolve_team_abbreviation_case_insensitive(resolution_db):
    result = resolve_team("csk", resolution_db)
    assert result.status == ResolutionStatus.RESOLVED
    assert result.resolved.id == "csk"


def test_resolve_team_renamed_franchise_abbreviation_stays_ambiguous(resolution_db):
    """RCB abbreviation must not silently pick Bangalore over Bengaluru (or vice
    versa) -- historical-identity policy forbids merging renamed franchises."""
    result = resolve_team("RCB", resolution_db)
    assert result.status == ResolutionStatus.AMBIGUOUS
    assert {c.id for c in result.candidates} == {"rcb_old", "rcb_new"}


def test_resolve_team_exact_renamed_franchise_name_is_unambiguous(resolution_db):
    """The full, specific name of one era resolves cleanly even though the
    abbreviation for that franchise is ambiguous."""
    result = resolve_team("Royal Challengers Bengaluru", resolution_db)
    assert result.status == ResolutionStatus.RESOLVED
    assert result.resolved.id == "rcb_new"


def test_resolve_team_not_found(resolution_db):
    result = resolve_team("Not A Real Team", resolution_db)
    assert result.status == ResolutionStatus.NOT_FOUND


# --- venues ------------------------------------------------------------------------


def test_resolve_venue_exact_display_name(resolution_db):
    result = resolve_venue("Eden Gardens", resolution_db)
    assert result.status == ResolutionStatus.RESOLVED
    assert result.resolved.id == "eden"


def test_resolve_venue_raw_name_variant(resolution_db):
    result = resolve_venue("Wankhede Stadium, Mumbai", resolution_db)
    assert result.status == ResolutionStatus.RESOLVED
    assert result.resolved.id == "wankhede"


def test_resolve_venue_unambiguous_substring(resolution_db):
    result = resolve_venue("Chinnaswamy", resolution_db)
    assert result.status == ResolutionStatus.RESOLVED
    assert result.resolved.id == "chinnaswamy"
    assert result.resolved.context == "Bangalore"


def test_resolve_venue_not_found(resolution_db):
    result = resolve_venue("Not A Real Venue", resolution_db)
    assert result.status == ResolutionStatus.NOT_FOUND
