"""Context around one match, each figure as of the day BEFORE it started: player cards
(career in this format, from the existing `analytics.batting` / `analytics.bowling`
functions with a format + date filter -- never a new aggregate query) and the venue's
record in this format and gender."""

from __future__ import annotations

import duckdb

from ipl_intelligence.analytics.batting import get_batting_stats
from ipl_intelligence.analytics.bowling import get_bowling_stats
from ipl_intelligence.analytics.filters import AnalyticsFilters
from ipl_intelligence.matchcentre.analysis import day_before
from ipl_intelligence.matchcentre.model import CareerLine, MatchAnalysis, PlayerCard, VenueProfile


def player_cards(analysis: MatchAnalysis, con: duckdb.DuckDBPyConnection) -> dict[str, PlayerCard]:
    h = analysis.header
    as_of = day_before(h.dates[0])
    involved: dict[str, tuple[str, str]] = {}
    for inn in analysis.innings:
        for b in inn.batting:
            if b.player_id:
                involved.setdefault(b.player_id, (b.name, inn.batting_team))
        for b in inn.bowling:
            if b.player_id:
                involved.setdefault(b.player_id, (b.name, inn.bowling_team))
    cards: dict[str, PlayerCard] = {}
    for pid, (name, team) in involved.items():
        f = AnalyticsFilters(player_id=pid, match_format=h.format, date_to=as_of)
        bat = get_batting_stats(f, connection=con)
        bowl = get_bowling_stats(f, connection=con)
        batting = CareerLine(
            matches=bat.matches, innings=bat.innings, runs=bat.runs, average=_r(bat.average), strike_rate=_r(bat.strike_rate),
            highest=bat.highest_score, hundreds=bat.hundreds, fifties=bat.fifties,
        ) if bat.innings else None
        bowling = CareerLine(
            matches=bowl.matches, innings=bowl.innings_bowled, wickets=bowl.wickets, economy=_r(bowl.economy),
            bowling_average=_r(bowl.average), bowling_strike_rate=_r(bowl.strike_rate), best_bowling=bowl.best_bowling_figures_display,
        ) if bowl.innings_bowled else None
        cards[pid] = PlayerCard(player_id=pid, name=name, team=team, format=h.format, as_of=as_of, batting=batting, bowling=bowling,
                                first_match=batting is None and bowling is None)
    return cards


def _r(v: float | None) -> float | None:
    return None if v is None else round(v, 2)


def venue_profile(analysis: MatchAnalysis, con: duckdb.DuckDBPyConnection) -> VenueProfile:
    h = analysis.header
    as_of = day_before(h.dates[0])
    rows = con.execute(
        """
        WITH m AS (
            SELECT match_id, winner, result_special FROM matches
            WHERE venue_id = ? AND format = ? AND gender = ? AND start_date <= ?
        ), inn AS (
            SELECT i.match_id, i.innings_number, i.batting_team,
                   i.total_runs + i.penalty_runs_pre + i.penalty_runs_post AS total
            FROM innings i JOIN m USING (match_id) WHERE NOT i.is_super_over
        )
        SELECT
            (SELECT count(*) FROM m),
            (SELECT avg(total) FROM inn JOIN m USING (match_id) WHERE innings_number = 1 AND coalesce(m.result_special, '') <> 'no result'),
            (SELECT max(total) FROM inn),
            (SELECT arg_max(batting_team, total) FROM inn),
            (SELECT count(*) FROM m JOIN inn USING (match_id) WHERE inn.innings_number = 2 AND m.winner = inn.batting_team),
            (SELECT count(*) FROM m WHERE winner IS NOT NULL),
            (SELECT count(*) FROM m WHERE result_special = 'draw')
        """,
        [h.venue_id, h.format, h.gender, as_of],
    ).fetchone()
    matches, avg1, high, high_team, chase_wins, decided, draws = rows
    test = h.format == "Test"
    return VenueProfile(
        venue_id=h.venue_id, name=h.venue_name, city=h.city, format=h.format, gender=h.gender, matches_before=int(matches),
        first_innings_average=None if avg1 is None else round(float(avg1), 1), highest_total=None if high is None else int(high),
        highest_total_team=high_team, chasing_wins=None if test else int(chase_wins), decided_matches=None if test else int(decided),
        draws=int(draws) if test else None,
    )
