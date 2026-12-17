"""The condition registry -- the single source of truth for what Universal Search can
express (brief section 5). Neither the deterministic parser nor the AI-assisted parser
may reference a field not listed here; `validator.validate_query` rejects anything
else with `SearchWarningCode.UNSUPPORTED_CONDITION` rather than letting it reach the
executor.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ipl_intelligence.search.model import ComparisonOp, SearchTarget

_ALL_NUMERIC_OPS = frozenset({ComparisonOp.EQ, ComparisonOp.NE, ComparisonOp.GT, ComparisonOp.GTE, ComparisonOp.LT, ComparisonOp.LTE, ComparisonOp.BETWEEN})
_EQ_ONLY = frozenset({ComparisonOp.EQ, ComparisonOp.NE, ComparisonOp.IN})


@dataclass(frozen=True)
class ConditionDef:
    name: str
    targets: frozenset[SearchTarget]
    value_type: str
    """"int" | "float" | "str\""""
    operators: frozenset[ComparisonOp]
    description: str
    aliases: tuple[str, ...] = ()
    requires_role: str | None = None
    """"batting" | "bowling" -- `None` means the condition applies regardless of
    `CricketQuery.role` (or the target has no role concept, e.g. PARTNERSHIP)."""
    supports_checkpoint: bool = False
    requires_checkpoint: bool = False
    """True when the field only has a meaning AT a point in time (e.g. runs_required)."""


