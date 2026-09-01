"""Golden/reference validation for Phase 5 (query engine) against the real local
dataset -- the 10 end-to-end example queries required by the Phase 5 task brief, plus
the required negative/edge cases (ambiguous player, not-found player, invalid season,
invalid metric, impossible search).

Follows the same skip-if-absent pattern as tests/golden/test_analytics_reference.py:
no real Cricsheet data is committed to git, so these are skipped, not failed, when the
local built dataset isn't present. Every reference value below was captured directly
from this project's own local dataset (see docs/DECISIONS.md "Phase 5 golden values"),
not copied from an external source; several also coincide with widely documented real
IPL facts (Kohli's 973-run 2016 season, Gayle's 175* vs RCB, McCullum's 158* in the
IPL's opening match).
"""

from pathlib import Path

import duckdb
import pytest

from ipl_intelligence.query_engine.model import (
    QueryErrorCode,
    QueryIntent,
    QueryStatus,
    Ranking,
    SearchTarget,
    SearchThresholds,
    StatType,
    StructuredQuery,
)
from ipl_intelligence.query_engine.pipeline import execute_query

DB_PATH = Path("data/processed/ipl.duckdb")

pytestmark = pytest.mark.skipif(
    not DB_PATH.exists()
    or not duckdb.connect(str(DB_PATH), read_only=True).execute(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = 'deliveries_resolved'"
    ).fetchone()[0],
    reason="Real processed + analytics-built dataset not present locally -- run "
    "`python -m ipl_intelligence.ingestion --download`, `python -m ipl_intelligence.rules`, "
    "then `python -m ipl_intelligence.analytics build` first.",
)


@pytest.fixture(scope="module")
def con():
    connection = duckdb.connect(str(DB_PATH), read_only=True)
    yield connection
    connection.close()


# --- 1. Kohli career stats ----------------------------------------------------------


def test_kohli_career_stats(con):
    result = execute_query(
        StructuredQuery(intent=QueryIntent.PLAYER_STATS, player="V Kohli", stat_type=StatType.BATTING), connection=con
    )
    assert result.status == QueryStatus.SUCCESS
    assert result.data.player_id == "ba607b88"
    assert result.data.runs == 9336
    assert result.data.hundreds == 9


# --- 2. Kohli 2016 season stats -------------------------------------------------------


def test_kohli_2016_season_stats(con):
    """Matches the widely-documented IPL record also pinned in
    tests/golden/test_analytics_reference.py: 973 runs, 4 centuries."""
    result = execute_query(
        StructuredQuery(intent=QueryIntent.PLAYER_STATS, player="V Kohli", stat_type=StatType.BATTING, season="2016"),
        connection=con,
    )
    assert result.status == QueryStatus.SUCCESS
    assert result.data.runs == 973
    assert result.data.hundreds == 4


# --- 3. Kohli vs Rabada matchup -------------------------------------------------------


def test_kohli_vs_rabada_matchup(con):
    result = execute_query(StructuredQuery(intent=QueryIntent.MATCHUP, batter="V Kohli", bowler="K Rabada"), connection=con)
    assert result.status == QueryStatus.SUCCESS
    assert result.data.batter_id == "ba607b88"
    assert result.data.bowler_id == "e62dd25d"
    assert result.data.runs == 124
    assert result.data.balls == 69
    assert result.data.dismissals == 4


# --- 4. Kohli vs Rabada at the death ---------------------------------------------------


def test_kohli_vs_rabada_at_death(con):
    result = execute_query(
        StructuredQuery(intent=QueryIntent.MATCHUP, batter="V Kohli", bowler="K Rabada", phase="death"), connection=con
    )
    assert result.status == QueryStatus.SUCCESS
    assert result.data.matches == 1
    assert result.data.runs == 0
    assert result.data.balls == 1
    assert result.data.dismissals == 1


# --- 5. Kohli vs CSK -------------------------------------------------------------------


def test_kohli_vs_csk(con):
    result = execute_query(
        StructuredQuery(
            intent=QueryIntent.PLAYER_VS_TEAM, player="V Kohli", opponent_team="CSK", stat_type=StatType.BATTING
        ),
        connection=con,
    )
    assert result.status == QueryStatus.SUCCESS
    assert result.data.runs == 1174
    assert result.data.matches == 35
    assert result.data.hundreds == 0


# --- 6. Player at venue -----------------------------------------------------------------


def test_kohli_at_chinnaswamy(con):
    result = execute_query(
        StructuredQuery(
            intent=QueryIntent.PLAYER_AT_VENUE, player="V Kohli", venue="M Chinnaswamy Stadium", stat_type=StatType.BATTING
        ),
        connection=con,
    )
    assert result.status == QueryStatus.SUCCESS
    assert result.data.runs == 3448
    assert result.data.matches == 96


# --- 7. Compare two players --------------------------------------------------------------


def test_compare_kohli_and_rohit(con):
    result = execute_query(
        StructuredQuery(intent=QueryIntent.COMPARE_PLAYERS, players=["V Kohli", "RG Sharma"], stat_type=StatType.BATTING),
        connection=con,
    )
    assert result.status == QueryStatus.SUCCESS
    assert [s.player_id for s in result.data] == ["ba607b88", "740742ef"]
    assert result.data[0].runs == 9336
    assert result.data[1].runs == 7329


# --- 8. Qualified death-over bowling leaderboard ------------------------------------------


