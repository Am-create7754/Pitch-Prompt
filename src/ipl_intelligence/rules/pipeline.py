"""Orchestrates the Phase 2 rules pipeline:

read Phase 1 canonical Parquet -> apply centralized delivery/dismissal rules ->
validate invariants -> write new enriched Parquet files -> add them as tables to the
existing DuckDB database -> produce a dataset-wide audit report.

This is the one documented, repeatable command for (re)building the rules-enriched
layer (see README.md and `python -m ipl_intelligence.rules`). It never touches the
Phase 1 canonical Parquet files or Phase 1's tables inside `ipl.duckdb` — see
docs/DECISIONS.md "Phase 2 derived-data strategy".
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import duckdb
import pandas as pd

from ipl_intelligence.rules.innings_state import build_innings_state, enrich_deliveries, enrich_dismissals
from ipl_intelligence.rules.validate import RuleValidationReport, validate_rules_dataset

ENRICHED_TABLE_NAMES = ("deliveries_enriched", "dismissals_enriched", "innings_state")


class RulesPipelineError(RuntimeError):
    """Raised when the rules pipeline cannot produce a trustworthy enriched dataset:
    required Phase 1 Parquet files are missing, or fatal validation issues are found.
    Never writes partial/unvalidated output when this is raised."""


@dataclass
class RulesAuditProfile:
    total_deliveries: int
    legal_deliveries: int
    illegal_deliveries: int
    wide_deliveries: int
    noball_deliveries: int
    bye_deliveries: int
    legbye_deliveries: int
    penalty_deliveries: int
    compound_extras_deliveries: int
    wicket_events: int
    team_wickets: int
    bowler_wickets: int
    dismissal_kind_counts: dict[str, int]
    unrecognized_dismissal_kinds: list[str]
    super_over_deliveries: int
    innings_count: int
    fatal_issue_count: int
    warning_count: int


@dataclass
class RulesPipelineResult:
    profile: RulesAuditProfile
    validation_report: RuleValidationReport
    parquet_paths: dict[str, Path]


def _require_parquet(processed_dir: Path, name: str) -> pd.DataFrame:
    path = processed_dir / f"{name}.parquet"
    if not path.exists():
        raise RulesPipelineError(
            f"Required Phase 1 dataset {path} not found. Run "
            "`python -m ipl_intelligence.ingestion` first to build the canonical dataset."
        )
    return pd.read_parquet(path)


def run_rules_pipeline(processed_dir: Path, db_filename: str = "ipl.duckdb") -> RulesPipelineResult:
    matches = _require_parquet(processed_dir, "matches")
    innings = _require_parquet(processed_dir, "innings")
    deliveries = _require_parquet(processed_dir, "deliveries")
    dismissals = _require_parquet(processed_dir, "dismissals")

    dismissals_enriched = enrich_dismissals(dismissals)
    deliveries_enriched = enrich_deliveries(deliveries, dismissals_enriched, innings)
    innings_state = build_innings_state(deliveries_enriched, innings)

    validation_report = validate_rules_dataset(deliveries_enriched, dismissals_enriched, innings_state, innings)
    if not validation_report.is_valid:
        issues = "\n  - ".join(f"[{i.check}] {i.message}" for i in validation_report.fatal_issues)
        raise RulesPipelineError(
            f"{len(validation_report.fatal_issues)} fatal rule-invariant issue(s) found; "
            f"refusing to write output:\n  - {issues}"
        )

    parquet_paths = {
        "deliveries_enriched": processed_dir / "deliveries_enriched.parquet",
        "dismissals_enriched": processed_dir / "dismissals_enriched.parquet",
        "innings_state": processed_dir / "innings_state.parquet",
    }
    deliveries_enriched.to_parquet(parquet_paths["deliveries_enriched"], index=False)
    dismissals_enriched.to_parquet(parquet_paths["dismissals_enriched"], index=False)
    innings_state.to_parquet(parquet_paths["innings_state"], index=False)

    _update_duckdb(processed_dir / db_filename, parquet_paths)

    profile = _build_audit_profile(deliveries_enriched, dismissals_enriched, innings, validation_report)

    return RulesPipelineResult(profile=profile, validation_report=validation_report, parquet_paths=parquet_paths)


def _update_duckdb(db_path: Path, parquet_paths: dict[str, Path]) -> None:
    """Add/replace ONLY the Phase 2 enriched tables in the existing DuckDB database.
    Never drops the database file and never touches Phase 1's tables -- Phase 1's
    canonical datasets must remain recoverable and unchanged."""
    if not db_path.exists():
        raise RulesPipelineError(
            f"{db_path} not found. Run `python -m ipl_intelligence.ingestion` first "
            "so the Phase 1 canonical DuckDB database exists."
        )
    connection = duckdb.connect(str(db_path))
    try:
        for table_name, parquet_path in parquet_paths.items():
            connection.execute(
                f"CREATE OR REPLACE TABLE {table_name} AS SELECT * FROM read_parquet(?)",  # noqa: S608 - table_name from our fixed internal dict, not external input
                [str(parquet_path)],
            )
    finally:
        connection.close()


def _build_audit_profile(
    deliveries_enriched: pd.DataFrame,
    dismissals_enriched: pd.DataFrame,
    innings: pd.DataFrame,
    validation_report: RuleValidationReport,
) -> RulesAuditProfile:
    total = len(deliveries_enriched)
    legal = int(deliveries_enriched["is_legal_delivery"].sum())

    extras_present = {
        "wide": deliveries_enriched["wides"].notna() & (deliveries_enriched["wides"] != 0),
        "noball": deliveries_enriched["noballs"].notna() & (deliveries_enriched["noballs"] != 0),
        "bye": deliveries_enriched["byes"].notna() & (deliveries_enriched["byes"] != 0),
        "legbye": deliveries_enriched["legbyes"].notna() & (deliveries_enriched["legbyes"] != 0),
        "penalty": deliveries_enriched["penalty"].notna() & (deliveries_enriched["penalty"] != 0),
    }
    compound_count = int(pd.concat(extras_present.values(), axis=1).sum(axis=1).gt(1).sum())

    dismissal_kind_counts = dismissals_enriched["kind"].value_counts().to_dict()
    unrecognized = sorted(dismissals_enriched.loc[~dismissals_enriched["is_recognized_kind"], "kind"].unique())

    return RulesAuditProfile(
        total_deliveries=total,
        legal_deliveries=legal,
        illegal_deliveries=total - legal,
        wide_deliveries=int(extras_present["wide"].sum()),
        noball_deliveries=int(extras_present["noball"].sum()),
        bye_deliveries=int(extras_present["bye"].sum()),
        legbye_deliveries=int(extras_present["legbye"].sum()),
        penalty_deliveries=int(extras_present["penalty"].sum()),
        compound_extras_deliveries=compound_count,
        wicket_events=len(dismissals_enriched),
        team_wickets=int(dismissals_enriched["is_team_wicket"].sum()),
        bowler_wickets=int(dismissals_enriched["is_bowler_wicket"].sum()),
        dismissal_kind_counts=dismissal_kind_counts,
        unrecognized_dismissal_kinds=unrecognized,
        super_over_deliveries=int(deliveries_enriched["is_super_over"].sum()),
        innings_count=int(innings.shape[0]),
        fatal_issue_count=len(validation_report.fatal_issues),
        warning_count=len(validation_report.warnings),
    )


def format_audit_summary(profile: RulesAuditProfile) -> str:
    lines = [
        "IPL Intelligence Engine — Phase 2 rules audit",
        "=" * 46,
        f"Total delivery events:      {profile.total_deliveries}",
        f"Legal deliveries:           {profile.legal_deliveries}",
        f"Illegal deliveries:         {profile.illegal_deliveries}",
        f"  Wide deliveries:          {profile.wide_deliveries}",
        f"  No-ball deliveries:       {profile.noball_deliveries}",
        f"Bye deliveries:              {profile.bye_deliveries}",
        f"Leg-bye deliveries:          {profile.legbye_deliveries}",
        f"Penalty deliveries:          {profile.penalty_deliveries}",
        f"Compound-extras deliveries:  {profile.compound_extras_deliveries}",
        f"Wicket events:               {profile.wicket_events}",
        f"Team wickets:                {profile.team_wickets}",
        f"Bowler-credited wickets:     {profile.bowler_wickets}",
        f"Dismissal kinds discovered:  {profile.dismissal_kind_counts}",
        f"Unrecognized dismissal kinds:{profile.unrecognized_dismissal_kinds or ' none'}",
        f"Super Over deliveries:       {profile.super_over_deliveries}",
        f"Innings:                     {profile.innings_count}",
        f"Validation fatal issues:     {profile.fatal_issue_count}",
        f"Validation warnings:         {profile.warning_count}",
    ]
    return "\n".join(lines)
