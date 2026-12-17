"""Structured Phase 8 result models. Every public `match_intelligence` function
returns one of these (CLAUDE.md rule 5) -- never a formatted string, never a bare
dict/DataFrame. `MatchIntelligence`, the top-level composite, deliberately does NOT
embed the full per-delivery reconstruction (`DeliveryState` list) -- it references
compact, already-aggregated summaries (`OverState` per over, `Partnership` per
partnership, event lists) so it stays a genuine "evidence object," not a duplicated
delivery dump (this phase's requirement 11).
"""

from __future__ import annotations

from pydantic import BaseModel

from ipl_intelligence.analytics.models import PlayerInningsBatting, PlayerInningsBowling


class DeliveryState(BaseModel):
    """Full reconstructed state at one delivery -- the finest-grain unit everything
    else in this module is built from. Not embedded in `MatchIntelligence`; returned
    directly by `state.reconstruct_innings_deliveries` for callers (visualization hover
    detail, lower-level tests) that need ball-by-ball detail."""

    match_id: str
    innings_number: int
    delivery_index: int
    over_number: int
    """0-indexed, per Phase 1's confirmed convention (docs/DATA_MODEL.md)."""
    delivery_sequence_in_over: int
    legal_ball_number: int | None
    """1-based position among legal deliveries in the innings; null for an illegal
    (wide/no-ball) delivery -- see docs/ANALYTICS_SPEC.md "Innings score progression"."""
    is_legal_delivery: bool

    batter_id: str
    batter_display_name: str
    non_striker_id: str
    non_striker_display_name: str
    bowler_id: str
    bowler_display_name: str

    batter_runs: int
    total_runs: int
    is_wicket: bool
    player_out_id: str | None
    player_out_display_name: str | None
    dismissal_kind: str | None

    score_after: int
    """Cumulative team runs, inclusive of this delivery (`innings_runs_after_delivery`)."""
    wickets_after: int
    """Cumulative team wickets, inclusive of this delivery (`innings_wickets_after_delivery`
    -- already the rules-correct count, excludes `retired hurt`)."""

    partnership_group: int
    """0-based index of the maximal run of consecutive deliveries sharing the same
    batting pair (`{batter_id, non_striker_id}`) -- the grouping key
    `partnerships.reconstruct_partnerships` consumes directly."""


class OverState(BaseModel):
    """One over's aggregate state -- the primary input for score-progression/
    over-by-over visualizations (this phase's requirement 5), computed once per innings
    and reused rather than re-derived per chart."""

    match_id: str
    innings_number: int
    over_number: int
    legal_balls: int
    runs: int
    wickets: int
    boundaries: int
    """fours + sixes hit this over."""
    dot_balls: int
    cumulative_runs: int
    cumulative_wickets: int
    cumulative_legal_balls: int
    run_rate: float | None
    """Cumulative run rate through the end of this over (runs per legal 6-ball over).
    Undefined (null) when zero legal balls have been bowled yet."""
    over_run_rate: float | None
    """This over's own run rate, undefined only for a partial/zero-legal-ball over
    (e.g. the innings ended mid-over)."""
    required_run_rate: float | None
    """Chase innings only -- required run rate AFTER this over. Null for a
    non-chasing innings or once the target is reached."""
    runs_required: int | None
    balls_remaining: int | None
    phase: str
    """"powerplay"/"middle"/"death" -- `ipl_intelligence.analytics.phases`, unchanged."""


