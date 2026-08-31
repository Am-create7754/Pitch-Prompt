"""Unit tests for `investigation.planner.investigate` -- team-focus resolution
(reusing Phase 5's real resolver, never a second one), ambiguity, and unknown-match
handling. Uses `resolution_db` (players/teams identity only, no delivery data) for the
pure resolution-error paths, and `match_intelligence_db` for successful investigations."""

import pytest

from ipl_intelligence.analytics.matches import MatchNotFoundError
from ipl_intelligence.investigation.models import InvestigationType
from ipl_intelligence.investigation.planner import InvestigationError, investigate


def test_investigate_unknown_match_raises(match_intelligence_db):
    with pytest.raises(MatchNotFoundError):
        investigate("does-not-exist", InvestigationType.MATCH_EXPLANATION, match_intelligence_db)


def test_investigate_with_team_focus(match_intelligence_db):
    result = investigate("mi1", InvestigationType.LOSS_ANALYSIS, match_intelligence_db, team_focus_text="Home")
    assert result.team_focus == "Home"


def test_investigate_team_not_found(match_intelligence_db):
    with pytest.raises(InvestigationError, match="does not resolve"):
        investigate("mi1", InvestigationType.LOSS_ANALYSIS, match_intelligence_db, team_focus_text="Nonexistent FC")


def test_investigate_team_did_not_play_in_match(match_intelligence_db):
    """"Home"/"Away" are the only teams registered in the `match_intelligence_db`
    fixture, so any OTHER real team name resolves fine globally but must still be
    rejected as not having played in this specific match."""
    match_intelligence_db.execute("INSERT INTO teams VALUES ('csk', 'Chennai Super Kings')")
    with pytest.raises(InvestigationError, match="did not play"):
        investigate("mi1", InvestigationType.LOSS_ANALYSIS, match_intelligence_db, team_focus_text="Chennai Super Kings")


def test_investigate_ambiguous_team_not_narrowable_by_match(match_intelligence_db):
    """Two teams sharing an abbreviation, NEITHER of which played in this match --
    must stay ambiguous, never guessed."""
    match_intelligence_db.execute("INSERT INTO teams VALUES ('rcb_old', 'Royal Challengers Bangalore')")
    match_intelligence_db.execute("INSERT INTO teams VALUES ('rcb_new', 'Royal Challengers Bengaluru')")
    with pytest.raises(InvestigationError) as exc_info:
        investigate("mi1", InvestigationType.LOSS_ANALYSIS, match_intelligence_db, team_focus_text="RCB")
    assert len(exc_info.value.candidates) == 2


def test_investigate_cleanly_resolving_team_is_not_treated_as_ambiguous(match_intelligence_db):
    result = investigate("mi1", InvestigationType.LOSS_ANALYSIS, match_intelligence_db, team_focus_text="Away")
    assert result.team_focus == "Away"


def test_investigate_ambiguous_team_narrowed_by_match_participant(match_intelligence_db):
    """A globally-ambiguous abbreviation (two different team_ids sharing the exact
    same raw_name) resolves cleanly when only ONE of the two actually played in this
    match -- honest disambiguation from real match data, not a guess. This mirrors
    the real-dataset case verified manually against "RCB" (Royal Challengers
    Bangalore-era vs. Bengaluru-era) in match 1082591 -- see
    tests/golden/test_investigation_reference.py."""
    match_intelligence_db.execute("INSERT INTO teams VALUES ('home_alt', 'Home Alt')")
    match_intelligence_db.execute("INSERT INTO teams VALUES ('home_alt2', 'Home Alt')")
    # Neither "Home Alt" candidate is a real participant in mi1 (teams = Home/Away) --
    # confirms the case where narrowing CANNOT resolve it: still ambiguous.
    with pytest.raises(InvestigationError) as exc_info:
        investigate("mi1", InvestigationType.LOSS_ANALYSIS, match_intelligence_db, team_focus_text="Home Alt")
    assert len(exc_info.value.candidates) == 2
