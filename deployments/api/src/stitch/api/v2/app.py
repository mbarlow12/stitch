from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse

from stitch.api.db.errors import (
    InvalidActionError,
    ResourceIntegrityError,
    ResourceNotFoundError,
    SourceIntegrityError,
    SourceNotFoundError,
)

from .routers import og_field_router, og_field_source_router, og_field_merge_router

app = FastAPI()


@app.exception_handler(ResourceNotFoundError)
@app.exception_handler(SourceNotFoundError)
async def not_found(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(InvalidActionError)
@app.exception_handler(ResourceIntegrityError)
@app.exception_handler(SourceIntegrityError)
async def invalid_action(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})


_base_router = APIRouter(
    prefix="/oil-gas-fields",
    responses={404: {"description": "Not found"}},
)
_base_router.include_router(og_field_source_router, prefix="/sources")
_base_router.include_router(og_field_merge_router, prefix="/merges")
_base_router.include_router(og_field_router)

app.include_router(_base_router)

__all__ = ["app"]
