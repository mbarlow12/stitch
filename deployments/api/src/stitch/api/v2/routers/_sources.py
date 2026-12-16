from typing import Annotated

from fastapi import APIRouter, Depends, Query
from stitch.api.entities import OGFieldQueryParams
from stitch.api.v2.auth import require_auth, require_user
from stitch.api.v2.entities import SourcePaginatedResponse
from stitch.api.v2.ogsi.visibility import visible_values
from stitch.api.v2.permissions import SOURCE_READ_ANY, SOURCE_WRITE
from stitch.api.v2.persistence import PersistenceDep
from stitch.api.v2.typings import AuthenticatedUser, TokenClaims
from stitch.ogsi.model import OGFieldSource, OGFieldSourceView

from ._util import error_response

router = APIRouter(tags=["sources"])

SourceReader = Annotated[TokenClaims, Depends(require_auth(SOURCE_READ_ANY))]


@router.post("/")
async def create_source(
    source: OGFieldSource,
    persistence: PersistenceDep,
    user: Annotated[AuthenticatedUser, Depends(require_user(SOURCE_WRITE))],
) -> OGFieldSourceView:
    return await persistence.sources.create(user, source)


@router.get("/")
async def query_sources(
    persistence: PersistenceDep,
    claims: SourceReader,
    params: Annotated[OGFieldQueryParams, Query()],
) -> SourcePaginatedResponse:
    return await persistence.sources.query(params, visible_values(claims))


@router.get(
    "/{id}",
    responses={404: error_response("Source not found or not visible to the caller.")},
)
async def get_source_by_id(
    id: int,
    persistence: PersistenceDep,
    claims: SourceReader,
    include_source_record: bool = False,
) -> OGFieldSourceView | OGFieldSource:
    return await persistence.sources.get(
        id, visible_values(claims), include_source_record=include_source_record
    )
