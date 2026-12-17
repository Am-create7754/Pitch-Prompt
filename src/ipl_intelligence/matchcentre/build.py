"""Builds the all-format international dataset by running the EXISTING pipelines once
per format -- ingestion (Phase 1), rules (Phase 2), resolved tables (Phase 3) -- and
then combining the three into one DuckDB file with a `format` column.

Per format, not all at once: ~4.8M deliveries as Pydantic models don't fit in memory in
one pass, and every analysis is format-specific anyway. Raw files live under
`data/raw/intl/{tests,odis,t20s}`; outputs under `data/processed/world/<format>/` plus
`data/processed/world/cricket.duckdb`."""

from __future__ import annotations

import io
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from urllib.request import urlopen

import duckdb

from ipl_intelligence.analytics.build import build_resolved_tables
from ipl_intelligence.ingestion.pipeline import run_pipeline
from ipl_intelligence.rules.pipeline import run_rules_pipeline

FORMATS = {"Test": "tests", "ODI": "odis", "T20": "t20s"}
"""Cricsheet `match_type` -> archive / folder name."""
RAW_ROOT = Path("data/raw/intl")
OUT_ROOT = Path("data/processed/world")
COMBINED_DB = "cricket.duckdb"
"""Legacy single-file name; `combine` now publishes `cricket_<stamp>.duckdb` + POINTER."""
POINTER = "CURRENT"
FORMAT_DB = "format.duckdb"
CRICSHEET_URL = "https://cricsheet.org/downloads/{name}_json.zip"

# Tables copied into the combined database, with a `format` column added.
_FACT_TABLES = ("matches", "innings", "innings_state", "deliveries_resolved", "dismissals_resolved", "player_registry")
# Entity tables: the same player / team / venue appears in several formats -> one row each.
_ENTITY_TABLES = {"players": "player_id", "teams": "team_id", "venues": "venue_id"}


@dataclass
class FormatBuild:
    match_type: str
    matches: int
    deliveries: int
    seconds: float


def download_format(match_type: str, raw_root: Path = RAW_ROOT, timeout: float = 300.0) -> int:
    """Download + extract one Cricsheet international archive (full refresh)."""
    name = FORMATS[match_type]
    with urlopen(CRICSHEET_URL.format(name=name), timeout=timeout) as response:  # noqa: S310 - fixed trusted host
        payload = response.read()
    dest = raw_root / name
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        members = [m for m in archive.namelist() if m.endswith(".json")]
        archive.extractall(dest, members=members)
    return len(members)


def build_format(match_type: str, raw_root: Path = RAW_ROOT, out_root: Path = OUT_ROOT) -> FormatBuild:
    started = time.perf_counter()
    out_dir = out_root / FORMATS[match_type]
    result = run_pipeline(raw_root / FORMATS[match_type], out_dir, db_filename=FORMAT_DB)
    run_rules_pipeline(out_dir, db_filename=FORMAT_DB)
    build_resolved_tables(out_dir, db_filename=FORMAT_DB)
    return FormatBuild(match_type, result.profile.matches, result.profile.deliveries, time.perf_counter() - started)


def combine(out_root: Path = OUT_ROOT, formats: tuple[str, ...] = tuple(FORMATS)) -> Path:
    """(Re)build `cricket.duckdb` from each format's Parquet files."""
    formats = tuple(f for f in formats if (out_root / FORMATS[f] / "deliveries_resolved.parquet").exists())
    if not formats:
        raise FileNotFoundError(f"No built format under {out_root}; run `python -m ipl_intelligence.matchcentre build` first.")
    stamp = time.strftime("%Y%m%d%H%M%S")
    db_path = out_root / f"cricket_{stamp}.duckdb"
    tmp = db_path.with_suffix(".tmp")
    if tmp.exists():
        tmp.unlink()
    con = duckdb.connect(str(tmp))
    try:
        for table in _FACT_TABLES:
            parts = [f"SELECT '{fmt}' AS format, * FROM read_parquet('{(out_root / FORMATS[fmt] / f'{table}.parquet').as_posix()}')"
                     for fmt in formats]
            con.execute(f"CREATE TABLE {table} AS " + " UNION ALL BY NAME ".join(parts))  # noqa: S608 - fixed internal names
        for table, key in _ENTITY_TABLES.items():
            parts = [f"SELECT * FROM read_parquet('{(out_root / FORMATS[fmt] / f'{table}.parquet').as_posix()}')" for fmt in formats]
            con.execute(f"CREATE TABLE {table} AS SELECT * FROM ({' UNION ALL BY NAME '.join(parts)}) "  # noqa: S608
                        f"QUALIFY row_number() OVER (PARTITION BY {key} ORDER BY {key}) = 1")
        con.execute("CREATE INDEX IF NOT EXISTS idx_deliv_match ON deliveries_resolved(match_id)")
        from ipl_intelligence.matchcentre.comparables import build_ball_states

        build_ball_states(con)
    finally:
        con.close()
    tmp.rename(db_path)
    # Publish: an atomic pointer swap, so a running API (which may hold the previous file
    # open -- Windows can't replace an open file) switches on its next request.
    pointer = out_root / POINTER
    pointer_tmp = pointer.with_suffix(".tmp")
    pointer_tmp.write_text(db_path.name, encoding="utf-8")
    pointer_tmp.replace(pointer)
    for old in out_root.glob("cricket_*.duckdb"):
        if old != db_path:
            try:
                old.unlink()
            except OSError:
                pass  # still open somewhere; removed by a later build
    return db_path


def current_db(out_root: Path = OUT_ROOT) -> Path:
    """The published combined database (see `combine`)."""
    pointer = out_root / POINTER
    if pointer.exists():
        return out_root / pointer.read_text(encoding="utf-8").strip()
    return out_root / COMBINED_DB
