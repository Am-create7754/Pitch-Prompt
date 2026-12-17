"""Export a static, read-only snapshot of the API for the GitHub Pages demo.

Every file is a real API response, computed by the same backend code -- nothing is
hand-written. The frontend's demo mode (VITE_STATIC_DEMO=1) reads these files in place
of calling /api. Usage: python scripts/export_static_demo.py frontend/dist/demo
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from ipl_intelligence.api.app import app

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "frontend/dist/demo")
TOP_PLAYERS = 120
LATEST_MATCHES = 40
DAILY_MATCHES = 30
BATTING = ["runs", "average", "strike_rate", "fours", "sixes", "hundreds", "fifties", "highest_score"]
BOWLING = ["wickets", "economy", "average", "strike_rate"]
PHASES = ["", "powerplay", "middle", "death"]
ASK_EXAMPLES = [
    "Compare V Kohli and RG Sharma",
    "Why did RCB lose this match in match 1082591?",
    "Who dismissed RG Sharma most?",
    "Who has the best economy in the death overs?",
    "Tell me V Kohli's IPL career story",
    "Find successful 180+ chases",
    "Why did CSK struggle in chases after 2020?",
]


def key(path: str, params: dict | None = None) -> str:
    """Must match demoKey() in frontend/src/api/client.js."""
    p = path.removeprefix("/api/")
    q = "&".join(f"{k}={v}" for k, v in sorted((params or {}).items()) if v not in (None, ""))
    return p + ("@" + re.sub(r"[^A-Za-z0-9._=&-]", "_", q) if q else "") + ".json"


def save(path: str, params: dict | None, body) -> None:
    f = OUT / key(path, params)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(body, separators=(",", ":")), encoding="utf-8")


def main() -> None:
    with TestClient(app) as c:
        def get(path, params=None):
            params = {k: v for k, v in (params or {}).items() if v not in (None, "")} or None
            r = c.get(path, params=params)
            if r.status_code == 200:
                save(path, params, r.json())
                return r.json()
            print("skip", r.status_code, path, params)
            return None

        for p in ["/api/meta", "/api/health", "/api/search/capabilities", "/api/matchcentre/coverage"]:
            get(p)
        for role in ["batting", "bowling"]:
            get("/api/archetypes", {"role": role})
            for m in BATTING if role == "batting" else BOWLING:
                for ph in PHASES:
                    get("/api/leaderboards", {"metric": m, "role": role, "phase": ph or None, "limit": 50})

        conn = app.state.connection
        players = conn.execute(
            "SELECT player_id, display_name, known_aliases FROM players").fetchall()
        save("/api/players/index", None, [{"id": i, "display_name": n, "aliases": list(a or [])} for i, n, a in players])
        top = [r[0] for r in conn.execute(
            "SELECT batter_id, count(DISTINCT match_id) n FROM deliveries_resolved GROUP BY 1 "
            "UNION ALL SELECT bowler_id, count(DISTINCT match_id) FROM deliveries_resolved GROUP BY 1 "
            f"ORDER BY 2 DESC").fetchall()]
        top = list(dict.fromkeys(top))[:TOP_PLAYERS]
        for pid in top:
            prof = get(f"/api/players/{pid}")
            if not prof:
                continue
            get(f"/api/players/{pid}/dna")
            get(f"/api/players/{pid}/weaknesses")
            role = "batting" if prof.get("career_batting") else "bowling"
            get(f"/api/players/{pid}/story", {"role": role, "depth": "deep_dive"})

        matches = conn.execute(
            "SELECT match_id, list_aggregate(teams, 'string_agg', ' vs ') || ' (' || season_raw || ')' "
            "FROM matches ORDER BY start_date DESC").fetchall()
        save("/api/matches/index", None, [{"id": i, "display_name": n} for i, n in matches])
        for mid in [m[0] for m in matches[:LATEST_MATCHES]] + ["1082591"]:
            get(f"/api/matches/{mid}")

        feed = None
        for fmt in ["", "Test", "ODI", "T20"]:
            for g in ["", "male", "female"]:
                f = get("/api/matchcentre/feed", {"days": 21, "format": fmt or None, "gender": g or None})
                feed = feed or f
        ids = [m["match_id"] for d in (feed or {}).get("days", []) for m in d["matches"]][:DAILY_MATCHES]
        for mid in ids:
            get(f"/api/matchcentre/matches/{mid}")

        for q in ASK_EXAMPLES:
            r = c.post("/api/ask", json={"question": q, "ai_enabled": True, "debug": False})
            if r.status_code == 200:
                save("/api/ask", {"q": q}, r.json())
            else:
                print("skip ask", r.status_code, q)
    print("done:", sum(1 for _ in OUT.rglob("*.json")), "files")


if __name__ == "__main__":
    main()
