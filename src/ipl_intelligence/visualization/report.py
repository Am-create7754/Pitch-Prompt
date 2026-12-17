"""The Phase 8 mini match report -- a lightweight development/demo artifact
(`outputs/matches/<match_id>/`), NOT the final frontend (this phase's explicit
scoping). Combines several interactive charts with concise deterministic match facts
into one static HTML file, plus the structured `MatchIntelligence` JSON and each
chart's `VisualizationSpec` JSON for programmatic inspection.
"""

from __future__ import annotations

import json
from pathlib import Path

import plotly.io as pio

from ipl_intelligence.investigation.models import InvestigationResult
from ipl_intelligence.match_intelligence.models import MatchIntelligence
from ipl_intelligence.visualization.builders import (
    build_chase_pressure_spec,
    build_over_by_over_runs_spec,
    build_partnerships_spec,
    build_score_progression_spec,
)
from ipl_intelligence.visualization.plotly_renderer import render
from ipl_intelligence.visualization.spec import VisualizationSpec
from ipl_intelligence.visualization.svg import build_innings_flow_svg

DEFAULT_OUTPUT_ROOT = Path("outputs/matches")


def _fact_rows(mi: MatchIntelligence) -> str:
    rows = [
        ("Teams", " vs ".join(mi.teams)),
        ("Venue", mi.venue_display_name or mi.venue_id),
        ("Date", mi.start_date),
        ("Season", mi.season_raw),
        ("Toss", f"{mi.toss_winner} ({mi.toss_decision})" if mi.toss_winner else "—"),
        ("Result", mi.result_special or (f"{mi.winner} won" if mi.winner else "—")),
        ("D/L applied", "Yes" if mi.dls_applied else "No"),
    ]
    for innings in mi.innings:
        rows.append(
            (f"Innings {innings.innings_number} ({innings.batting_team})", f"{innings.runs}/{innings.wickets} in {innings.overs_display} overs")
        )
    return "\n".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in rows)


def _turning_points_html(mi: MatchIntelligence) -> str:
    if not mi.turning_points:
        return "<p>No turning-point candidates detected under the default criteria.</p>"
    items = "".join(f"<li><strong>{tp.kind.replace('_', ' ')}</strong> (overs {tp.start_over}-{tp.end_over}): {tp.description}</li>" for tp in mi.turning_points)
    return f"<ul>{items}</ul>"


def _investigation_html(investigation: InvestigationResult) -> str:
    """The Phase 9 "Investigation" section -- conclusion, key findings (as evidence
    cards, each showing its strength and which evidence backs it), and any
    limitations. Purely a rendering of already-computed `InvestigationResult` fields
    -- no new evidence/finding is derived here (this phase's requirement 26/35)."""
    evidence_by_id = {e.evidence_id: e for e in investigation.evidence}
    finding_cards = []
    for f in investigation.findings:
        evidence_html = "".join(
            f'<li><code>{eid}</code> ({evidence_by_id[eid].evidence_type}): {evidence_by_id[eid].significance or ""}</li>'
            for eid in f.evidence_ids if eid in evidence_by_id
        )
        finding_cards.append(
            f'<div class="finding finding-{f.strength}"><p><strong>[{f.strength}]</strong> {f.claim}</p>'
            f'<ul class="evidence">{evidence_html}</ul></div>'
        )
    limitations_html = (
        "<p><em>Limitations: " + "; ".join(investigation.limitations) + "</em></p>" if investigation.limitations else ""
    )
    focus = f" (focus: {investigation.team_focus})" if investigation.team_focus else ""
    return f"""
<section class="investigation">
<h2>Investigation — {investigation.investigation_type.value.replace('_', ' ').title()}{focus}</h2>
<p class="question"><em>&ldquo;{investigation.question}&rdquo;</em></p>
<p class="conclusion"><strong>{investigation.conclusion}</strong></p>
<h3>Key findings</h3>
{"".join(finding_cards)}
{limitations_html}
</section>
"""


def build_match_report(
    mi: MatchIntelligence, output_root: Path = DEFAULT_OUTPUT_ROOT, investigation: InvestigationResult | None = None
) -> Path:
    """Writes `output_root/<match_id>/match_report.html` (plus
    `match_intelligence.json`, one `<spec_type>.json` per chart, and
    `investigation.json` when `investigation` is given). Returns the report HTML
    path. Charts that can't be produced (e.g. no chase in this match) degrade to
    their own honest "not supported" panel rather than breaking the report. Passing
    `investigation` (a Phase 9 `InvestigationResult` for this same match) adds an
    "Investigation" section with the conclusion, findings-as-evidence-cards, and
    limitations, ABOVE the existing charts -- this remains the same lightweight
    development/demo report, not the final frontend (this phase's requirement 35)."""
    match_dir = output_root / mi.match_id
    match_dir.mkdir(parents=True, exist_ok=True)

    specs: list[VisualizationSpec] = [
        build_score_progression_spec(mi, highlight_collapses=True),
        build_chase_pressure_spec(mi),
        build_over_by_over_runs_spec(mi),
        build_partnerships_spec(mi),
    ]

    chart_html_blocks = []
    for spec in specs:
        (match_dir / f"{spec.spec_type}.json").write_text(spec.model_dump_json(indent=2), encoding="utf-8")
        fig = render(spec)
        chart_html_blocks.append(
            f'<section class="chart"><h2>{spec.title}</h2>' + pio.to_html(fig, include_plotlyjs=False, full_html=False) + "</section>"
        )

    flow_svgs = "".join(
        f'<section class="chart"><h2>Innings {i.innings_number} flow</h2>{build_innings_flow_svg(mi, i.innings_number)}</section>'
        for i in mi.innings
    )

    (match_dir / "match_intelligence.json").write_text(mi.model_dump_json(indent=2), encoding="utf-8")
    investigation_html = ""
    if investigation is not None:
        (match_dir / "investigation.json").write_text(investigation.model_dump_json(indent=2), encoding="utf-8")
        investigation_html = _investigation_html(investigation)

    html = f"""<!doctype html>
<html><head><meta charset="utf-8"><title>Match Report — {' vs '.join(mi.teams)}</title>
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
<style>
body {{ font-family: sans-serif; margin: 2rem; max-width: 1000px; }}
table {{ border-collapse: collapse; margin-bottom: 1.5rem; }}
th, td {{ text-align: left; padding: 4px 12px; border-bottom: 1px solid #ddd; }}
.chart {{ margin-bottom: 2rem; }}
.investigation {{ background: #f7f7fb; border: 1px solid #ddd; border-radius: 8px; padding: 1rem 1.5rem; margin-bottom: 2rem; }}
.finding {{ border-left: 4px solid #95a5a6; padding: 0.25rem 0 0.25rem 0.75rem; margin: 0.75rem 0; }}
.finding-strong {{ border-left-color: #27ae60; }}
.finding-moderate {{ border-left-color: #f39c12; }}
.finding-limited {{ border-left-color: #95a5a6; }}
.evidence {{ font-size: 0.85rem; color: #555; margin: 0.25rem 0 0 0; }}
</style></head>
<body>
<h1>{' vs '.join(mi.teams)} — {mi.start_date}</h1>
<table>{_fact_rows(mi)}</table>
{investigation_html}
<h2>Turning-point candidates</h2>
{_turning_points_html(mi)}
{"".join(chart_html_blocks)}
{flow_svgs}
<p><em>Generated by ipl_intelligence Phase 8/9 -- a development/demo artifact, not the final frontend.</em></p>
</body></html>
"""
    report_path = match_dir / "match_report.html"
    report_path.write_text(html, encoding="utf-8")
    return report_path