def test_qualified_death_overs_economy_leaderboard(con):
    result = execute_query(
        StructuredQuery(
            intent=QueryIntent.LEADERBOARD,
            stat_type=StatType.BOWLING,
            metric="economy",
            phase="death",
            min_sample_size=120,
            ranking=Ranking(metric="economy", limit=5),
        ),
        connection=con,
    )
    assert result.status == QueryStatus.SUCCESS
    assert len(result.data) == 5
    assert result.data[0].display_name == "SP Narine"
    # ascending (lowest economy first) and every entry meets the 120-legal-ball qualification
    economies = [row.economy for row in result.data]
    assert economies == sorted(economies)
    assert all(row.meets_qualification for row in result.data)


def test_single_letter_initial_a_player_resolves_unambiguously(con):
    """Phase 12 regression: "A Kumble" (Anil Kumble, a real, famous IPL bowler) must
    resolve to exactly the one real player with that display name, not fall into a
    false AMBIGUOUS_PLAYER result -- see docs/DECISIONS.md "Phase 12"."""
    result = execute_query(
        StructuredQuery(intent=QueryIntent.PLAYER_STATS, stat_type=StatType.BOWLING, player="A Kumble"), connection=con,
    )
    assert result.status == QueryStatus.SUCCESS
    assert result.data.display_name == "A Kumble"
    assert result.data.wickets == 45


def test_default_strike_rate_leaderboard_is_qualified_even_without_an_explicit_minimum(con):
    """Phase 12 regression: a plain "highest strike rate" question (no explicit
    "minimum N balls" phrase, so `min_sample_size` is `None`) must still apply
    `analytics.qualification.DEFAULT_QUALIFICATIONS["strike_rate"]` (>= 200 balls
    faced) by default -- CLAUDE.md rule 12. Before the Phase 12 fix,
    `registry._qualification_for` returned a concrete `NO_QUALIFICATION` object
    instead of `None` for this case, which silently defeated
    `batting_leaderboard`'s own `qualification is None -> apply the metric's default`
    fallback -- so the real (unfixed) leaderboard ranked players with as few as 2
    balls faced (e.g. a 400.0 strike rate off 2 balls) above every genuine
    high-volume batter. See docs/DECISIONS.md "Phase 12"."""
    result = execute_query(
        StructuredQuery(intent=QueryIntent.LEADERBOARD, stat_type=StatType.BATTING, metric="strike_rate", ranking=Ranking(metric="strike_rate", limit=10)),
        connection=con,
    )
    assert result.status == QueryStatus.SUCCESS
    assert len(result.data) == 10
    assert all(row.balls_faced >= 200 for row in result.data)


# --- 9. Innings record search --------------------------------------------------------------


def test_innings_search_150_plus_runs(con):
    """175* (CH Gayle vs RCB, 2013) and 158* (BB McCullum, IPL's opening match) are
    both widely-documented real IPL innings, confirmed present in this dataset."""
    result = execute_query(
        StructuredQuery(
            intent=QueryIntent.RECORD_SEARCH, search_target=SearchTarget.BATTING_INNINGS, search_thresholds=SearchThresholds(min_runs=150)
        ),
        connection=con,
    )
    assert result.status == QueryStatus.SUCCESS
    names_and_runs = [(row.display_name, row.runs) for row in result.data]
    assert ("CH Gayle", 175) in names_and_runs
    assert ("BB McCullum", 158) in names_and_runs
    assert all(row.runs >= 150 for row in result.data)


# --- 10. Impossible search returns proof-of-absence, not an error --------------------------


def test_impossible_search_returns_empty_list_not_error(con):
    result = execute_query(
        StructuredQuery(
            intent=QueryIntent.RECORD_SEARCH, search_target=SearchTarget.BATTING_INNINGS, search_thresholds=SearchThresholds(min_runs=500)
        ),
        connection=con,
    )
    assert result.status == QueryStatus.SUCCESS
    assert result.data == []
    assert result.error is None


# --- required edge cases -------------------------------------------------------------------


def test_ambiguous_player_reference(con):
    result = execute_query(
        StructuredQuery(intent=QueryIntent.PLAYER_STATS, player="Singh", stat_type=StatType.BATTING), connection=con
    )
    assert result.status == QueryStatus.ERROR
    assert result.error.code == QueryErrorCode.AMBIGUOUS_PLAYER
    assert len(result.error.candidates) > 1


def test_nonexistent_player_reference(con):
    result = execute_query(
        StructuredQuery(intent=QueryIntent.PLAYER_STATS, player="xyzrandomplayer", stat_type=StatType.BATTING),
        connection=con,
    )
    assert result.status == QueryStatus.ERROR
    assert result.error.code == QueryErrorCode.PLAYER_NOT_FOUND


def test_invalid_season_reference(con):
    result = execute_query(
        StructuredQuery(intent=QueryIntent.PLAYER_STATS, player="V Kohli", stat_type=StatType.BATTING, season="1999"),
        connection=con,
    )
    assert result.status == QueryStatus.ERROR
    assert result.error.code == QueryErrorCode.INVALID_SEASON


def test_invalid_metric_reference(con):
    result = execute_query(
        StructuredQuery(intent=QueryIntent.LEADERBOARD, stat_type=StatType.BATTING, metric="nonsense_metric"),
        connection=con,
    )
    assert result.status == QueryStatus.ERROR
    assert result.error.code == QueryErrorCode.UNSUPPORTED_METRIC
