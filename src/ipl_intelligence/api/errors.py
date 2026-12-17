"""Exception -> structured `ApiError` HTTP response mapping (this phase's
requirement 35: "do not display raw Python stack traces in the browser; preserve
useful backend error semantics"). Every exception type here already exists in
Phase 5/9/10 -- this module never introduces a new failure mode, only gives each
existing one a stable HTTP status and JSON shape.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from ipl_intelligence.analytics.db import AnalyticsDataNotReadyError, PlayerNotFoundError
from ipl_intelligence.analytics.matches import MatchNotFoundError
from ipl_intelligence.dna.service import DnaError
from ipl_intelligence.api.models import ApiError, EntityHit
from ipl_intelligence.investigation.planner import InvestigationError
from ipl_intelligence.story.planner import StoryError
from ipl_intelligence.story.weighting import WeightProfileError

logger = logging.getLogger("ipl_intelligence.api")


class AmbiguousEntityError(Exception):
    """Raised by a route handler when `query_engine.resolution` reports
    `ResolutionStatus.AMBIGUOUS` for player/team/venue text -- carries the real
    candidates (never a guess) for the frontend to present as a choice."""

    def __init__(self, message: str, candidates: list[EntityHit]) -> None:
        super().__init__(message)
        self.message = message
        self.candidates = candidates


class EntityNotFoundError(Exception):
    """Raised by a route handler when `query_engine.resolution` reports
    `ResolutionStatus.NOT_FOUND`."""


def _error_response(status_code: int, code: str, message: str, candidates: list[EntityHit] | None = None) -> JSONResponse:
    body = ApiError(code=code, message=message, candidates=candidates or [])
    return JSONResponse(status_code=status_code, content=body.model_dump())


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AmbiguousEntityError)
    async def _ambiguous(request: Request, exc: AmbiguousEntityError) -> JSONResponse:
        return _error_response(409, "ambiguous", exc.message, exc.candidates)

    @app.exception_handler(EntityNotFoundError)
    async def _not_found_entity(request: Request, exc: EntityNotFoundError) -> JSONResponse:
        return _error_response(404, "not_found", str(exc))

    @app.exception_handler(PlayerNotFoundError)
    async def _player_not_found(request: Request, exc: PlayerNotFoundError) -> JSONResponse:
        return _error_response(404, "not_found", str(exc))

    @app.exception_handler(MatchNotFoundError)
    async def _match_not_found(request: Request, exc: MatchNotFoundError) -> JSONResponse:
        return _error_response(404, "not_found", str(exc))

    from ipl_intelligence.matchcentre.analysis import MatchNotFound as WorldMatchNotFound
    from ipl_intelligence.matchcentre.db import WorldDataNotReady

    @app.exception_handler(WorldMatchNotFound)
    async def _world_match_not_found(request: Request, exc: WorldMatchNotFound) -> JSONResponse:
        return _error_response(404, "not_found", f"No international match with id {exc} in the dataset.")

    @app.exception_handler(WorldDataNotReady)
    async def _world_not_ready(request: Request, exc: WorldDataNotReady) -> JSONResponse:
        return _error_response(503, "data_not_ready", str(exc))

    @app.exception_handler(StoryError)
    async def _story_error(request: Request, exc: StoryError) -> JSONResponse:
        code = "ambiguous" if exc.candidates else "unsupported"
        candidates = [EntityHit(id=c, display_name=c) for c in exc.candidates]
        return _error_response(409 if exc.candidates else 422, code, exc.message, candidates)

    @app.exception_handler(InvestigationError)
    async def _investigation_error(request: Request, exc: InvestigationError) -> JSONResponse:
        code = "ambiguous" if exc.candidates else "unsupported"
        candidates = [EntityHit(id=c, display_name=c) for c in exc.candidates]
        return _error_response(409 if exc.candidates else 422, code, exc.message, candidates)

    @app.exception_handler(DnaError)
    async def _dna_error(request: Request, exc: DnaError) -> JSONResponse:
        return _error_response(422, "unsupported", str(exc))

    @app.exception_handler(WeightProfileError)
    async def _weight_profile_error(request: Request, exc: WeightProfileError) -> JSONResponse:
        return _error_response(422, "validation_error", str(exc))

    @app.exception_handler(AnalyticsDataNotReadyError)
    async def _data_not_ready(request: Request, exc: AnalyticsDataNotReadyError) -> JSONResponse:
        return _error_response(503, "data_not_ready", str(exc))

    @app.exception_handler(ValueError)
    async def _value_error(request: Request, exc: ValueError) -> JSONResponse:
        return _error_response(422, "validation_error", str(exc))

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error on %s", request.url.path)
        return _error_response(500, "internal_error", "An unexpected error occurred. Please try again.")
