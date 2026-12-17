"""`/api/matchcentre/*` -- Phase 18 Daily Matches: the feed of recent international
matches and each match's full stored analysis (docs/MATCH_CENTRE.md)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Path, Query, Request
from pydantic import BaseModel

from ipl_intelligence.matchcentre.model import MatchAnalysis
from ipl_intelligence.matchcentre.service import STORE_DIR, Feed, feed, full_analysis

router = APIRouter()


def _con(request: Request):
    return request.app.state.world_db.connection()


class FormatCoverage(BaseModel):
    format: str
    gender: str
    matches: int
    first_date: str
    last_date: str


class SyncStatus(BaseModel):
    last_checked: str
    """UTC ISO time of the last sync attempt."""
    ok: bool
    error: str | None = None
    last_success: str | None = None
    newest_published: str | None = None
    """Newest match date Cricsheet had published (any competition) at the last check."""
    added: int = 0
    revised: int = 0
    analysed: int = 0
    failed: int = 0


class Coverage(BaseModel):
    formats: list[FormatCoverage]
    total_matches: int
    latest_date: str | None
    analysed: int
    sync: SyncStatus | None = None
    """None until the first `python -m ipl_intelligence.matchcentre sync`."""


@router.get("/matchcentre/feed", response_model=Feed)
def get_feed(
    request: Request,
    days: int = Query(14, ge=1, le=60),
    match_format: Literal["Test", "ODI", "T20"] | None = Query(None, alias="format"),
    gender: Literal["male", "female"] | None = None,
    limit: int = Query(200, ge=1, le=500),
) -> Feed:
    return feed(_con(request), days=days, limit=limit, match_format=match_format, gender=gender)


@router.get("/matchcentre/coverage", response_model=Coverage)
def get_coverage(request: Request) -> Coverage:
    rows = _con(request).execute(
        "SELECT format, gender, count(*), min(start_date), max(start_date) FROM matches GROUP BY 1, 2 ORDER BY 1, 2").fetchall()
    formats = [FormatCoverage(format=f, gender=g, matches=int(n), first_date=str(a)[:10], last_date=str(b)[:10]) for f, g, n, a, b in rows]
    from ipl_intelligence.matchcentre.sync import read_status

    status = read_status(request.app.state.world_db.out_root)
    return Coverage(formats=formats, total_matches=sum(f.matches for f in formats),
                    latest_date=max((f.last_date for f in formats), default=None),
                    analysed=len(list(STORE_DIR.glob("*.json.gz"))) if STORE_DIR.exists() else 0,
                    sync=SyncStatus.model_validate(status) if status else None)


@router.get("/matchcentre/matches/{match_id}", response_model=MatchAnalysis)
def get_match(request: Request, match_id: str = Path(min_length=1, max_length=20, pattern=r"^[A-Za-z0-9_]+$")) -> MatchAnalysis:
    return full_analysis(match_id, _con(request))
