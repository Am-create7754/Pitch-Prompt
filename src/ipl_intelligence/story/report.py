"""The Phase 10 story report -- one reusable HTML composition architecture for every
story type (this phase's requirement 28: "do not create completely separate HTML
systems for every report type"). Visual hierarchy (requirement 29): conclusion first,
then strongest evidence/key chart, then supporting metrics/deeper analysis, methodology
last. A lightweight development/demo artifact, matching Phase 8/9's existing report
scope -- not the final frontend.
"""

from __future__ import annotations

from pathlib import Path

import plotly.io as pio

from ipl_intelligence.story.models import Claim, Evidence, StoryResult, StorySection
from ipl_intelligence.visualization.spec import VisualizationSpec

DEFAULT_OUTPUT_ROOT = Path("outputs/stories")

_STRENGTH_ORDER = {"strong": 0, "moderate": 1, "limited": 2}


def _slug(text: str) -> str:
    return "".join(c if c.isalnum() else "_" for c in text.lower()).strip("_")[:80] or "story"


_MAX_EVIDENCE_BULLETS_PER_CLAIM = 6
"""A claim card lists its own cited evidence, but a claim grounded in broad match
context (e.g. innings totals cited alongside a narrow finding, for grounding) can
legitimately cite a dozen+ items -- capped here so one claim card doesn't dwarf the
report (this phase's requirement 29: visual hierarchy, don't dump everything above
the fold). The full list remains in `story.json`/the "All evidence" appendix."""


def _claims_html(claims: list[Claim], evidence_by_id: dict[str, Evidence], claim_ids: list[str] | None = None) -> str:
    relevant = [c for c in claims if claim_ids is None or c.claim_id in claim_ids]
    relevant = sorted(relevant, key=lambda c: _STRENGTH_ORDER.get(c.strength, 3))
    cards = []
    for c in relevant:
        shown_ids = [eid for eid in c.evidence_ids if eid in evidence_by_id][:_MAX_EVIDENCE_BULLETS_PER_CLAIM]
        hidden_count = len([eid for eid in c.evidence_ids if eid in evidence_by_id]) - len(shown_ids)
        evidence_html = "".join(
            f'<li><code>{eid}</code> ({evidence_by_id[eid].evidence_type}): {evidence_by_id[eid].significance or ""}</li>'
            for eid in shown_ids
        )
        if hidden_count > 0:
            evidence_html += f'<li class="more-evidence">...and {hidden_count} more (see "All evidence" below)</li>'
        counter_html = ""
        if c.counter_evidence_ids:
            counter_items = "".join(
                f'<li><code>{eid}</code> ({evidence_by_id[eid].evidence_type}): {evidence_by_id[eid].significance or ""}</li>'
                for eid in c.counter_evidence_ids if eid in evidence_by_id
            )
            counter_html = f'<p class="counter-label">Counter-evidence:</p><ul class="evidence counter">{counter_items}</ul>'
        limitations_html = f'<p class="limitations"><em>{"; ".join(c.limitations)}</em></p>' if c.limitations else ""
        cards.append(
            f'<div class="claim claim-{c.strength}"><p><strong>[{c.strength}]</strong> {c.statement}</p>'
            f'<ul class="evidence">{evidence_html}</ul>{counter_html}{limitations_html}</div>'
        )
    return "".join(cards)


def _metric_cards_html(section: StorySection) -> str:
    if not section.metric_cards:
        return ""
    cards = []
    for card in section.metric_cards:
        rows = "".join(
            f'<tr><th>{entity}</th>' + "".join(f"<td>{metric}: {value}</td>" for metric, value in metrics.items()) + "</tr>"
            for entity, metrics in card.entity_values.items()
        )
        cards.append(f'<div class="metric-card"><h4>{card.title}</h4><table>{rows}</table></div>')
    return f'<div class="metric-cards">{"".join(cards)}</div>'


def _section_html(section: StorySection, claims: list[Claim], evidence_by_id: dict[str, Evidence], specs: dict[str, VisualizationSpec]) -> str:
    body_html = f"<p>{section.body}</p>" if section.body else ""
    claims_html = _claims_html(claims, evidence_by_id, section.claim_ids) if section.claim_ids else ""
    chart_html = ""
    if section.visualization_ref and section.visualization_ref in specs:
        spec = specs[section.visualization_ref]
        if spec.supported:
            from ipl_intelligence.visualization.plotly_renderer import render

            chart_html = f'<div class="chart">{pio.to_html(render(spec), include_plotlyjs=False, full_html=False)}</div>'
        else:
            chart_html = f'<p class="unsupported">Chart not available: {spec.unsupported_reason}</p>'
    metric_cards_html = _metric_cards_html(section)
    title_html = f"<h2>{section.title}</h2>" if section.title else ""
    return f'<section class="story-section section-{section.kind}">{title_html}{body_html}{metric_cards_html}{chart_html}{claims_html}</section>'


def _evidence_table_html(evidence: list[Evidence]) -> str:
    rows = "".join(
        f"<tr><td><code>{e.evidence_id}</code></td><td>{e.evidence_type}</td><td>{', '.join(e.entities)}</td>"
        f"<td>{e.significance or ''}</td><td>{e.sample_size if e.sample_size is not None else '—'}</td>"
        f"<td>{'yes' if e.qualification_met else ('no' if e.qualification_met is False else '—')}</td></tr>"
        for e in evidence
    )
    return f"""<table class="evidence-table">
<tr><th>ID</th><th>Type</th><th>Entities</th><th>Significance</th><th>Sample size</th><th>Qualified</th></tr>
{rows}
</table>"""


