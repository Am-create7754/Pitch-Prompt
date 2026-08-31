"""Unit tests for `ipl_intelligence.query_engine.normalize` -- season/phase/metric
normalization against the `resolution_db` fixture's `matches` table (season) and the
real supported-metric constants (phase/metric, which need no DB).
"""

import pytest

from ipl_intelligence.query_engine.model import StatType
from ipl_intelligence.query_engine.normalize import normalize_metric, normalize_phase, normalize_season


# --- phase ---------------------------------------------------------------------------


def test_normalize_phase_none_passthrough():
    assert normalize_phase(None) is None


@pytest.mark.parametrize("text", ["powerplay", "Powerplay", "  middle  ", "DEATH"])
def test_normalize_phase_valid(text):
    result = normalize_phase(text)
    assert result in {"powerplay", "middle", "death"}


def test_normalize_phase_invalid_raises():
    with pytest.raises(ValueError, match="Unknown phase"):
        normalize_phase("teatime")


# --- season --------------------------------------------------------------------------


def test_normalize_season_none_passthrough(resolution_db):
    assert normalize_season(None, resolution_db) is None


def test_normalize_season_exact_raw_match(resolution_db):
    assert normalize_season("2007/08", resolution_db) == "2007/08"


def test_normalize_season_bare_year_resolves_to_raw(resolution_db):
    assert normalize_season("2016", resolution_db) == "2016"


def test_normalize_season_invalid_raises(resolution_db):
    with pytest.raises(ValueError, match="Unknown season"):
        normalize_season("1999", resolution_db)


# --- metric ----------------------------------------------------------------------------


def test_normalize_metric_none_passthrough():
    assert normalize_metric(None, StatType.BATTING) is None


def test_normalize_metric_batting_canonical():
    assert normalize_metric("runs", StatType.BATTING) == "runs"


def test_normalize_metric_batting_alias():
    assert normalize_metric("SR", StatType.BATTING) == "strike_rate"


def test_normalize_metric_bowling_alias():
    assert normalize_metric("eco", StatType.BOWLING) == "economy"
    assert normalize_metric("wkts", StatType.BOWLING) == "wickets"


def test_normalize_metric_unsupported_for_stat_type_raises():
    with pytest.raises(ValueError, match="Unsupported metric"):
        normalize_metric("economy", StatType.BATTING)


def test_normalize_metric_unknown_raises():
    with pytest.raises(ValueError, match="Unsupported metric"):
        normalize_metric("nonsense_metric", StatType.BATTING)


def test_normalize_metric_matchup_allowed_when_flagged():
    result = normalize_metric("balls", None, allow_matchup=True)
    assert result == "balls"
