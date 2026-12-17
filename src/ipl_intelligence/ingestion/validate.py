"""Validation checks over the canonical dataset produced by ingestion.

Distinguishes fatal failures (the dataset must not be treated as usable / written out
as-is) from warnings (data-quality observations worth surfacing but not blocking).
Nothing here silently discards a suspicious record — every check either raises the
dataset's overall validity to "invalid" or surfaces a warning in the report; it never
drops rows on the caller's behalf.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from ipl_intelligence.models import Delivery, Dismissal, Innings, Match

KNOWN_TOSS_DECISIONS = {"bat", "field"}
KNOWN_DISMISSAL_KINDS = {
    "bowled",
    "caught",
    "caught and bowled",
    "lbw",
    "run out",
    "stumped",
    "hit wicket",
    "retired hurt",
    "retired out",
    "obstructing the field",
    # Phase 18: observed in Cricsheet's international Tests / ODIs / T20Is.
    "retired not out",
    "timed out",
    "handled the ball",
    "hit the ball twice",
}
"""Dismissal kinds actually observed in the real Cricsheet IPL dataset during Phase 1
inspection (docs/DATA_MODEL.md). Cricsheet's format spec allows others (e.g. "timed
out") that simply never occurred in this pull — an unrecognized kind is a WARNING, not
a fatal error, since a future data refresh may legitimately introduce one."""


@dataclass(frozen=True)
class ValidationIssue:
    severity: str  # "fatal" | "warning"
    check: str
    message: str


@dataclass
class ValidationReport:
    issues: list[ValidationIssue] = field(default_factory=list)

    @property
    def fatal_issues(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity == "fatal"]

    @property
    def warnings(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity == "warning"]

    @property
    def is_valid(self) -> bool:
        return not self.fatal_issues

    def add_fatal(self, check: str, message: str) -> None:
        self.issues.append(ValidationIssue("fatal", check, message))

    def add_warning(self, check: str, message: str) -> None:
        self.issues.append(ValidationIssue("warning", check, message))


def validate_dataset(
    matches: list[Match],
    innings: list[Innings],
    deliveries: list[Delivery],
    dismissals: list[Dismissal],
) -> ValidationReport:
    report = ValidationReport()

    _validate_matches(matches, report)
    match_ids = {m.match_id for m in matches}

    _validate_innings(innings, match_ids, report)
    innings_keys = {(i.match_id, i.innings_number) for i in innings}

    delivery_ids_by_key = _validate_deliveries(deliveries, innings_keys, report)
    _validate_dismissals(dismissals, delivery_ids_by_key, report)
    _validate_innings_totals(innings, deliveries, report)

    return report


def _validate_matches(matches: list[Match], report: ValidationReport) -> None:
    seen_ids = Counter(m.match_id for m in matches)
    for match_id, count in seen_ids.items():
        if count > 1:
            report.add_fatal("unique_match_ids", f"match_id {match_id!r} appears {count} times")

    for m in matches:
        if m.toss_decision not in KNOWN_TOSS_DECISIONS:
            report.add_warning(
                "known_toss_decision",
                f"{m.match_id}: unexpected toss_decision {m.toss_decision!r}",
            )
        if not m.teams[0] or not m.teams[1] or m.teams[0] == m.teams[1]:
            report.add_fatal("valid_team_pair", f"{m.match_id}: invalid teams {m.teams!r}")
        if m.toss_winner not in m.teams:
            report.add_fatal(
                "toss_winner_in_teams",
                f"{m.match_id}: toss_winner {m.toss_winner!r} not in teams {m.teams!r}",
            )
        if m.winner is not None and m.winner not in m.teams:
            report.add_fatal(
                "winner_in_teams", f"{m.match_id}: winner {m.winner!r} not in teams {m.teams!r}"
            )


def _validate_innings(
    innings: list[Innings], match_ids: set[str], report: ValidationReport
) -> None:
    for inn in innings:
        if inn.match_id not in match_ids:
            report.add_fatal(
                "innings_match_fk",
                f"innings ({inn.match_id}, {inn.innings_number}) references unknown match",
            )
        if inn.innings_number < 1:
            report.add_fatal(
                "valid_innings_number",
                f"{inn.match_id}: innings_number {inn.innings_number} must be >= 1",
            )
        if inn.total_runs < 0:
            report.add_fatal(
                "non_negative_totals", f"{inn.match_id} innings {inn.innings_number}: negative total_runs"
            )

    by_match: dict[str, list[int]] = {}
    for inn in innings:
        by_match.setdefault(inn.match_id, []).append(inn.innings_number)
    for match_id, numbers in by_match.items():
        expected = list(range(1, len(numbers) + 1))
        if sorted(numbers) != expected:
            report.add_fatal(
                "sequential_innings_numbers",
                f"{match_id}: innings_number sequence {sorted(numbers)} is not sequential from 1",
            )


def _validate_deliveries(
    deliveries: list[Delivery],
    innings_keys: set[tuple[str, int]],
    report: ValidationReport,
) -> dict[tuple[str, int, str], Delivery]:
    delivery_ids_by_key: dict[tuple[str, int, str], Delivery] = {}
    seen_delivery_ids: Counter[str] = Counter()
    index_by_innings: dict[tuple[str, int], list[int]] = {}
    over_by_innings: dict[tuple[str, int], list[int]] = {}

    for d in deliveries:
        key = (d.match_id, d.innings_number)
        if key not in innings_keys:
            report.add_fatal(
                "delivery_innings_fk",
                f"delivery {d.delivery_id} references unknown innings {key}",
            )

        seen_delivery_ids[d.delivery_id] += 1
        delivery_ids_by_key[(d.match_id, d.innings_number, d.delivery_id)] = d

        if not d.batter or not d.bowler or not d.non_striker:
            report.add_fatal(
                "non_empty_player_names",
                f"delivery {d.delivery_id}: missing batter/bowler/non_striker name",
            )

        for field_name, value in (
            ("batter_runs", d.batter_runs),
            ("extras_total", d.extras_total),
            ("total_runs", d.total_runs),
            ("wides", d.wides),
            ("noballs", d.noballs),
            ("byes", d.byes),
            ("legbyes", d.legbyes),
            ("penalty", d.penalty),
        ):
            if value is not None and value < 0:
                report.add_fatal(
                    "non_negative_runs",
                    f"delivery {d.delivery_id}: {field_name} = {value} is negative",
                )

        if d.batter_runs + d.extras_total != d.total_runs:
            report.add_fatal(
                "runs_arithmetic_consistency",
                f"delivery {d.delivery_id}: batter_runs + extras_total "
                f"({d.batter_runs} + {d.extras_total}) != total_runs ({d.total_runs})",
            )

        index_by_innings.setdefault(key, []).append(d.delivery_index)
        over_by_innings.setdefault(key, []).append(d.over_number)

    for delivery_id, count in seen_delivery_ids.items():
        if count > 1:
            report.add_fatal(
                "unique_delivery_ids", f"delivery_id {delivery_id!r} appears {count} times"
            )

    for key, indices in index_by_innings.items():
        if sorted(indices) != list(range(len(indices))):
            report.add_fatal(
                "sequential_delivery_index",
                f"{key}: delivery_index values are not a contiguous 0..n-1 sequence",
            )

    for key, overs in over_by_innings.items():
        if overs != sorted(overs):
            report.add_fatal(
                "non_decreasing_over_number",
                f"{key}: over_number sequence is not non-decreasing across deliveries",
            )

    return delivery_ids_by_key


def _validate_dismissals(
    dismissals: list[Dismissal],
    delivery_ids_by_key: dict[tuple[str, int, str], Delivery],
    report: ValidationReport,
) -> None:
    for dis in dismissals:
        key = (dis.match_id, dis.innings_number, dis.delivery_id)
        if key not in delivery_ids_by_key:
            report.add_fatal(
                "dismissal_delivery_fk",
                f"dismissal on {dis.delivery_id} references unknown delivery {key}",
            )
        if not dis.player_out:
            report.add_fatal(
                "non_empty_player_out", f"dismissal on {dis.delivery_id}: empty player_out"
            )
        if dis.kind not in KNOWN_DISMISSAL_KINDS:
            report.add_warning(
                "known_dismissal_kind",
                f"dismissal on {dis.delivery_id}: unrecognized kind {dis.kind!r}",
            )


def _validate_innings_totals(
    innings: list[Innings], deliveries: list[Delivery], report: ValidationReport
) -> None:
    runs_by_innings: dict[tuple[str, int], int] = {}
    for d in deliveries:
        key = (d.match_id, d.innings_number)
        runs_by_innings[key] = runs_by_innings.get(key, 0) + d.total_runs

    for inn in innings:
        key = (inn.match_id, inn.innings_number)
        derived_total = runs_by_innings.get(key, 0)
        if derived_total != inn.total_runs:
            report.add_fatal(
                "innings_total_runs_consistency",
                f"{key}: innings.total_runs ({inn.total_runs}) != sum of delivery "
                f"total_runs ({derived_total})",
            )