def build_story_report(
    story: StoryResult, visualizations: dict[str, VisualizationSpec] | None = None, output_root: Path = DEFAULT_OUTPUT_ROOT
) -> Path:
    """Writes `output_root/<story_type>/<slug>/report.html` (plus `story.json` and one
    `<ref>.json` per chart). `visualizations` should come from `story.visual_narrative`
    -- this function never builds a spec itself, only renders ones it's given."""
    specs = visualizations or {}
    story_dir = output_root / story.story_type.value / _slug(story.headline)
    story_dir.mkdir(parents=True, exist_ok=True)

    evidence_by_id = {e.evidence_id: e for e in story.evidence}
    ordered_sections = sorted(
        story.sections,
        key=lambda s: {"headline": 0, "verdict": 0, "evidence": 1, "chart": 2, "finding": 3, "caveat": 4, "methodology": 5}.get(s.kind, 3),
    )
    section_html = "".join(_section_html(s, story.claims, evidence_by_id, specs) for s in ordered_sections)

    for ref, spec in specs.items():
        (story_dir / f"{_slug(ref)}.json").write_text(spec.model_dump_json(indent=2), encoding="utf-8")
    (story_dir / "story.json").write_text(story.model_dump_json(indent=2), encoding="utf-8")

    limitations_html = (
        f'<section class="limitations"><h2>Limitations</h2><ul>{"".join(f"<li>{l}</li>" for l in story.limitations)}</ul></section>'
        if story.limitations else ""
    )
    methodology_html = (
        f'<section class="methodology-summary"><h2>Methodology</h2><ul>{"".join(f"<li>{m}</li>" for m in story.methodology)}</ul></section>'
        if story.methodology else ""
    )
    weighted_html = ""
    if story.weighted_score is not None:
        ws = story.weighted_score
        rows = "".join(f"<tr><th>{e}</th><td>{v:.3f}</td></tr>" for e, v in ws.scores.items())
        weighted_html = f"""<section class="weighted-score"><h2>Weighted score — {ws.profile.name}</h2>
<p>Weights: {', '.join(f'{k}={v}' for k, v in ws.profile.weights.items())}</p>
<table>{rows}</table><p class="normalization-note"><em>{ws.normalization_note}</em></p></section>"""

    html = f"""<!doctype html>
<html><head><meta charset="utf-8"><title>{story.headline}</title>
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
<style>
body {{ font-family: sans-serif; margin: 2rem auto; max-width: 900px; background: #ffffff; color: #1a1a1a; }}
h1, h2, h3, h4 {{ color: #111827; }}
p, li, td, th {{ overflow-wrap: break-word; word-wrap: break-word; }}
h1 {{ margin-bottom: 0.25rem; }}
.depth-badge {{ display: inline-block; background: #eef; color: #335; border-radius: 4px; padding: 2px 8px; font-size: 0.8rem; margin-bottom: 1rem; }}
.conclusion {{ font-size: 1.1rem; background: #f7f7fb; border: 1px solid #ddd; border-radius: 8px; padding: 1rem 1.5rem; margin-bottom: 1.5rem; }}
.story-section {{ margin-bottom: 2rem; }}
.metric-cards {{ display: flex; flex-wrap: wrap; gap: 1rem; margin: 1rem 0; }}
.metric-card {{ border: 1px solid #ddd; border-radius: 8px; padding: 0.5rem 1rem; }}
table {{ border-collapse: collapse; }}
th, td {{ text-align: left; padding: 4px 12px; border-bottom: 1px solid #ddd; }}
.chart {{ margin: 1rem 0; }}
.claim {{ border-left: 4px solid #95a5a6; padding: 0.25rem 0 0.25rem 0.75rem; margin: 0.75rem 0; }}
.claim-strong {{ border-left-color: #27ae60; }}
.claim-moderate {{ border-left-color: #f39c12; }}
.claim-limited {{ border-left-color: #95a5a6; }}
.evidence {{ font-size: 0.85rem; color: #555; margin: 0.25rem 0 0 0; }}
.evidence.counter {{ color: #a33; }}
.more-evidence {{ font-style: italic; color: #888; list-style: none; margin-left: -1.2em; }}
.counter-label {{ font-size: 0.85rem; font-weight: bold; margin: 0.5rem 0 0 0; }}
.limitations em, .normalization-note {{ color: #a33; }}
.unsupported {{ color: #888; font-style: italic; }}
.evidence-table {{ font-size: 0.85rem; }}
</style></head>
<body>
<h1>{story.headline}</h1>
<span class="depth-badge">{story.depth.value.replace('_', ' ').title()} · {story.route}</span>
<p class="question"><em>&ldquo;{story.question}&rdquo;</em></p>
<div class="conclusion"><strong>{story.conclusion}</strong></div>
{section_html}
{weighted_html}
<section class="evidence-appendix"><h2>All evidence</h2>{_evidence_table_html(story.evidence)}</section>
{limitations_html}
{methodology_html}
<p><em>Generated by ipl_intelligence Phase 10 -- a development/demo artifact, not the final frontend.</em></p>
</body></html>
"""
    report_path = story_dir / "report.html"
    report_path.write_text(html, encoding="utf-8")
    return report_path
