"""Canonical entity definitions produced by ingestion (docs/DATA_MODEL.md).

These models represent the normalized, analytics-ready shape of the data — the
contract every downstream module (`rules`, `analytics`, `query_engine`) relies on.
They are populated exclusively by `ipl_intelligence.ingestion`; no other module should
construct them from raw source data directly.

Field-level provenance (CONFIRMED / DERIVED / CONDITIONALLY PRESENT / NOT PRESENT
against the real Cricsheet IPL dataset) is documented in docs/DATA_MODEL.md, not
repeated here — this module is the implementation of that spec.

Per CLAUDE.md rule 4 and the Phase 1 scope boundary: these models preserve raw factual
information (extras breakdown, dismissal kinds, delivery ordering) without deciding
cricket-statistical semantics such as "legal delivery" or "balls faced" — that
derivation belongs to the Phase 2 `rules` module.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field


class Player(BaseModel):
    """A canonical player identity, keyed by Cricsheet's stable registry id.

    Display names are NOT a reliable identity key on their own: the real dataset
    contains a name ("Harmeet Singh") that resolves to two different registry ids
    across different matches (two different real players), and registry ids that
    resolve to multiple name spellings across matches (e.g. "Navdeep Saini" /
    "NA Saini" — the same player). See docs/DATA_MODEL.md and DECISIONS.md.
    """

    player_id: str
    display_name: str
    known_aliases: list[str] = Field(default_factory=list)


class Team(BaseModel):
    """A canonical team identity, one row per distinct raw Cricsheet team name.

    Phase 1 deliberately does NOT merge historically renamed franchises (e.g. Kings XI
    Punjab / Punjab Kings) into a single team_id — see DECISIONS.md "Team identity
    policy". `data/external/team_name_history.csv` documents observed renames for a
    later phase to act on explicitly, if it chooses to.
    """

    team_id: str
    raw_name: str


class Venue(BaseModel):
    """A canonical venue identity.

    venue_id groups raw venue strings that differ only by a trailing ", City" /
    ", Area, City" suffix (a purely mechanical, evidence-checked normalization — see
    DECISIONS.md "Venue identity policy"). Venues that were genuinely renamed in the
    real world (e.g. Feroz Shah Kotla -> Arun Jaitley Stadium) are NOT merged in Phase
    1 and remain distinct venue_id rows; that relationship is documented separately in
    `data/external/venue_aliases.csv` for a later phase to decide on.
    """

    venue_id: str
    display_name: str
    raw_names: list[str] = Field(default_factory=list)
    city: str | None = None


class Match(BaseModel):
    match_id: str
    source_file: str
    source_data_version: str

    season_raw: str
    season_start_year: int

    start_date: date
    dates: list[date]

    city: str | None
    venue_raw: str
    venue_id: str

    event_name: str
    match_number: int | None
    stage: str | None

    team_type: str
    gender: str
    match_type: str
    overs_scheduled: int | None
    """Scheduled/nominal format overs (always 20 in the observed IPL dataset; 50 for
    ODIs). None for Test matches, whose source records no `info.overs` (confirmed by
    Phase 18 inspection of all 921 Cricsheet Tests). This is NOT the actual number of
    overs bowled in a rain-shortened innings — see docs/DATA_MODEL.md."""
    balls_per_over: int

    teams: list[str]
    """Raw team name pair, unordered as Cricsheet provides no home/away distinction."""

    toss_winner: str
    toss_decision: str

    winner: str | None
    win_by_runs: int | None
    win_by_wickets: int | None
    result_special: str | None
    """"tie" | "no result" | None — Cricsheet's outcome.result field."""
    eliminator_winner: str | None
    """Team that won a Super-Over-based tiebreaker, when present (independent of the
    innings-level is_super_over flag on Innings)."""
    dls_applied: bool
    """True iff outcome.method == "D/L" in the source."""

    player_of_match: list[str]

    match_type_number: int | None = None
    """Phase 18: Cricsheet's per-format running number (e.g. Test no. 2234), present on
    international matches."""
    win_by_innings: int | None = None
    """Phase 18: Test innings victories (`outcome.by.innings`, alongside `by.runs`)."""
    outcome_method: str | None = None
    """Phase 18: raw `outcome.method` ("D/L", "Awarded") -- `dls_applied` stays the
    boolean view of the same field."""


