"""Lightweight SVG diagrams -- used only where a diagram communicates STRUCTURE
(order/flow) better than a statistical chart (this phase's requirement 25). Every
label/value here comes from `match_intelligence` evidence; nothing is decorative or
invented. Currently one diagram: the innings partnership-flow timeline, which shows
partnership ORDER along the innings -- distinct from `builders.build_partnerships_spec`,
which ranks partnerships by size and loses that ordering.
"""

from __future__ import annotations

from ipl_intelligence.match_intelligence.models import MatchIntelligence, Partnership

_WIDTH = 900
_HEIGHT = 160
_MARGIN = 40
_PALETTE = ["#2980b9", "#27ae60", "#c0392b", "#8e44ad", "#d35400", "#16a085", "#2c3e50", "#f39c12"]


def build_innings_flow_svg(mi: MatchIntelligence, innings_number: int) -> str:
    """One horizontal flow of proportionally-sized segments, one per partnership, in
    innings order -- each labeled with the pair and runs added. Returns a minimal
    "no partnerships" SVG rather than raising if `innings_number` has none."""
    partnerships: list[Partnership] = [p for p in mi.partnerships if p.innings_number == innings_number]
    if not partnerships:
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{_WIDTH}" height="80">'
            f'<text x="20" y="40" font-family="sans-serif" font-size="14">No partnerships reconstructed for innings {innings_number}.</text></svg>'
        )

    total_runs = max(sum(p.runs for p in partnerships), 1)
    usable_width = _WIDTH - 2 * _MARGIN
    x = _MARGIN
    segments = []
    labels = []
    for i, p in enumerate(partnerships):
        seg_width = max((p.runs / total_runs) * usable_width, 2.0)
        color = _PALETTE[i % len(_PALETTE)]
        segments.append(
            f'<rect x="{x:.1f}" y="50" width="{seg_width:.1f}" height="40" fill="{color}" stroke="white" stroke-width="1">'
            f"<title>{p.batter_a_display_name} &amp; {p.batter_b_display_name}: {p.runs} runs ({p.legal_balls} balls)</title></rect>"
        )
        if seg_width > 40:
            labels.append(
                f'<text x="{x + seg_width / 2:.1f}" y="75" font-family="sans-serif" font-size="10" '
                f'fill="white" text-anchor="middle">{p.runs}</text>'
            )
        ends_text = (
            f"{p.dismissed_player_display_name} {p.dismissal_kind}" if p.ended_by_dismissal else "not out"
        )
        labels.append(
            f'<text x="{x + seg_width / 2:.1f}" y="105" font-family="sans-serif" font-size="9" '
            f'fill="#2c3e50" text-anchor="middle">{ends_text}</text>'
        )
        x += seg_width

    title = f"Innings {innings_number} partnership flow — {mi.teams}"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{_WIDTH}" height="{_HEIGHT}" role="img" aria-label="{title}">'
        f'<text x="{_MARGIN}" y="20" font-family="sans-serif" font-size="14" font-weight="bold">Innings {innings_number} — Partnership Flow</text>'
        + "".join(segments) + "".join(labels) +
        "</svg>"
    )
