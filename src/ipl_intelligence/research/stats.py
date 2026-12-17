"""Small, deterministic statistical helpers for the research agent -- standard library +
numpy (already installed as a pandas dependency). Every test is named in the evidence
it supports, so a reader can see exactly how "significant" was decided."""

from __future__ import annotations

import math
from statistics import NormalDist

import numpy as np

SEED = 17
RESAMPLES = 4000


def _permutations(n: int, seed: int, resamples: int, batch: int = 1000):
    """Index permutations of range(n), `batch` at a time (vectorized; seeded)."""
    rng = np.random.default_rng(seed)
    done = 0
    while done < resamples:
        b = min(batch, resamples - done)
        yield rng.permuted(np.tile(np.arange(n), (b, 1)), axis=1)
        done += b


def permutation_mean_diff(a: list[float], b: list[float], seed: int = SEED, resamples: int = RESAMPLES) -> tuple[float, float]:
    """(mean(a) - mean(b), two-sided permutation p-value). Assumes nothing about the
    distributions -- appropriate for per-innings run rates and wicket counts."""
    x, y = np.asarray(a, float), np.asarray(b, float)
    if len(x) < 2 or len(y) < 2:
        return (float(x.mean() - y.mean()) if len(x) and len(y) else float("nan")), 1.0
    observed = x.mean() - y.mean()
    pooled = np.concatenate([x, y])
    n, total = len(x), pooled.sum()
    count = 0
    for idx in _permutations(len(pooled), seed, resamples):
        sa = pooled[idx[:, :n]].sum(axis=1)
        diffs = sa / n - (total - sa) / len(y)
        count += int((np.abs(diffs) >= abs(observed) - 1e-12).sum())
    return float(observed), (count + 1) / (resamples + 1)


def permutation_ratio_diff(
    runs_a: list[float], balls_a: list[float], runs_b: list[float], balls_b: list[float], seed: int = SEED, resamples: int = RESAMPLES,
) -> tuple[float, float, float, float]:
    """Strike-rate style comparison resampling whole innings (the unit that's actually
    independent): returns (rate_a, rate_b, rate_a - rate_b, two-sided p). A rate is
    100 x sum(runs) / sum(balls)."""
    ra, ba, rb, bb = (np.asarray(v, float) for v in (runs_a, balls_a, runs_b, balls_b))
    rate_a = 100 * ra.sum() / ba.sum() if ba.sum() else float("nan")
    rate_b = 100 * rb.sum() / bb.sum() if bb.sum() else float("nan")
    observed = rate_a - rate_b
    if len(ra) < 2 or len(rb) < 2:
        return rate_a, rate_b, observed, 1.0
    runs = np.concatenate([ra, rb])
    balls = np.concatenate([ba, bb])
    n, runs_total, balls_total = len(ra), runs.sum(), balls.sum()
    count = 0
    for idx in _permutations(len(runs), seed, resamples):
        r_a, b_a = runs[idx[:, :n]].sum(axis=1), balls[idx[:, :n]].sum(axis=1)
        b_b = balls_total - b_a
        ok = (b_a > 0) & (b_b > 0)
        with np.errstate(divide="ignore", invalid="ignore"):
            diffs = 100 * r_a / b_a - 100 * (runs_total - r_a) / b_b
        count += int((ok & (np.abs(diffs) >= abs(observed) - 1e-12)).sum())
    return rate_a, rate_b, observed, (count + 1) / (resamples + 1)


def two_proportion(k1: int, n1: int, k2: int, n2: int) -> tuple[float, float]:
    """(z, two-sided p) for p1 - p2, pooled normal approximation."""
    if not n1 or not n2:
        return 0.0, 1.0
    p = (k1 + k2) / (n1 + n2)
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
    if se == 0:
        return 0.0, 1.0
    z = (k1 / n1 - k2 / n2) / se
    return z, 2 * (1 - NormalDist().cdf(abs(z)))


def binomial_two_sided(k: int, n: int, p0: float) -> float:
    """Exact two-sided binomial p-value (sum of outcomes no more likely than k)."""
    if n == 0 or p0 <= 0 or p0 >= 1:
        return 1.0
    probs = [math.comb(n, i) * p0 ** i * (1 - p0) ** (n - i) for i in range(n + 1)]
    return min(1.0, sum(p for p in probs if p <= probs[k] * (1 + 1e-9)))


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def holm(p_values: list[float]) -> list[float]:
    """Holm-Bonferroni adjusted p-values, in the input order."""
    m = len(p_values)
    order = sorted(range(m), key=lambda i: p_values[i])
    adjusted = [1.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * p_values[i]))
        adjusted[i] = running
    return adjusted


def fmt_p(p: float | None) -> str:
    if p is None:
        return "—"
    return "< 0.001" if p < 0.001 else f"{p:.3f}"


def p_text(p: float | None) -> str:
    """"p = 0.042" / "p < 0.001" -- for sentences."""
    if p is None:
        return "p unavailable"
    return "p < 0.001" if p < 0.001 else f"p = {p:.3f}"
