"""Daily sync from Cricsheet's "recently added" archive (all competitions, last N days):
keep only international Tests / ODIs / T20Is, add new or revised match files to
`data/raw/intl/<format>/`, rebuild only the formats that changed, then build and store
the full analysis of every new match -- so the Daily Matches section opens instantly.

Cricsheet publishes a match after it ends (usually within a day or two), so this is a
post-match pipeline, not a live feed (docs/MATCH_CENTRE.md "Data freshness")."""

from __future__ import annotations

import io
import json
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen

import duckdb

from ipl_intelligence.matchcentre.build import FORMATS, OUT_ROOT, RAW_ROOT, build_format, combine

RECENT_URL = "https://cricsheet.org/downloads/recently_added_{days}_json.zip"


@dataclass
class SyncResult:
    checked: int = 0
    added: dict[str, list[str]] = field(default_factory=dict)
    revised: dict[str, list[str]] = field(default_factory=dict)
    skipped_other: int = 0
    analysed: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    newest_published: str | None = None
    """Newest match date in Cricsheet's archive, ANY competition -- tells "Cricsheet hasn't
    published newer matches" apart from "we missed some"."""

    @property
    def changed_formats(self) -> list[str]:
        return sorted(set(self.added) | set(self.revised))


def select_international(archive: zipfile.ZipFile, raw_root: Path = RAW_ROOT) -> SyncResult:
    """Copy new / revised international Test, ODI and T20I files into the raw folders."""
    result = SyncResult()
    for name in archive.namelist():
        if not name.endswith(".json"):
            continue
        result.checked += 1
        raw = archive.read(name)
        info = json.loads(raw).get("info", {})
        last_day = (info.get("dates") or [None])[-1]
        if last_day and (result.newest_published is None or str(last_day) > result.newest_published):
            result.newest_published = str(last_day)
        fmt = info.get("match_type")
        if fmt not in FORMATS or info.get("team_type") != "international":
            result.skipped_other += 1
            continue
        dest = raw_root / FORMATS[fmt] / Path(name).name
        if dest.exists() and dest.read_bytes() == raw:
            continue
        bucket = result.revised if dest.exists() else result.added
        bucket.setdefault(fmt, []).append(dest.stem)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)
    return result


STATUS_FILE = "sync_status.json"


def write_status(out_root: Path, result: SyncResult | None, error: str | None = None) -> None:
    """Record every sync attempt (success, nothing new, or failure) for the page's
    "Last checked" line."""
    status = {
        "last_checked": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "ok": error is None,
        "error": error,
        "newest_published": result.newest_published if result else None,
        "added": sum(map(len, result.added.values())) if result else 0,
        "revised": sum(map(len, result.revised.values())) if result else 0,
        "analysed": len(result.analysed) if result else 0,
        "failed": len(result.failed) if result else 0,
    }
    if error is None or not (out_root / STATUS_FILE).exists():
        previous = {}
    else:
        previous = json.loads((out_root / STATUS_FILE).read_text(encoding="utf-8"))
    if error is not None:
        # keep the last successful check's facts alongside the failure
        status["newest_published"] = previous.get("newest_published")
        status["last_success"] = previous.get("last_success")
    else:
        status["last_success"] = status["last_checked"]
    out_root.mkdir(parents=True, exist_ok=True)
    tmp = out_root / (STATUS_FILE + ".tmp")
    tmp.write_text(json.dumps(status, indent=1), encoding="utf-8")
    tmp.replace(out_root / STATUS_FILE)


def read_status(out_root: Path = OUT_ROOT) -> dict | None:
    path = out_root / STATUS_FILE
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def sync(days: int = 7, raw_root: Path = RAW_ROOT, out_root: Path = OUT_ROOT, analyse: bool = True, timeout: float = 120.0) -> SyncResult:
    try:
        result = _sync(days, raw_root, out_root, analyse, timeout)
    except Exception as exc:
        write_status(out_root, None, error=f"{type(exc).__name__}: {exc}"[:300])
        raise
    write_status(out_root, result)
    return result


def _sync(days: int, raw_root: Path, out_root: Path, analyse: bool, timeout: float) -> SyncResult:
    with urlopen(RECENT_URL.format(days=days), timeout=timeout) as response:  # noqa: S310 - fixed trusted host
        payload = response.read()
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        result = select_international(archive, raw_root)
    if not result.changed_formats:
        return result
    for fmt in result.changed_formats:
        build_format(fmt, raw_root, out_root)
    db = combine(out_root)
    if analyse:
        from ipl_intelligence.matchcentre.service import STORE_DIR, full_analysis

        con = duckdb.connect(str(db), read_only=True)
        try:
            for ids in (*result.added.values(), *result.revised.values()):
                for mid in ids:
                    try:
                        full_analysis(mid, con, store=STORE_DIR, rebuild=True)
                        result.analysed.append(mid)
                    except Exception as exc:  # one bad match never blocks the rest
                        result.failed.append(f"{mid}: {type(exc).__name__}")
        finally:
            con.close()
    return result