class Partnership(BaseModel):
    """One batting partnership -- a maximal run of consecutive deliveries sharing the
    same two-batter pair (docs/ANALYTICS_SPEC.md "Match-level statistics: Partnership",
    made concrete in Phase 8). See `partnerships.py` for the exact reconstruction
    algorithm and why it's more reliable than inferring partnerships from wicket
    intervals alone."""

    match_id: str
    innings_number: int
    partnership_index: int
    batter_a_id: str
    batter_a_display_name: str
    batter_a_runs: int
    """Runs scored by this batter while on strike during this partnership only (not
    their whole-innings total)."""
    batter_b_id: str
    batter_b_display_name: str
    batter_b_runs: int

    runs: int
    """Total team runs added during this partnership (all extras included -- the
    standard cricket partnership figure, not just the two batters' combined runs)."""
    legal_balls: int
    start_over: int
    end_over: int
    start_score: int
    """Team score when this partnership began (= end_score of the previous one, or 0)."""
    end_score: int

    ended_by_dismissal: bool
    """False if the partnership was unbeaten at the end of the innings (no wicket
    ended it -- overs completed, chase achieved, or innings otherwise stopped)."""
    dismissed_player_id: str | None
    dismissed_player_display_name: str | None
    dismissal_kind: str | None


class CollapseCriteria(BaseModel):
    """Configurable collapse-detection thresholds -- this phase explicitly forbids
    treating any single threshold as universal cricket truth (docs/ANALYTICS_SPEC.md
    "Match-level statistics: Collapse"). A result is always reported as "detected under
    criterion X," never as an unqualified claim."""

    min_wickets: int = 4
    max_runs: int = 25
    max_legal_balls: int | None = None
    """None = no ball-count constraint (only wickets/runs matter); set to also require
    the wickets fell within a maximum number of legal deliveries."""

    def label(self) -> str:
        parts = [f">= {self.min_wickets} wickets", f"<= {self.max_runs} runs"]
        if self.max_legal_balls is not None:
            parts.append(f"<= {self.max_legal_balls} legal balls")
        return ", ".join(parts)


class CollapseEvent(BaseModel):
    """One detected collapse under a specific `CollapseCriteria` -- a structured,
    evidenced fact ("N wickets for M runs between overs X-Y"), never a subjective
    historical judgment."""

    match_id: str
    innings_number: int
    criteria: CollapseCriteria
    start_over: int
    end_over: int
    start_score: int
    end_score: int
    wickets_lost: int
    runs_added: int
    legal_balls: int
    players_dismissed: list[str]
    """Display names, in dismissal order."""
    start_wickets: int | None = None
    """Team wickets down immediately before the collapse's first wicket (Phase 13,
    additive) -- with `start_score` this gives the collapse's opening state exactly,
    e.g. 120/2, read from the same running-state columns as every other field."""
    end_wickets: int | None = None
    """Team wickets down on the collapse's final wicket (e.g. 137/6 with `end_score`)."""


class ScoringWindow(BaseModel):
    """One windowed measurement used by the swing detector -- exposed so an
    acceleration/slowdown claim is always backed by the actual before/after numbers,
    not a hidden internal score."""

    start_over: int
    end_over: int
    legal_balls: int
    runs: int
    boundaries: int
    dot_balls: int
    wickets: int
    run_rate: float | None


class SwingEvent(BaseModel):
    """A detected scoring acceleration, slowdown, or wicket cluster -- comparing two
    consecutive configurable windows (docs/DECISIONS.md "Phase 8: swing-detection
    thresholds"). `kind` is one of "acceleration"/"slowdown"/"wicket_cluster\""""

    match_id: str
    innings_number: int
    kind: str
    before: ScoringWindow
    after: ScoringWindow
    run_rate_delta: float | None
    """`after.run_rate - before.run_rate`, when both are defined."""


class ChasePressurePoint(BaseModel):
    """Chase-innings state at one over boundary -- deliberately NOT a "win
    probability": every field is a directly measurable quantity (docs/ANALYTICS_SPEC.md
    "Chase pressure engine" -- no percentage is manufactured)."""

    match_id: str
    innings_number: int
    over_number: int
    target: int
    score: int
    runs_required: int
    legal_balls_remaining: int
    wickets_remaining: int
    current_run_rate: float | None
    required_run_rate: float | None
    recent_run_rate: float | None
    """Run rate over the last `pressure.RECENT_WINDOW_OVERS` overs (a rolling recent
    scoring-rate signal, distinct from the whole-innings `current_run_rate`)."""
    recent_dot_balls: int
    recent_boundaries: int
    recent_wickets: int