class Innings(BaseModel):
    match_id: str
    innings_number: int
    """1-based position in the source's innings array. Deliberately NOT assumed to
    cap at 2 or 4 — a real match in this dataset (1216517, MI vs KXIP 2020-10-18) has
    6 innings from a double Super Over. See DECISIONS.md "Super Over representation"."""
    batting_team: str
    is_super_over: bool

    target_runs: int | None
    target_overs: float | None
    """Present only for a normal (non-Super-Over) chasing innings in the observed data.
    Almost always a whole number, but confirmed NOT always integral: one real match
    (392186, a D/L-adjusted match) has target_overs = 9.2, using cricket over-notation
    where the digit after the decimal point is a ball count (0-5), not a decimal
    fraction of an over. Consumers must not treat this as ordinary float arithmetic —
    see docs/DATA_MODEL.md."""

    total_runs: int
    """Pure sum of delivery-level total_runs — arithmetic aggregation, not a rules
    judgment, so in scope for Phase 1."""
    total_wickets: int
    """Pure count of dismissals — arithmetic aggregation, not a rules judgment."""
    delivery_count: int
    """Count of all recorded deliveries (including wides/no-balls) — NOT the same as
    legal balls bowled, which is a Phase 2 `rules` concern."""

    absent_hurt: list[str] = Field(default_factory=list)
    miscounted_overs: dict | None = None
    """Raw pass-through of Cricsheet's own over-miscount annotation, when present."""

    declared: bool = False
    """Phase 18: the batting side declared (Tests; `innings.declared` in the source)."""
    penalty_runs_pre: int = 0
    penalty_runs_post: int = 0
    """Phase 18: innings-level penalty runs (`innings.penalty_runs.pre/post`), awarded
    to the batting side but recorded on NO delivery -- so they are NOT in `total_runs`.
    Scorecard total = total_runs + penalty_runs_pre + penalty_runs_post."""
    powerplays: list[dict] = Field(default_factory=list)
    """Phase 18: the recorded powerplay spans (`[{"from": 0.1, "to": 9.6, "type":
    "mandatory"}, ...]`, over.ball notation, 0-indexed overs) -- ODIs and T20Is only."""


class Delivery(BaseModel):
    match_id: str
    innings_number: int

    delivery_id: str
    """Stable row identity: f"{match_id}_{innings_number}_{delivery_index}"."""
    delivery_index: int
    """0-based position across the innings' flattened overs -> deliveries sequence."""
    over_number: int
    """0-indexed, confirmed against the real source (first over is over 0)."""
    delivery_sequence_in_over: int
    """0-based position within this over's delivery list (includes illegal deliveries)."""
    actual_delivery: str
    """Raw "over.ball" label from the source, preserved verbatim (e.g. "0.5" can repeat
    when a wide/no-ball is re-bowled)."""

    batter: str
    non_striker: str
    bowler: str

    batter_runs: int
    extras_total: int
    total_runs: int
    non_boundary: bool
    """True marks a 4/6 total that was run rather than an actual boundary."""

    wides: int | None
    noballs: int | None
    byes: int | None
    legbyes: int | None
    penalty: int | None
    """Each extras type is independently optional: the real dataset contains delivery
    records with more than one simultaneously (e.g. no-ball + bye, penalty + wide), so
    this is modeled as a breakdown rather than a single extras_type enum. See
    docs/DATA_MODEL.md and DECISIONS.md."""

    is_wicket: bool
    """Pure presence observation (this delivery has >=1 associated dismissal) — not a
    bowler-credit judgment, which belongs to Phase 2's `rules` module."""


class Dismissal(BaseModel):
    match_id: str
    innings_number: int
    delivery_id: str
    dismissal_index: int
    """0-based position within the delivery's wickets list. The source schema supports
    more than one dismissal per delivery; 0 such cases were observed in this IPL
    dataset, but the model stays 1-to-many to remain faithful to the schema."""

    kind: str
    player_out: str
    fielders: list[str] = Field(default_factory=list)


class PlayerRegistryEntry(BaseModel):
    """One (match, raw name) -> player_id resolution, flattened from each match file's
    own info.registry.people mapping.

    This table exists because raw name strings are not a safe global join key (see
    Player's docstring) — resolving a Delivery's `batter`/`bowler`/`non_striker` string
    to a global player_id must go through the registry mapping for that specific match,
    not through a global name lookup.
    """

    match_id: str
    raw_name: str
    player_id: str