_DEFS: list[ConditionDef] = [
    # --- MATCH / INNINGS / TEAM_INNINGS -------------------------------------------
    ConditionDef(
        "target_runs", frozenset({SearchTarget.MATCH, SearchTarget.INNINGS, SearchTarget.TEAM_INNINGS}), "int", _ALL_NUMERIC_OPS,
        "The chase target (innings 2's target_runs) for a match/innings.", aliases=("target", "chase_target"),
    ),
    ConditionDef(
        "runs", frozenset({SearchTarget.MATCH, SearchTarget.INNINGS, SearchTarget.TEAM_INNINGS, SearchTarget.PLAYER_INNINGS, SearchTarget.BATTER, SearchTarget.MATCHUP, SearchTarget.PARTNERSHIP}),
        "int", _ALL_NUMERIC_OPS, "Runs scored (a team innings total -- for a MATCH search, either innings, or the `team`'s innings "
        "when a team is given -- a batter's innings, a career total, a matchup, or a partnership).",
        requires_role=None, supports_checkpoint=True,
    ),
    ConditionDef(
        "wickets", frozenset({SearchTarget.MATCH, SearchTarget.INNINGS, SearchTarget.TEAM_INNINGS, SearchTarget.PLAYER_INNINGS, SearchTarget.BOWLER}),
        "int", _ALL_NUMERIC_OPS, "Wickets lost (innings/match) or taken (a bowler's spell or career).", supports_checkpoint=True,
    ),
    ConditionDef(
        "result", frozenset({SearchTarget.MATCH, SearchTarget.INNINGS, SearchTarget.TEAM_INNINGS}), "str", _EQ_ONLY,
        "\"win\" | \"loss\" | \"tie\" for the team named in the `team` filter (requires `team`).",
    ),
    ConditionDef(
        "chase_successful", frozenset({SearchTarget.MATCH, SearchTarget.INNINGS}), "bool", _EQ_ONLY,
        "Whether the chasing (2nd) innings reached its target -- true is \"a successful chase\", independent of "
        "which team was chasing (use `team`/`result` instead if a specific team's outcome matters).",
        aliases=("successful_chase", "chase_success"),
    ),
    ConditionDef(
        "required_run_rate", frozenset({SearchTarget.MATCH, SearchTarget.INNINGS}), "float", _ALL_NUMERIC_OPS,
        "Required run rate during a chase. Without a checkpoint: whether it EVER reached this value during the innings "
        "(\"required rate crossed 12\"). With a checkpoint (`at_over`): the value at that specific over.",
        aliases=("rrr",), supports_checkpoint=True,
    ),
    ConditionDef(
        "runs_required", frozenset({SearchTarget.MATCH, SearchTarget.INNINGS}), "int", _ALL_NUMERIC_OPS,
        "Runs still required during a chase at a checkpoint (`after_over`/`at_over` -- e.g. \"needed 50+ after over 15\"). "
        "Requires a checkpoint.",
        supports_checkpoint=True, requires_checkpoint=True,
    ),
    ConditionDef(
        "overs_display", frozenset(), "str", frozenset(), "reserved",
    ),
    # --- PLAYER_INNINGS (batting) ---------------------------------------------------
    ConditionDef(
        "balls_faced", frozenset({SearchTarget.PLAYER_INNINGS, SearchTarget.BATTER}), "int", _ALL_NUMERIC_OPS,
        "Balls faced by a batter, in one innings or career/phase-scoped total.", requires_role="batting",
    ),
    ConditionDef(
        "strike_rate", frozenset({SearchTarget.PLAYER_INNINGS, SearchTarget.BATTER, SearchTarget.MATCHUP}), "float", _ALL_NUMERIC_OPS,
        "Batting strike rate, in one innings, career/phase-scoped, or a matchup.", requires_role="batting", supports_checkpoint=True,
    ),
    # --- PLAYER_INNINGS / BOWLER (bowling) -------------------------------------------
    ConditionDef(
        "economy", frozenset({SearchTarget.PLAYER_INNINGS, SearchTarget.BOWLER}), "float", _ALL_NUMERIC_OPS,
        "Bowling economy rate, in one spell or career/phase-scoped.", requires_role="bowling",
    ),
    ConditionDef(
        "legal_balls", frozenset({SearchTarget.PLAYER_INNINGS, SearchTarget.BOWLER, SearchTarget.PARTNERSHIP}), "int", _ALL_NUMERIC_OPS,
        "Legal balls bowled (a spell or career/phase-scoped), or a partnership's duration in legal balls.", requires_role="bowling",
    ),
    ConditionDef(
        "runs_conceded", frozenset({SearchTarget.PLAYER_INNINGS, SearchTarget.BOWLER}), "int", _ALL_NUMERIC_OPS,
        "Runs conceded, in one spell or career/phase-scoped.", requires_role="bowling",
    ),
    ConditionDef(
        "average", frozenset({SearchTarget.BATTER, SearchTarget.BOWLER}), "float", _ALL_NUMERIC_OPS,
        "Career/phase-scoped batting or bowling average.",
    ),
    ConditionDef(
        "fours", frozenset({SearchTarget.PLAYER_INNINGS, SearchTarget.BATTER, SearchTarget.MATCHUP}), "int", _ALL_NUMERIC_OPS,
        "Fours hit (one innings, career/phase-scoped, or in a matchup).", requires_role="batting",
    ),
    ConditionDef(
        "sixes", frozenset({SearchTarget.PLAYER_INNINGS, SearchTarget.BATTER, SearchTarget.MATCHUP}), "int", _ALL_NUMERIC_OPS,
        "Sixes hit (one innings, career/phase-scoped, or in a matchup).", requires_role="batting",
    ),
    ConditionDef(
        "hundreds", frozenset({SearchTarget.BATTER}), "int", _ALL_NUMERIC_OPS, "Career/phase-scoped count of 100+ scores.",
    ),
    ConditionDef(
        "fifties", frozenset({SearchTarget.BATTER}), "int", _ALL_NUMERIC_OPS, "Career/phase-scoped count of 50-99 scores.",
    ),
    ConditionDef(
        "innings", frozenset({SearchTarget.BATTER}), "int", _ALL_NUMERIC_OPS, "Innings batted (a sample-size filter).",
    ),
    ConditionDef(
        "matches", frozenset({SearchTarget.BATTER, SearchTarget.BOWLER, SearchTarget.MATCHUP}), "int", _ALL_NUMERIC_OPS,
        "Matches played (a sample-size filter).",
    ),
    # --- MATCHUP -----------------------------------------------------------------------
    ConditionDef(
        "dismissals", frozenset({SearchTarget.MATCHUP}), "int", _ALL_NUMERIC_OPS,
        "Times a bowler dismissed a batter (or vice versa) in a batter-vs-bowler matchup.",
    ),
    ConditionDef(
        "balls", frozenset({SearchTarget.MATCHUP}), "int", _ALL_NUMERIC_OPS, "Balls faced in a batter-vs-bowler matchup.",
    ),
]

CONDITION_REGISTRY: dict[str, ConditionDef] = {d.name: d for d in _DEFS if d.targets}
"""Canonical name -> definition. `overs_display` above is intentionally excluded
(empty `targets` -- reserved, not a real supported condition yet)."""

_ALIAS_TO_NAME: dict[str, str] = {alias: d.name for d in _DEFS for alias in d.aliases}


def resolve_field_name(raw: str) -> str | None:
    """Case-insensitive lookup by canonical name or alias -- `None` if unknown."""
    key = raw.strip().lower()
    if key in CONDITION_REGISTRY:
        return key
    return _ALIAS_TO_NAME.get(key)


def describe_capabilities() -> dict:
    """The `/api/search/capabilities` payload (brief section 24) -- lets the frontend
    discover supported targets/conditions/operators without hardcoding them."""
    return {
        "targets": [t.value for t in SearchTarget],
        "conditions": [
            {
                "name": d.name, "targets": sorted(t.value for t in d.targets), "value_type": d.value_type,
                "operators": sorted(op.value for op in d.operators), "description": d.description,
                "aliases": list(d.aliases), "requires_role": d.requires_role, "supports_checkpoint": d.supports_checkpoint,
                "requires_checkpoint": d.requires_checkpoint,
            }
            for d in CONDITION_REGISTRY.values()
        ],
    }
