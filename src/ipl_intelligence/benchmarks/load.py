"""Lightweight concurrency/load test (Phase 12 requirement 13) against a REAL running
server (`server.real_server`) -- several concurrency levels suitable for a single-
machine v1 deployment, never claiming enterprise scale. Also the live regression
surface for the Phase 11 DuckDB-connection-serialization fix (`docs/DECISIONS.md`
"Phase 11: shared DuckDB connection needs a request lock") -- if that lock regressed,
this would be the benchmark that catches it, the same way
`tests/unit/test_api_matches.py`'s dedicated regression test does.
"""

from __future__ import annotations

import concurrent.futures
import time
from dataclasses import dataclass

import httpx


@dataclass
class LoadLevelResult:
    concurrency: int
    total_requests: int
    errors: int
    total_seconds: float
    latencies_ms: list[float]

    @property
    def throughput_rps(self) -> float:
        return self.total_requests / self.total_seconds if self.total_seconds > 0 else 0.0

    @property
    def p50_ms(self) -> float:
        s = sorted(self.latencies_ms)
        return s[len(s) // 2] if s else 0.0

    @property
    def p95_ms(self) -> float:
        s = sorted(self.latencies_ms)
        return s[min(len(s) - 1, int(len(s) * 0.95))] if s else 0.0


def run_load_test(base_url: str, real_match_id: str, concurrency_levels: tuple[int, ...] = (1, 4, 8, 16), requests_per_level: int = 40) -> list[LoadLevelResult]:
    url = f"{base_url}/api/matches/{real_match_id}"
    results = []
    with httpx.Client(timeout=30.0) as client:
        for concurrency in concurrency_levels:
            latencies: list[float] = []
            errors = 0

            def _fetch() -> tuple[bool, float]:
                start = time.perf_counter()
                try:
                    r = client.get(url)
                    ok = r.status_code == 200 and r.json().get("match", {}).get("match_id") == real_match_id
                except Exception:
                    ok = False
                return ok, (time.perf_counter() - start) * 1000.0

            start = time.perf_counter()
            with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
                outcomes = list(pool.map(lambda _: _fetch(), range(requests_per_level)))
            total_seconds = time.perf_counter() - start

            for ok, latency_ms in outcomes:
                latencies.append(latency_ms)
                if not ok:
                    errors += 1

            results.append(LoadLevelResult(
                concurrency=concurrency, total_requests=requests_per_level, errors=errors,
                total_seconds=total_seconds, latencies_ms=latencies,
            ))
    return results
