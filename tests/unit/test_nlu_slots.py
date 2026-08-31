"""Unit tests for `ipl_intelligence.nlu.slots` -- the generic, DB-free extraction
helpers (season/phase/limit/qualification/threshold/metric-phrase/filler-stripping)
shared across every parser family."""

import pytest

from ipl_intelligence.nlu.slots import (
    extract_limit,
    extract_metric_phrase,
    extract_min_sample_size,
    extract_phase,
    extract_season,
    extract_threshold,
    strip_fillers,
)


@pytest.mark.parametrize(
    "text, expected_phase, expected_remainder",
    [
        ("dhoni death overs stats", "death", "dhoni stats"),
        ("kohli powerplay strike rate", "powerplay", "kohli strike rate"),
        ("rohit in middle overs", "middle", "rohit in"),
        ("bumrah last five overs economy", "death", "bumrah economy"),
        ("kohli career stats", None, "kohli career stats"),
    ],
)
def test_extract_phase(text, expected_phase, expected_remainder):
    phase, remainder = extract_phase(text)
    assert phase == expected_phase
    assert remainder.split() == expected_remainder.split()


@pytest.mark.parametrize(
    "text, expected_season",
    [("kohli stats in 2016", "2016"), ("compare kohli and rohit in 2019", "2019"), ("kohli stats", None)],
)
def test_extract_season(text, expected_season):
    season, _ = extract_season(text)
    assert season == expected_season


def test_extract_limit():
    assert extract_limit("top 5 run scorers")[0] == 5
    assert extract_limit("top-10 wicket takers")[0] == 10
    assert extract_limit("most runs")[0] is None


def test_extract_min_sample_size():
    assert extract_min_sample_size("minimum 200 balls")[0] == 200
    assert extract_min_sample_size("at least 50 innings")[0] == 50
    assert extract_min_sample_size("with at least 300 balls")[0] == 300
    assert extract_min_sample_size("most runs")[0] is None


@pytest.mark.parametrize(
    "text, expected",
    [
        ("scored 100+", 100),
        ("100 or more", 100),
        ("4 or more wickets", 4),
        ("above 200", 200),
        ("no threshold here", None),
    ],
)
def test_extract_threshold(text, expected):
    assert extract_threshold(text)[0] == expected


def test_extract_metric_phrase():
    metric, remainder = extract_metric_phrase("kohli strike rate")
    assert metric == "strike_rate"
    assert remainder == "kohli"
    assert extract_metric_phrase("bumrah economy") == ("economy", "bumrah")
    assert extract_metric_phrase("kohli stats") == (None, "kohli stats")


def test_strip_fillers_removes_only_leading_and_trailing():
    assert strip_fillers("how did kohli perform") == "kohli"
    assert strip_fillers("kohli record") == "kohli"
    assert strip_fillers("virat kohli") == "virat kohli"
