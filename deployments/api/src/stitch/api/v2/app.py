from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError
from starlette.status import (
    HTTP_400_BAD_REQUEST,
    HTTP_403_FORBIDDEN,
    HTTP_404_NOT_FOUND,
    HTTP_503_SERVICE_UNAVAILABLE,
)
from stitch.api.errors import (
    InvalidActionError,
    ResourceIntegrityError,
    ResourceNotFoundError,
    SourceIntegrityError,
    SourceNotFoundError,
    UnsupportedAccessError,
)

from stitch.api.routers.draft import (
    og_field_merge_router,
    og_field_router,
    og_field_source_router,
)
from stitch.api.routers.draft._util import error_response

_ERROR_STATUS: dict[type[Exception], int] = {
    InvalidActionError: HTTP_400_BAD_REQUEST,
    ResourceIntegrityError: HTTP_400_BAD_REQUEST,
    SourceIntegrityError: HTTP_400_BAD_REQUEST,
    ResourceNotFoundError: HTTP_404_NOT_FOUND,
    SourceNotFoundError: HTTP_404_NOT_FOUND,
    UnsupportedAccessError: HTTP_403_FORBIDDEN,
}


async def _domain_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=_ERROR_STATUS[type(exc)], content={"detail": str(exc)}
    )


async def _db_unavailable_handler(
    _request: Request, _exc: OperationalError
) -> JSONResponse:
    return JSONResponse(
        status_code=HTTP_503_SERVICE_UNAVAILABLE,
        content={"detail": "Database unavailable."},
    )


def create_v2_app() -> FastAPI:
    application = FastAPI(title="Stitch API", version="2")
    router = APIRouter(
        prefix="/oil-gas-fields",
        responses={
            401: error_response("Missing or invalid bearer token."),
            403: error_response("Insufficient permissions or source access."),
            503: error_response("Database unavailable."),
        },
    )
    router.include_router(og_field_source_router, prefix="/sources")
    router.include_router(og_field_merge_router, prefix="/merges")
    router.include_router(og_field_router)
    application.include_router(router)
    for error_type in _ERROR_STATUS:
        application.add_exception_handler(error_type, _domain_error_handler)
    application.add_exception_handler(OperationalError, _db_unavailable_handler)
    return application
