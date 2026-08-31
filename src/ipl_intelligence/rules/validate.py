"""Invariant checks over the Phase 2 rules-enriched dataset.

Mirrors `ipl_intelligence.ingestion.validate`'s fatal-vs-warning report shape for
consistency, but is intentionally self-contained (the `rules` module does not import
from `ingestion` — the architecture's dependency direction is ingestion -> rules, not
the reverse; see docs/ARCHITECTURE.md). Every check below is a vectorized pandas
boolean-mask operation, not a per-row Python loop.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

RETIRED_HURT_KIND = "retired hurt"


@dataclass(frozen=True)
class RuleValidationIssue:
    severity: str  # "fatal" | "warning"
    check: str
    message: str


@dataclass
class RuleValidationReport:
    issues: list[RuleValidationIssue] = field(default_factory=list)

    @property
    def fatal_issues(self) -> list[RuleValidationIssue]:
        return [i for i in self.issues if i.severity == "fatal"]

    @property
    def warnings(self) -> list[RuleValidationIssue]:
        return [i for i in self.issues if i.severity == "warning"]

    @property
    def is_valid(self) -> bool:
        return not self.fatal_issues

    def add_fatal(self, check: str, message: str) -> None:
        self.issues.append(RuleValidationIssue("fatal", check, message))

    def add_warning(self, check: str, message: str) -> None:
        self.issues.append(RuleValidationIssue("warning", check, message))


def validate_rules_dataset(
    deliveries_enriched: pd.DataFrame,
    dismissals_enriched: pd.DataFrame,
    innings_state: pd.DataFrame,
    innings: pd.DataFrame | None = None,
) -> RuleValidationReport:
    report = RuleValidationReport()

    _validate_deliveries(deliveries_enriched, report)
    _validate_dismissals(deliveries_enriched, dismissals_enriched, report)
    _validate_innings_state(innings_state, report)
    if innings is not None:
        _validate_miscounted_overs(deliveries_enriched, innings, report)

    return report


def _validate_deliveries(df: pd.DataFrame, report: RuleValidationReport) -> None:
    if df["delivery_id"].duplicated().any():
        n = int(df["delivery_id"].duplicated().sum())
        report.add_fatal("unique_delivery_id", f"{n} duplicate delivery_id value(s) in deliveries_enriched")

    wide_and_legal = df["wides"].notna() & (df["wides"] != 0) & df["is_legal_delivery"]
    if wide_and_legal.any():
        report.add_fatal("wide_cannot_be_legal", f"{int(wide_and_legal.sum())} wide delivery(ies) marked legal")

    noball_and_legal = df["noballs"].notna() & (df["noballs"] != 0) & df["is_legal_delivery"]
    if noball_and_legal.any():
        report.add_fatal(
            "noball_cannot_be_legal", f"{int(noball_and_legal.sum())} no-ball delivery(ies) marked legal"
        )

    if (df["bowler_runs_conceded"] < 0).any():
        n = int((df["bowler_runs_conceded"] < 0).sum())
        report.add_fatal("non_negative_bowler_runs", f"{n} delivery(ies) with negative bowler_runs_conceded")

    for key, label in (
        ("legal_balls_bowled_before", "legal_balls_bowled_before"),
        ("innings_runs_after_delivery", "innings_runs_after_delivery"),
        ("innings_wickets_after_delivery", "innings_wickets_after_delivery"),
    ):
        decreased = df.groupby(["match_id", "innings_number"])[key].apply(lambda s: (s.diff().dropna() < 0).any())
        offending = decreased[decreased].index.tolist()
        if offending:
            report.add_fatal(
                f"non_decreasing_{label}",
                f"{len(offending)} innings where {label} decreased at some point: {offending[:5]}",
            )


def _validate_dismissals(
    deliveries_enriched: pd.DataFrame, dismissals_enriched: pd.DataFrame, report: RuleValidationReport
) -> None:
    unrecognized = dismissals_enriched[~dismissals_enriched["is_recognized_kind"]]
    if len(unrecognized):
        kinds = sorted(unrecognized["kind"].unique())
        report.add_warning(
            "unrecognized_dismissal_kind",
            f"{len(unrecognized)} dismissal(s) with unrecognized kind(s) {kinds} -- "
            f"conservatively classified as team-wicket, not bowler-credited",
        )

    known_delivery_ids = set(deliveries_enriched["delivery_id"])
    orphaned = dismissals_enriched[~dismissals_enriched["delivery_id"].isin(known_delivery_ids)]
    if len(orphaned):
        report.add_fatal(
            "dismissal_references_valid_delivery",
            f"{len(orphaned)} dismissal(s) reference a delivery_id not present in deliveries_enriched",
        )

    wicketless_deliveries = deliveries_enriched.set_index("delivery_id")
    bowler_wickets = dismissals_enriched[dismissals_enriched["is_bowler_wicket"]]
    for delivery_id in bowler_wickets["delivery_id"]:
        if delivery_id in wicketless_deliveries.index and not wicketless_deliveries.loc[delivery_id, "is_wicket"]:
            report.add_fatal(
                "bowler_wicket_has_valid_wicket_event",
                f"delivery {delivery_id}: bowler-credited dismissal but delivery.is_wicket is False",
            )
            break  # one representative failure is enough to flag the class of bug


def _validate_innings_state(innings_state: pd.DataFrame, report: RuleValidationReport) -> None:
    runs_mismatch = innings_state["rules_total_runs"] != innings_state["total_runs"]
    if runs_mismatch.any():
        n = int(runs_mismatch.sum())
        report.add_fatal(
            "innings_runs_cross_check",
            f"{n} innings where rules-derived total runs != Phase 1 innings.total_runs",
        )

    count_mismatch = innings_state["rules_delivery_count"] != innings_state["delivery_count"]
    if count_mismatch.any():
        n = int(count_mismatch.sum())
        report.add_fatal(
            "innings_delivery_count_cross_check",
            f"{n} innings where rules-derived delivery count != Phase 1 innings.delivery_count",
        )

    # rules_team_wickets is EXPECTED to be <= Phase 1's total_wickets (which counts
    # every dismissal-shaped row, including "retired hurt"). Any other relationship
    # is a genuine problem -- see this module's docstring and innings_state.py's.
    impossible = innings_state["rules_team_wickets"] > innings_state["total_wickets"]
    if impossible.any():
        n = int(impossible.sum())
        report.add_fatal(
            "team_wickets_not_exceeding_phase1_dismissal_count",
            f"{n} innings where rules_team_wickets > Phase 1's raw dismissal-row count "
            f"(total_wickets) -- should be impossible",
        )


def _validate_miscounted_overs(
    deliveries_enriched: pd.DataFrame, innings: pd.DataFrame, report: RuleValidationReport
) -> None:
    """Cricsheet flags a small number of real innings with a `miscounted_overs`
    annotation: a specific over where match officials recorded a different real
    ball count than 6 (an umpiring error). Investigated during Phase 2 development:
    in 7 of the 8 real cases, the per-delivery log for that exact over still contains
    exactly 6 rows (all legal) -- the annotation's ball count is NOT reflected in the
    ball-by-ball data at all. In the remaining case, the delivery log's row count does
    match the annotation, but is fully explained by an ordinary wide (6 legal + 1
    illegal = 7 delivery rows), which is unremarkable and not evidence of a true
    legal-ball miscount. Given this, `legal_balls_bowled` is deliberately NOT
    "corrected" against this annotation (there is no reliable, faithful way to
    reconcile the two, and fabricating a missing delivery record is not an option) --
    this check exists purely to surface the affected innings as a documented,
    investigated limitation, every time, not to fail the build.
    """
    flagged = innings[innings["miscounted_overs"].notna()]
    if len(flagged):
        match_innings = list(zip(flagged["match_id"], flagged["innings_number"], strict=False))
        report.add_warning(
            "miscounted_overs_annotation_present",
            f"{len(match_innings)} innings carry a Cricsheet miscounted_overs annotation "
            f"{match_innings} -- legal_balls_bowled for the affected over(s) is derived "
            f"purely from the delivery log and may not match the annotation; see "
            f"rules.validate._validate_miscounted_overs and docs/ANALYTICS_SPEC.md "
            f"for the investigated rationale.",
        )
