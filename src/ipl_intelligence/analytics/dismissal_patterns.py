"""How batters get out: dismissal-type counts per player (Phase 16, additive).

Counts every team wicket (`dismissals_resolved.is_team_wicket` -- the rules-derived
definition, which excludes retired hurt; CLAUDE.md rule 14) by `kind`, attributed to
`player_out_id` (which covers the non-striker run out, CLAUDE.md rule 15). Super Overs
excluded, matching every other Phase 3 statistic. See docs/ANALYTICS_SPEC.md "Phase 16:
dismissal-type counts".
"""

from __future__ import annotations

import duckdb


def dismissal_kind_counts(connection: duckdb.DuckDBPyConnection) -> dict[str, dict[str, int]]:
    """player_id -> {dismissal kind -> count}, for every player ever dismissed."""
    rows = connection.execute(
        """
        SELECT player_out_id, kind, COUNT(*) AS n
        FROM dismissals_resolved
        WHERE is_team_wicket AND NOT is_super_over AND player_out_id IS NOT NULL
        GROUP BY player_out_id, kind
        """
    ).fetchall()
    out: dict[str, dict[str, int]] = {}
    for player_id, kind, n in rows:
        out.setdefault(player_id, {})[kind] = int(n)
    return out
