"""Parse a raw Cricsheet IPL match JSON file into canonical entities.

Schema confirmed by direct inspection of the official Cricsheet IPL JSON dataset
(data_version 1.2.0, 1243 matches) during Phase 1 — see docs/DATA_MODEL.md for the
full field-by-field provenance. This module implements that confirmed mapping; it does
not guess at fields that weren't actually observed.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from ipl_intelligence.models import (
    Delivery,
    Dismissal,
    Innings,
    Match,
    Player,
    PlayerRegistryEntry,
    Team,
    Venue,
)


class MatchParseError(ValueError):
    """Raised when a raw match file doesn't match the confirmed Cricsheet schema
    closely enough to parse safely. Callers must not swallow this silently."""


@dataclass
class ParsedMatch:
    match: Match
    innings: list[Innings]
    deliveries: list[Delivery]
    dismissals: list[Dismissal]
    player_registry_entries: list[PlayerRegistryEntry]
    team_raw_names: set[str] = field(default_factory=set)


def normalize_team_id(raw_name: str) -> str:
    """Slugify a raw team name into a team_id.

    Deliberately 1:1 with the raw name (no cross-season merging of renamed
    franchises) — see DECISIONS.md "Team identity policy".
    """
    slug = re.sub(r"[^a-z0-9]+", "_", raw_name.strip().lower()).strip("_")
    return slug


def normalize_venue(raw_venue: str) -> tuple[str, str]:
    """Split a raw venue string into (venue_id, display_name).

    Confirmed against the real dataset: many venues are recorded under a base name
    plus an optional ", Area, City" suffix that varies by season for the *same*
    physical ground (e.g. "Eden Gardens" / "Eden Gardens, Kolkata"). This mechanical
    comma-split rule merges only that case. Genuinely renamed venues (e.g. Feroz Shah
    Kotla -> Arun Jaitley Stadium) are NOT merged here — see DECISIONS.md "Venue
    identity policy" and data/external/venue_aliases.csv.
    """
    display_name = raw_venue.split(",")[0].strip()
    venue_id = re.sub(r"[^a-z0-9]+", "_", display_name.lower()).strip("_")
    return venue_id, display_name


def parse_season(season_raw: Any) -> tuple[str, int]:
    """Return (season_raw_str, season_start_year) from Cricsheet's season field.

    Confirmed representations in the real dataset: a bare year ("2017", sometimes as
    an int) or a "YYYY/YY" span string ("2007/08"). Both are preserved as season_raw;
    season_start_year is derived from the leading 4-digit year.
    """
    season_str = str(season_raw)
    match = re.match(r"(\d{4})", season_str)
    if not match:
        raise MatchParseError(f"Could not parse a leading year from season value {season_raw!r}")
    return season_str, int(match.group(1))


def _parse_date(value: str) -> date:
    return date.fromisoformat(value)


def parse_match_file(path: Path) -> ParsedMatch:
    """Parse one raw Cricsheet match JSON file into canonical entities.

    Raises MatchParseError with the file path in the message if the file doesn't
    contain the fields this project's ingestion confirmed as required (see
    docs/DATA_MODEL.md) — never silently skips or guesses a missing required field.
    """
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MatchParseError(f"{path}: could not read/parse as JSON: {exc}") from exc

    try:
        return _parse_loaded(raw, path)
    except MatchParseError:
        raise
    except (KeyError, TypeError, ValueError) as exc:
        raise MatchParseError(f"{path}: unexpected structure ({type(exc).__name__}: {exc})") from exc


def _parse_loaded(raw: dict[str, Any], path: Path) -> ParsedMatch:
    for required_key in ("meta", "info", "innings"):
        if required_key not in raw:
            raise MatchParseError(f"{path}: missing required top-level key {required_key!r}")

    info = raw["info"]
    match_id = path.stem

    dates = [_parse_date(d) for d in info["dates"]]
    if not dates:
        raise MatchParseError(f"{path}: info.dates is empty")

    season_raw, season_start_year = parse_season(info["season"])

    venue_raw = info["venue"]
    venue_id, _venue_display = normalize_venue(venue_raw)

    teams = info["teams"]
    if len(teams) != 2:
        raise MatchParseError(f"{path}: expected exactly 2 teams, found {teams!r}")

    outcome = info.get("outcome", {})
    by = outcome.get("by", {})
    event = info.get("event", {})

    match = Match(
        match_id=match_id,
        source_file=str(path.name),
        source_data_version=raw["meta"]["data_version"],
        season_raw=season_raw,
        season_start_year=season_start_year,
        start_date=dates[0],
        dates=dates,
        city=info.get("city"),
        venue_raw=venue_raw,
        venue_id=venue_id,
        event_name=event.get("name", ""),
        match_number=event.get("match_number"),
        stage=event.get("stage"),
        team_type=info["team_type"],
        gender=info["gender"],
        match_type=info["match_type"],
        overs_scheduled=info.get("overs") if info["match_type"] == "Test" else info["overs"],
        balls_per_over=info["balls_per_over"],
        teams=list(teams),
        toss_winner=info["toss"]["winner"],
        toss_decision=info["toss"]["decision"],
        winner=outcome.get("winner"),
        win_by_runs=by.get("runs"),
        win_by_wickets=by.get("wickets"),
        result_special=outcome.get("result"),
        eliminator_winner=outcome.get("eliminator"),
        dls_applied=outcome.get("method") == "D/L",
        player_of_match=info.get("player_of_match", []),
        match_type_number=info.get("match_type_number"),
        win_by_innings=by.get("innings"),
        outcome_method=outcome.get("method"),
    )

    registry_people: dict[str, str] = info.get("registry", {}).get("people", {})
    player_registry_entries = [
        PlayerRegistryEntry(match_id=match_id, raw_name=name, player_id=pid)
        for name, pid in registry_people.items()
    ]

    innings_list: list[Innings] = []
    deliveries: list[Delivery] = []
    dismissals: list[Dismissal] = []

    for innings_seq, raw_innings in enumerate(raw["innings"], start=1):
        innings_deliveries, innings_dismissals = _parse_deliveries(
            match_id, innings_seq, raw_innings.get("overs", [])
        )
        deliveries.extend(innings_deliveries)
        dismissals.extend(innings_dismissals)

        target = raw_innings.get("target")

        innings_list.append(
            Innings(
                match_id=match_id,
                innings_number=innings_seq,
                batting_team=raw_innings["team"],
                is_super_over=bool(raw_innings.get("super_over", False)),
                target_runs=target["runs"] if target else None,
                target_overs=target["overs"] if target else None,
                total_runs=sum(d.total_runs for d in innings_deliveries),
                total_wickets=len(innings_dismissals),
                delivery_count=len(innings_deliveries),
                absent_hurt=raw_innings.get("absent_hurt", []),
                miscounted_overs=_normalize_miscounted(raw_innings.get("miscounted_overs")),
                declared=bool(raw_innings.get("declared", False)),
                penalty_runs_pre=int((raw_innings.get("penalty_runs") or {}).get("pre", 0)),
                penalty_runs_post=int((raw_innings.get("penalty_runs") or {}).get("post", 0)),
                powerplays=list(raw_innings.get("powerplays", [])),
            )
        )

    return ParsedMatch(
        match=match,
        innings=innings_list,
        deliveries=deliveries,
        dismissals=dismissals,
        player_registry_entries=player_registry_entries,
        team_raw_names=set(teams),
    )


def _normalize_miscounted(value: dict | None) -> dict | None:
    """Phase 18: a few real Test records store the ball count as a string
    (`{"33": {"balls": "5"}}`, 2 innings) where every other record has an int --
    normalized to int (lossless) so the column has one type."""
    if not value:
        return value
    out = {}
    for over, entry in value.items():
        entry = dict(entry)
        if isinstance(entry.get("balls"), str) and entry["balls"].isdigit():
            entry["balls"] = int(entry["balls"])
        out[over] = entry
    return out


def _parse_deliveries(
    match_id: str, innings_number: int, raw_overs: list[dict[str, Any]]
) -> tuple[list[Delivery], list[Dismissal]]:
    deliveries: list[Delivery] = []
    dismissals: list[Dismissal] = []
    delivery_index = 0

    for raw_over in raw_overs:
        over_number = raw_over["over"]
        for seq_in_over, raw_deliv in enumerate(raw_over.get("deliveries", [])):
            runs = raw_deliv["runs"]
            extras = raw_deliv.get("extras", {})
            wickets = raw_deliv.get("wickets", [])

            delivery_id = f"{match_id}_{innings_number}_{delivery_index}"

            deliveries.append(
                Delivery(
                    match_id=match_id,
                    innings_number=innings_number,
                    delivery_id=delivery_id,
                    delivery_index=delivery_index,
                    over_number=over_number,
                    delivery_sequence_in_over=seq_in_over,
                    actual_delivery=raw_deliv.get("actual_delivery", f"{over_number}.{seq_in_over + 1}"),
                    batter=raw_deliv["batter"],
                    non_striker=raw_deliv["non_striker"],
                    bowler=raw_deliv["bowler"],
                    batter_runs=runs["batter"],
                    extras_total=runs["extras"],
                    total_runs=runs["total"],
                    non_boundary=bool(runs.get("non_boundary", False)),
                    wides=extras.get("wides"),
                    noballs=extras.get("noballs"),
                    byes=extras.get("byes"),
                    legbyes=extras.get("legbyes"),
                    penalty=extras.get("penalty"),
                    is_wicket=bool(wickets),
                )
            )

            for dismissal_index, raw_wicket in enumerate(wickets):
                dismissals.append(
                    Dismissal(
                        match_id=match_id,
                        innings_number=innings_number,
                        delivery_id=delivery_id,
                        dismissal_index=dismissal_index,
                        kind=raw_wicket["kind"],
                        player_out=raw_wicket["player_out"],
                        fielders=[f.get("name", "") for f in raw_wicket.get("fielders", [])],
                    )
                )

            delivery_index += 1

    return deliveries, dismissals


def build_teams(parsed_matches: list[ParsedMatch]) -> list[Team]:
    """Distinct raw team names across the whole dataset, one Team per raw string —
    see DECISIONS.md "Team identity policy" for why renamed franchises aren't merged."""
    raw_names: set[str] = set()
    for pm in parsed_matches:
        raw_names |= pm.team_raw_names
    return [Team(team_id=normalize_team_id(name), raw_name=name) for name in sorted(raw_names)]


