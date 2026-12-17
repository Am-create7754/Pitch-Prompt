"""Golden/reference validation for Phase 6 (`ipl_intelligence.nlu.ask`) against the
real local dataset -- the required real-data validation questions from this phase's
brief, end to end through `ask()`. Same skip-if-absent pattern as every other golden
test file (see tests/golden/test_analytics_reference.py). Full names ("Virat Kohli",
not bare "Kohli") are used for successful examples because "Kohli" alone is a genuine
real ambiguity in this dataset (two real players -- T Kohli/V Kohli, see
docs/DECISIONS.md "Phase 5: player resolution surname/first-initial algorithm") --
that same bare-surname case is reused below as the required ambiguous-entity example.
Every expected number matches the equivalent Phase 5 golden query in
tests/golden/test_query_engine_reference.py exactly, proving Phase 6 never alters a
statistical result.
"""

from pathlib import Path

import duckdb
import pytest

from ipl_intelligence.nlu.ask import ask
from ipl_intelligence.nlu.model import ParseStatus
from ipl_intelligence.query_engine.model import QueryErrorCode, QueryStatus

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


# 1. player career stats
def test_player_career_stats(con):
    result = ask("Virat Kohli career stats", connection=con)
    assert result.parse.status == ParseStatus.PARSED
    assert result.result.status == QueryStatus.SUCCESS
    assert result.result.data.player_id == "ba607b88"
    assert result.result.data.runs == 9336


# 2. player season stats
def test_player_season_stats(con):
    result = ask("How did Virat Kohli perform in 2016?", connection=con)
    assert result.result.status == QueryStatus.SUCCESS
    assert result.result.data.runs == 973
    assert result.result.data.hundreds == 4


# 3. batter-vs-bowler
def test_batter_vs_bowler(con):
    result = ask("Virat Kohli vs Rabada", connection=con)
    assert result.result.status == QueryStatus.SUCCESS
    assert result.result.data.runs == 124
    assert result.result.data.balls == 69


# 4. matchup + phase
def test_matchup_at_death(con):
    result = ask("Virat Kohli vs Rabada in death overs", connection=con)
    assert result.result.status == QueryStatus.SUCCESS
    assert result.result.data.matches == 1
    assert result.result.data.dismissals == 1


# 5. player-vs-team
def test_player_vs_team(con):
    result = ask("Virat Kohli vs CSK", connection=con)
    assert result.result.status == QueryStatus.SUCCESS
    assert result.result.data.runs == 1174
    assert result.result.data.matches == 35


# 6. death-over player stats
def test_death_over_player_stats(con):
    result = ask("Virat Kohli death overs stats", connection=con)
    assert result.result.status == QueryStatus.SUCCESS
    assert result.result.data.player_id == "ba607b88"


# 7. qualified leaderboard
def test_qualified_death_economy_leaderboard(con):
    result = ask("best death bowler by economy minimum 120 balls", connection=con)
    assert result.parse.status == ParseStatus.PARSED
    assert result.result.status == QueryStatus.SUCCESS
    assert result.result.data[0].display_name == "SP Narine"
    economies = [row.economy for row in result.result.data]
    assert economies == sorted(economies)


# 8. player comparison
def test_player_comparison(con):
    result = ask("compare Virat Kohli and RG Sharma", connection=con)
    assert result.result.status == QueryStatus.SUCCESS
    assert [s.player_id for s in result.result.data] == ["ba607b88", "740742ef"]
    assert result.result.data[0].runs == 9336
    assert result.result.data[1].runs == 7329


# 9. venue query
def test_venue_query(con):
    result = ask("Virat Kohli at M Chinnaswamy Stadium", connection=con)
    assert result.result.status == QueryStatus.SUCCESS
    assert result.result.data.runs == 3448
    assert result.result.data.matches == 96


