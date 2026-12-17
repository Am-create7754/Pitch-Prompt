"""One entry point for every Player-intelligence question (Phase 15 DNA, Phase 16
archetypes / weaknesses / cross-feature search), shared by the deterministic agent
route and the AI `player_dna` tool so both return exactly the same objects."""

from __future__ import annotations

import duckdb

from ipl_intelligence.dna.crossquery import dimension_for_area, render_stronger, stronger_search
from ipl_intelligence.dna.service import DnaError, archetype_catalog, compare_dna, dna_report, render_comparison, render_report
from ipl_intelligence.dna.weakness import render_weaknesses, weakness_report

MODES = ("dna", "weaknesses", "stronger", "archetypes")


def _role(player_id: str, role: str | None, connection) -> str:
    return role or dna_report(player_id, connection).primary_role or "batting"


def answer(mode: str, player_ids: list[str], role: str | None, area: str | None, connection: duckdb.DuckDBPyConnection) -> tuple[str, dict]:
    """(plain-text answer, {AgentResponse field name: result}). Raises DnaError."""
    if mode not in MODES:
        raise DnaError(f"Unknown player-intelligence mode {mode!r}.")
    if mode == "archetypes":
        roles = [role] if role else ["batting", "bowling"]
        catalogs = [archetype_catalog(r, connection) for r in roles]
        text = "\n".join(f"{c.role.title()} archetypes ({c.population_size} qualified players): " + "; ".join(
            f"{a.name} ({a.size})" for a in c.archetypes) for c in catalogs)
        return text, {"archetype_catalogs": catalogs}
    if not player_ids:
        raise DnaError("Name a player.")
    if mode == "dna":
        if len(player_ids) == 1:
            report = dna_report(player_ids[0], connection)
            return render_report(report), {"dna_report": report}
        r = _role(player_ids[0], role, connection)
        comparison = compare_dna(player_ids[0], player_ids[1], r, connection)
        return render_comparison(comparison), {"dna_comparison": comparison}
    r = _role(player_ids[0], role, connection)
    if mode == "weaknesses":
        report = weakness_report(player_ids[0], r, connection)
        if report is None:
            raise DnaError(f"This player has no {r} record in the dataset.")
        return render_weaknesses(report), {"weakness_report": report}
    dimension = dimension_for_area(area, r) if area else None
    search = stronger_search(player_ids[0], r, connection, dimension)
    if search is None:
        raise DnaError(f"This player has no {r} record in the dataset.")
    if area and dimension is None:
        search.note = (f"“{area}” doesn't match a measured {r} dimension, so this uses the player's weakest area. " + (search.note or "")).strip()
    return render_stronger(search), {"stronger_search": search}
