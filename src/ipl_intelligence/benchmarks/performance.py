"""Timing benchmarks (Phase 12 requirements 6/7/12): representative deterministic
operations and representative `/api/*` endpoints, each measured over multiple
iterations after a warm-up, reporting p50/p95 (p99 only once the sample size
justifies it) -- never a single "lucky" run. Every operation calls straight into the
existing `analytics`/`match_intelligence`/`investigation`/`story`/`api` code; nothing
here reimplements a computation to time it.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

import duckdb
import httpx


@dataclass
class Timing:
    label: str
    n: int
    min_ms: float
    p50_ms: float
    p95_ms: float
    p99_ms: float | None
    max_ms: float


def time_operation(label: str, fn, iterations: int = 20, warmup: int = 3) -> Timing:
    for _ in range(warmup):
        fn()
    samples = []
    for _ in range(iterations):
        start = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - start) * 1000.0)
    samples.sort()

    def _pct(p: float) -> float:
        idx = min(len(samples) - 1, int(len(samples) * p))
        return samples[idx]

    return Timing(
        label=label, n=len(samples), min_ms=samples[0], p50_ms=_pct(0.5), p95_ms=_pct(0.95),
        p99_ms=_pct(0.99) if len(samples) >= 20 else None, max_ms=samples[-1],
    )


@dataclass
class PayloadSize:
    label: str
    bytes: int


def run_deterministic_operations(connection: duckdb.DuckDBPyConnection, iterations: int = 20) -> list[Timing]:
    """Section 6's minimum list, each calling the exact existing function a real
    request would call."""
    from ipl_intelligence.ai.match_tools import execute_match_tool
    from ipl_intelligence.analytics.batting import batting_leaderboard, get_batting_stats
    from ipl_intelligence.analytics.comparisons import batting_by_season, compare_batting
    from ipl_intelligence.analytics.filters import AnalyticsFilters
    from ipl_intelligence.analytics.matchups import get_matchup
    from ipl_intelligence.investigation.models import InvestigationType
    from ipl_intelligence.investigation.planner import investigate
    from ipl_intelligence.match_intelligence.match import build_match_intelligence
    from ipl_intelligence.nlu.rules import parse as parse_question
    from ipl_intelligence.query_engine.resolution import resolve_player
    from ipl_intelligence.story.models import StoryType
    from ipl_intelligence.story.planner import answer_story_request
    from ipl_intelligence.visualization.builders import build_season_trend_spec

    kohli_id = resolve_player("V Kohli", connection).resolved.id
    rohit_id = resolve_player("RG Sharma", connection).resolved.id
    bumrah_id = resolve_player("JJ Bumrah", connection).resolved.id
    match_id = connection.execute("SELECT match_id FROM matches WHERE winner IS NOT NULL ORDER BY start_date LIMIT 1 OFFSET 500").fetchone()[0]
    kohli_season_data = batting_by_season(kohli_id, connection=connection)  # fetched once, outside the timed op below

    timings = [
        time_operation("player_stats (get_batting_stats)", lambda: get_batting_stats(AnalyticsFilters(player_id=kohli_id), connection=connection), iterations),
        time_operation("leaderboard (batting_leaderboard, runs)", lambda: batting_leaderboard("runs", limit=10, connection=connection), iterations),
        time_operation("matchup (get_matchup)", lambda: get_matchup(kohli_id, bumrah_id, connection=connection), iterations),
        time_operation("phase_analysis (get_batting_stats, death)", lambda: get_batting_stats(AnalyticsFilters(player_id=kohli_id, phase="death"), connection=connection), iterations),
        time_operation("player_comparison (compare_batting)", lambda: compare_batting([kohli_id, rohit_id], connection=connection), iterations),
        time_operation("match_reconstruction (build_match_intelligence)", lambda: build_match_intelligence(match_id, connection=connection), max(5, iterations // 2)),
        time_operation(
            "match_intelligence (execute_match_tool get_match_turning_points)",
            lambda: execute_match_tool("get_match_turning_points", {"match_id": match_id}, connection),
            max(5, iterations // 2),
        ),
        time_operation(
            "investigation (investigate, match_explanation)",
            lambda: investigate(match_id, InvestigationType.MATCH_EXPLANATION, connection),
            max(5, iterations // 2),
        ),
        time_operation(
            "story_evidence (answer_story_request, career)",
            lambda: answer_story_request(StoryType.PLAYER_CAREER, connection, player_ids=[kohli_id]),
            max(5, iterations // 2),
        ),
        time_operation(
            "visualization (build_season_trend_spec, pure Python, no DB)",
            lambda: build_season_trend_spec("V Kohli", "strike_rate", kohli_season_data),
            iterations,
        ),
        time_operation("visualization data fetch (batting_by_season)", lambda: batting_by_season(kohli_id, connection=connection), iterations),
        time_operation("nl_parse (parse_question)", lambda: parse_question("V Kohli stats in 2016", connection), iterations),
    ]
    return timings


def run_api_latency(base_url: str, client: httpx.Client, real_player_id: str, real_match_id: str, iterations: int = 15) -> list[Timing]:
    """Single-threaded, sequential request latency for representative endpoints
    against a REAL running server (see `server.real_server`) -- distinct from the
    concurrency/throughput test in `load.py`."""
    return [
        time_operation("GET /api/health", lambda: client.get(f"{base_url}/api/health").raise_for_status(), iterations),
        time_operation("GET /api/meta", lambda: client.get(f"{base_url}/api/meta").raise_for_status(), iterations),
        time_operation("GET /api/players/{id}", lambda: client.get(f"{base_url}/api/players/{real_player_id}").raise_for_status(), iterations),
        time_operation("GET /api/matches/{id}", lambda: client.get(f"{base_url}/api/matches/{real_match_id}").raise_for_status(), iterations),
        time_operation(
            "POST /api/ask (deterministic)",
            lambda: client.post(f"{base_url}/api/ask", json={"question": "V Kohli stats", "ai_enabled": False}).raise_for_status(),
            iterations,
        ),
        time_operation(
            "POST /api/compare",
            lambda: client.post(f"{base_url}/api/compare", json={"players": ["V Kohli", "RG Sharma"], "role": "batting"}).raise_for_status(),
            iterations,
        ),
    ]


def measure_payload_sizes(base_url: str, client: httpx.Client, real_player_id: str, real_match_id: str) -> list[PayloadSize]:
    """Section 12: representative response sizes -- confirms the frontend isn't
    receiving raw delivery tables or oversized debug structures for ordinary requests."""
    endpoints = {
        "GET /api/players/{id}": f"{base_url}/api/players/{real_player_id}",
        "GET /api/matches/{id}": f"{base_url}/api/matches/{real_match_id}",
        "GET /api/leaderboards?metric=runs": f"{base_url}/api/leaderboards?metric=runs",
    }
    sizes = []
    for label, url in endpoints.items():
        response = client.get(url)
        response.raise_for_status()
        sizes.append(PayloadSize(label=label, bytes=len(response.content)))
    ask_response = client.post(f"{base_url}/api/ask", json={"question": "V Kohli stats", "ai_enabled": False})
    ask_response.raise_for_status()
    sizes.append(PayloadSize(label="POST /api/ask (deterministic)", bytes=len(ask_response.content)))
    return sizes