class TurningPointEvidence(BaseModel):
    """The measurable before/after facts backing one turning-point candidate --
    always present, always traceable to a concrete `CollapseEvent`/`SwingEvent`/
    `ChasePressurePoint` pair, never an LLM-asserted judgment (docs/AI_BOUNDARIES.md)."""

    rrr_before: float | None = None
    rrr_after: float | None = None
    runs: int | None = None
    legal_balls: int | None = None
    wickets: int | None = None
    run_rate_before: float | None = None
    run_rate_after: float | None = None
    players_involved: list[str] = []


class TurningPointCandidate(BaseModel):
    """One deterministic turning-point candidate. `kind` is one of: "major_wicket",
    "wicket_cluster", "collapse", "exceptional_over", "acceleration",
    "slowdown", "partnership_break", "required_rate_spike", "high_impact_partnership".
    Candidates are proposed and evidenced here; ranking/explanation in prose is a
    later (Phase 9) AI concern -- the LLM never invents a candidate not in this list
    (docs/AI_BOUNDARIES.md)."""

    match_id: str
    innings_number: int
    kind: str
    start_over: int
    end_over: int
    evidence: TurningPointEvidence
    description: str
    """A single deterministic, template-generated sentence stating the measured facts
    (e.g. "Required run rate rose from 8.2 to 14.5 across overs 15-17") -- not a
    subjective narrative."""


class InningsSummary(BaseModel):
    """Compact per-innings summary -- the shape `MatchIntelligence` actually embeds
    (not the full delivery/over reconstruction)."""

    innings_number: int
    batting_team_id: str | None
    batting_team: str
    bowling_team_id: str | None
    bowling_team: str
    is_super_over: bool
    runs: int
    wickets: int
    legal_balls_bowled: int
    overs_display: str
    target_runs: int | None
    target_legal_balls: int | None
    is_chase: bool
    chase_successful: bool | None
    powerplay_runs: int
    middle_runs: int
    death_runs: int
    top_scorer: PlayerInningsBatting | None
    top_bowler: PlayerInningsBowling | None


class VisualizationRecommendation(BaseModel):
    """One suggested chart for this match -- see `visualization.recommender`. Kept
    here (not just in the visualization package) so `MatchIntelligence` is directly
    useful to a caller that wants "what should I chart" without a second round trip."""

    spec_type: str
    title: str
    reason: str


class MatchIntelligence(BaseModel):
    """The top-level Phase 8 evidence object for one match -- composes (does not
    duplicate) match metadata, innings summaries, partnerships, collapses, swings,
    chase pressure, and turning-point candidates. This is the factual evidence object
    Phase 7's `inspect_match` tool (and, later, Phase 9 investigation) consumes."""

    match_id: str
    season_raw: str
    start_date: str
    venue_id: str
    venue_display_name: str | None
    teams: list[str]
    toss_winner: str | None
    toss_decision: str | None
    winner: str | None
    """Raw `Match.winner` -- null for a regulation tie, REGARDLESS of whether a Super
    Over later resolved it (Cricsheet keeps that resolution in `eliminator_winner`
    instead). Callers that want "who actually ended up ahead" (e.g. Phase 9's loss
    analysis) must combine this with `eliminator_winner` -- see
    `investigation.rankings.effective_winner`, which applies the same "a
    Super-Over-resolved tie counts as a win for eliminator_winner" policy Phase 3
    established for team win/loss records (`docs/ANALYTICS_SPEC.md` "Phase 3: team
    match-result policy") rather than leaving this ambiguous per caller."""
    eliminator_winner: str | None
    win_by_runs: float | None
    win_by_wickets: float | None
    result_special: str | None
    dls_applied: bool

    innings: list[InningsSummary]
    over_states: list[OverState]
    partnerships: list[Partnership]
    collapses: list[CollapseEvent]
    swings: list[SwingEvent]
    chase_pressure: list[ChasePressurePoint]
    turning_points: list[TurningPointCandidate]
    visualization_recommendations: list[VisualizationRecommendation]