def build_venues(parsed_matches: list[ParsedMatch]) -> list[Venue]:
    """Group raw venue strings by the mechanical comma-split rule (normalize_venue)."""
    raw_names_by_id: dict[str, set[str]] = {}
    display_by_id: dict[str, str] = {}
    cities_by_id: dict[str, Counter[str]] = {}

    for pm in parsed_matches:
        venue_id, display_name = normalize_venue(pm.match.venue_raw)
        raw_names_by_id.setdefault(venue_id, set()).add(pm.match.venue_raw)
        display_by_id[venue_id] = display_name
        if pm.match.city:
            cities_by_id.setdefault(venue_id, Counter())[pm.match.city] += 1

    venues = []
    for venue_id in sorted(raw_names_by_id):
        city_counter = cities_by_id.get(venue_id)
        city = city_counter.most_common(1)[0][0] if city_counter else None
        venues.append(
            Venue(
                venue_id=venue_id,
                display_name=display_by_id[venue_id],
                raw_names=sorted(raw_names_by_id[venue_id]),
                city=city,
            )
        )
    return venues


def build_players(parsed_matches: list[ParsedMatch]) -> list[Player]:
    """Aggregate the per-match name->id registry entries into one canonical Player per
    id, with the most frequently observed name as display_name and every other
    observed spelling recorded as a known alias — see Player's docstring for why
    display name alone is not a safe join key."""
    name_counts_by_id: dict[str, Counter[str]] = {}
    for pm in parsed_matches:
        for entry in pm.player_registry_entries:
            name_counts_by_id.setdefault(entry.player_id, Counter())[entry.raw_name] += 1

    players = []
    for player_id in sorted(name_counts_by_id):
        counts = name_counts_by_id[player_id]
        display_name = max(sorted(counts), key=lambda n: counts[n])
        aliases = sorted(n for n in counts if n != display_name)
        players.append(Player(player_id=player_id, display_name=display_name, known_aliases=aliases))
    return players
