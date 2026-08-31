"""Vectorized enrichment: applies the centralized delivery/dismissal rules
(`rules.deliveries`, `rules.dismissals`) across the full canonical dataset and derives
per-delivery running state (legal-ball numbering, cumulative runs/wickets) and
per-innings summaries.

Built with pandas vectorized operations (groupby/cumsum/merge), never a Python
row-by-row loop over the ~295k-row deliveries table — see CLAUDE.md's working
conventions and this project's Phase 2 performance guidance.
"""

from __future__ import annotations

import pandas as pd

from ipl_intelligence.rules.deliveries import (
    bowler_runs_conceded,
    counts_as_batter_ball,
    is_legal_delivery,
)
from ipl_intelligence.rules.dismissals import (
    BOWLER_CREDITED_KINDS,
    NON_TEAM_WICKET_KINDS,
    RECOGNIZED_DISMISSAL_KINDS,
)
from ipl_intelligence.rules.overs import legal_balls_to_cricket_notation, legal_balls_to_numeric_overs

INNINGS_KEY = ["match_id", "innings_number"]


def enrich_dismissals(dismissals: pd.DataFrame) -> pd.DataFrame:
    """Add the centralized bowler-credit / team-wicket classification to every
    dismissal row, without altering any existing column (CLAUDE.md: derived fields are
    additive, raw fields are never destructively mutated)."""
    df = dismissals.copy()
    df["is_bowler_wicket"] = df["kind"].isin(BOWLER_CREDITED_KINDS)
    df["is_team_wicket"] = ~df["kind"].isin(NON_TEAM_WICKET_KINDS)
    df["is_recognized_kind"] = df["kind"].isin(RECOGNIZED_DISMISSAL_KINDS)
    return df


def enrich_deliveries(
    deliveries: pd.DataFrame, dismissals_enriched: pd.DataFrame, innings: pd.DataFrame
) -> pd.DataFrame:
    """Add per-delivery rule derivations and running innings state.

    Requires `deliveries` sorted (or sortable) by (match_id, innings_number,
    delivery_index) — Phase 1's `delivery_index` is exactly the stable, contiguous,
    0-based ordering this needs (docs/DATA_MODEL.md).
    """
    df = deliveries.sort_values(["match_id", "innings_number", "delivery_index"]).reset_index(drop=True)

    df["is_legal_delivery"] = is_legal_delivery(df["wides"], df["noballs"])
    df["counts_as_batter_ball"] = counts_as_batter_ball(df["wides"])
    df["bowler_runs_conceded"] = bowler_runs_conceded(df["batter_runs"], df["wides"], df["noballs"]).astype(int)

    wicket_agg = (
        dismissals_enriched.groupby("delivery_id")
        .agg(
            team_wickets_this_delivery=("is_team_wicket", "sum"),
            bowler_wickets_this_delivery=("is_bowler_wicket", "sum"),
        )
        .reset_index()
    )
    df = df.merge(wicket_agg, on="delivery_id", how="left")
    df["team_wickets_this_delivery"] = df["team_wickets_this_delivery"].fillna(0).astype(int)
    df["bowler_wickets_this_delivery"] = df["bowler_wickets_this_delivery"].fillna(0).astype(int)

    legal_cumsum = df.groupby(INNINGS_KEY)["is_legal_delivery"].cumsum()
    df["legal_balls_bowled_before"] = (legal_cumsum - df["is_legal_delivery"].astype(int)).astype(int)
    df["legal_ball_number"] = legal_cumsum.where(df["is_legal_delivery"]).astype("Int64")

    df["innings_runs_after_delivery"] = df.groupby(INNINGS_KEY)["total_runs"].cumsum()
    df["innings_wickets_after_delivery"] = df.groupby(INNINGS_KEY)["team_wickets_this_delivery"].cumsum()

    df = df.merge(innings[["match_id", "innings_number", "is_super_over"]], on=INNINGS_KEY, how="left")

    return df


def build_innings_state(deliveries_enriched: pd.DataFrame, innings: pd.DataFrame) -> pd.DataFrame:
    """Per-innings summary derived purely from `deliveries_enriched`, then cross-joined
    against Phase 1's own `innings` totals for the "innings total validation" checks
    (docs/ANALYTICS_SPEC.md "Phase 2: innings total validation").

    NOTE: Phase 1's `Innings.total_wickets` counts every dismissal-shaped row
    (including "retired hurt"), because Phase 1 deliberately deferred all
    cricket-statistics judgment to Phase 2 (docs/DATA_MODEL.md). This module's
    `rules_team_wickets` is the statistically correct figure (excludes retired hurt) —
    the two are EXPECTED to differ by exactly the retired-hurt count in that innings,
    which `rules.validate` checks for explicitly rather than treating as an error.
    """
    summary = (
        deliveries_enriched.groupby(INNINGS_KEY)
        .agg(
            legal_balls_bowled=("is_legal_delivery", "sum"),
            rules_total_runs=("total_runs", "sum"),
            rules_team_wickets=("team_wickets_this_delivery", "sum"),
            rules_bowler_wickets=("bowler_wickets_this_delivery", "sum"),
            rules_delivery_count=("delivery_id", "count"),
        )
        .reset_index()
    )
    summary["legal_balls_bowled"] = summary["legal_balls_bowled"].astype(int)
    summary["overs_display"] = summary["legal_balls_bowled"].apply(legal_balls_to_cricket_notation)
    summary["overs_numeric"] = summary["legal_balls_bowled"].apply(legal_balls_to_numeric_overs)

    merged = summary.merge(
        innings[
            [
                "match_id",
                "innings_number",
                "batting_team",
                "is_super_over",
                "total_runs",
                "total_wickets",
                "delivery_count",
                "target_runs",
                "target_overs",
            ]
        ],
        on=INNINGS_KEY,
        how="left",
        suffixes=("", "_phase1"),
    )
    return merged
