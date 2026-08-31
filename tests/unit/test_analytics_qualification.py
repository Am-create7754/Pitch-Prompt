"""Unit tests for ipl_intelligence.analytics.qualification."""

from ipl_intelligence.analytics.qualification import DEFAULT_QUALIFICATIONS, NO_QUALIFICATION, Qualification


def test_no_qualification_describes_as_none():
    assert NO_QUALIFICATION.describe() == "none"


def test_qualification_describes_each_set_threshold():
    q = Qualification(min_innings=10, min_balls_faced=200)
    desc = q.describe()
    assert "innings >= 10" in desc
    assert "balls_faced >= 200" in desc


def test_default_qualifications_cover_rate_based_metrics():
    assert "batting_average" in DEFAULT_QUALIFICATIONS
    assert "strike_rate" in DEFAULT_QUALIFICATIONS
    assert "bowling_average" in DEFAULT_QUALIFICATIONS
    assert "economy" in DEFAULT_QUALIFICATIONS
    assert DEFAULT_QUALIFICATIONS["economy"].min_legal_balls_bowled == 300
