"""Deterministic normalization/validation for query dimensions that aren't entities:
season, phase, and metric names.

Every normalizer here either returns a canonical value or `None` -- callers (mainly
`pipeline.py`) turn `None` into the appropriate structured `QueryError`. Nothing here
ever falls back to guessing or returns a value that isn't provably valid.
"""

from __future__ import annotations

import duckdb

from ipl_intelligence.analytics.batting import BATTING_LEADERBOARD_METRICS
from ipl_intelligence.analytics.bowling import BOWLING_LEADERBOARD_METRICS
from ipl_intelligence.analytics.matchups import MATCHUP_METRICS
from ipl_intelligence.analytics.phases import VALID_PHASES
from ipl_intelligence.query_engine.model import StatType

METRIC_ALIASES: dict[str, str] = {
    "sr": "strike_rate",
    "avg": "average",
    "eco": "economy",
    "econ": "economy",
    "4s": "fours",
    "6s": "sixes",
    "100s": "hundreds",
    "50s": "fifties",
    "wkts": "wickets",
    "wickets_taken": "wickets",
    "hs": "highest_score",
}
"""Controlled aliases -> canonical metric name. Centralized here so no free-form text
ever reaches a SQL identifier position -- every canonical name this maps TO is
independently validated against the real supported-metric sets below (`normalize_metric`
never returns an alias target that isn't itself a real, registered metric)."""


def normalize_phase(text: str | None) -> str | None:
    """Returns the canonical phase name ("powerplay"/"middle"/"death"), or `None` if
    `text` is `None`. Raises `ValueError` for an unrecognized phase -- callers convert
    this to a structured `QueryError` (see `pipeline.py`); this function itself stays
    a plain, reusable normalizer rather than importing the query-error model.
    Reuses Phase 4's centralized phase definition (`ipl_intelligence.analytics.phases`)
    -- no boundary is redefined here."""
    if text is None:
        return None
    normalized = text.strip().lower()
    if normalized not in VALID_PHASES:
        raise ValueError(f"Unknown phase {text!r}; expected one of {sorted(VALID_PHASES)}")
    return normalized


def normalize_season(text: str | None, connection: duckdb.DuckDBPyConnection) -> str | None:
    """Returns the canonical `season_raw` string if `text` names a season actually
    present in the dataset, `None` if `text` is `None`. Raises `ValueError` otherwise
    -- never accepts a season that doesn't exist, and never guesses a rescaled/nearby
    season. Accepts either an exact `season_raw` match (e.g. "2007/08") or a bare
    4-digit year matched against `season_start_year` (e.g. "2016")."""
    if text is None:
        return None
    stripped = text.strip()
    rows = connection.execute("SELECT DISTINCT season_raw, season_start_year FROM matches").fetchall()
    by_raw = {raw: raw for raw, _year in rows}
    if stripped in by_raw:
        return stripped
    if stripped.isdigit():
        year = int(stripped)
        year_matches = sorted({raw for raw, y in rows if y == year})
        if len(year_matches) == 1:
            return year_matches[0]
    valid = sorted(by_raw)
    raise ValueError(f"Unknown season {text!r}; valid seasons are {valid}")


def normalize_metric(text: str | None, stat_type: StatType | None, *, allow_matchup: bool = False) -> str | None:
    """Returns the canonical metric name for `stat_type` ("batting"/"bowling"), or the
    matchup metric set when `allow_matchup=True` and `stat_type` is unset. `None` in,
    `None` out. Raises `ValueError` for an unsupported metric -- the canonical name is
    always checked against the real metric set the target analytics function actually
    supports (`ipl_intelligence.analytics.{batting,bowling,matchups}`'s own constants),
    so this can never advertise a metric that doesn't exist."""
    if text is None:
        return None
    normalized = text.strip().lower().replace(" ", "_").replace("-", "_")
    canonical = METRIC_ALIASES.get(normalized, normalized)

    if stat_type == StatType.BATTING:
        valid = BATTING_LEADERBOARD_METRICS
    elif stat_type == StatType.BOWLING:
        valid = BOWLING_LEADERBOARD_METRICS
    elif allow_matchup:
        valid = MATCHUP_METRICS
    else:
        valid = BATTING_LEADERBOARD_METRICS | BOWLING_LEADERBOARD_METRICS

    if canonical not in valid:
        raise ValueError(f"Unsupported metric {text!r} for stat_type={stat_type}; expected one of {sorted(valid)}")
    return canonical
