"""Source acquisition and discovery for raw Cricsheet IPL data.

Cricsheet publishes IPL ball-by-ball data as a zip of per-match JSON files
(https://cricsheet.org/downloads/ipl_json.zip). This module downloads and extracts
that archive into `data/raw/`, and discovers already-present raw match files so the
pipeline can run without re-downloading.

Downloading data is a side-effecting network action; callers (the CLI, in practice)
are responsible for only invoking `download_and_extract` with explicit user intent —
this module does not download anything on import or on mere discovery.
"""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass
from pathlib import Path
from urllib.request import urlopen

CRICSHEET_IPL_JSON_URL = "https://cricsheet.org/downloads/ipl_json.zip"


@dataclass(frozen=True)
class DownloadResult:
    zip_url: str
    extracted_dir: Path
    file_count: int


def download_and_extract(
    dest_dir: Path, *, url: str = CRICSHEET_IPL_JSON_URL, timeout: float = 120.0
) -> DownloadResult:
    """Download the Cricsheet IPL JSON archive and extract it into `dest_dir`.

    Raises `RuntimeError` on any network failure or unexpected archive contents —
    callers must not treat a partial/failed download as success.
    """
    try:
        with urlopen(url, timeout=timeout) as response:  # noqa: S310 - trusted, fixed host
            payload = response.read()
    except OSError as exc:
        raise RuntimeError(
            f"Failed to download Cricsheet IPL dataset from {url}: {exc}"
        ) from exc

    dest_dir.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            names = archive.namelist()
            json_names = [n for n in names if n.endswith(".json")]
            if not json_names:
                raise RuntimeError(
                    f"Downloaded archive from {url} contained no .json files "
                    f"(found {len(names)} entries) — refusing to treat this as success."
                )
            archive.extractall(dest_dir)
    except zipfile.BadZipFile as exc:
        raise RuntimeError(f"Downloaded file from {url} is not a valid zip archive") from exc

    return DownloadResult(zip_url=url, extracted_dir=dest_dir, file_count=len(json_names))


def discover_raw_match_files(raw_dir: Path) -> list[Path]:
    """Find all Cricsheet match JSON files under `raw_dir` (recursive).

    Returns an empty list if `raw_dir` doesn't exist or contains no `.json` files —
    callers must decide how to react (the pipeline treats this as a fatal error, not a
    silent no-op success).
    """
    if not raw_dir.exists():
        return []
    return sorted(p for p in raw_dir.rglob("*.json") if p.is_file())