# 10. record search
def test_record_search(con):
    result = ask("Virat Kohli innings above 100", connection=con)
    assert result.result.status == QueryStatus.SUCCESS
    assert all(row.runs >= 100 for row in result.result.data)
    assert any(row.season_raw == "2016" and row.runs == 113 for row in result.result.data)


# 11. impossible record search -- proof of absence, not an error
def test_impossible_record_search(con):
    result = ask("Virat Kohli innings above 5000", connection=con)
    assert result.result.status == QueryStatus.SUCCESS
    assert result.result.data == []


# 12. Hinglish query
def test_hinglish_query(con):
    result = ask("RG Sharma ne 2016 me kitne runs banaye?", connection=con)
    assert result.parse.status == ParseStatus.PARSED
    assert result.parse.matched_rule == "hinglish"
    assert result.result.status == QueryStatus.SUCCESS
    assert result.result.data.player_id == "740742ef"
    assert result.result.data.runs == 489


# 13. ambiguous entity -- bare "Kohli" is a real ambiguity (T Kohli / V Kohli)
def test_ambiguous_entity(con):
    result = ask("Kohli vs Rabada", connection=con)
    assert result.parse.status == ParseStatus.PARSED
    assert result.result.status == QueryStatus.ERROR
    assert result.result.error.code == QueryErrorCode.AMBIGUOUS_PLAYER


# 14. unsupported analytical concept
def test_unsupported_concept(con):
    result = ask("Who is the most clutch IPL player ever?", connection=con)
    assert result.parse.status == ParseStatus.UNSUPPORTED
    assert result.parse.unsupported_concept == "clutch"
    assert result.result is None


# matchup discovery, wired in this phase to route Phase 4's `batter_vs_bowlers`
def test_matchup_discovery(con):
    result = ask("Who dismissed RG Sharma most?", connection=con)
    assert result.result.status == QueryStatus.SUCCESS
    assert result.result.data[0].bowler_display_name == "SP Narine"
    assert result.result.data[0].dismissals == 8


# Role-word and question-lead-in phrasings (previously misparsed: "virat kohli batting"
# / "who has the best" were treated as player names).
def test_batting_stats_role_word(con):
    result = ask("Virat Kohli batting stats", connection=con)
    assert result.result.status == QueryStatus.SUCCESS
    assert result.result.data.player_id == "ba607b88" and result.result.data.runs == 9336


def test_bare_surname_with_role_word_is_ambiguous_not_misnamed(con):
    """Before the fix the "player" was 'kohli batting' (not found). Now the name is
    'kohli', which Phase 5 correctly refuses to guess: T Kohli or V Kohli."""
    result = ask("Kohli batting stats", connection=con)
    assert result.result.error.code == QueryErrorCode.AMBIGUOUS_PLAYER
    assert {c.display_name for c in result.result.error.candidates} == {"T Kohli", "V Kohli"}


def test_batting_stats_role_word_with_season(con):
    result = ask("V Kohli batting stats in 2016", connection=con)
    assert result.result.status == QueryStatus.SUCCESS
    assert result.result.data.runs == 973


def test_bowling_stats_role_word(con):
    result = ask("Bumrah bowling stats", connection=con)
    assert result.result.status == QueryStatus.SUCCESS
    assert result.result.data.display_name == "JJ Bumrah" and result.result.data.wickets > 150


def test_who_has_the_best_death_economy_is_a_qualified_leaderboard(con):
    result = ask("Who has the best economy in the death overs?", connection=con)
    assert result.parse.matched_rule == "leaderboard"
    assert result.result.status == QueryStatus.SUCCESS
    assert result.result.data[0].display_name == "SP Narine"
    assert all(row.meets_qualification for row in result.result.data)
    economies = [row.economy for row in result.result.data]
    assert economies == sorted(economies)


def test_who_has_the_most_runs_in_a_season(con):
    result = ask("who has the most runs in 2016", connection=con)
    assert result.result.status == QueryStatus.SUCCESS
    assert result.result.data[0].display_name == "V Kohli" and result.result.data[0].runs == 973
