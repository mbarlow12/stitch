from typing import Annotated

from fastapi import APIRouter, Depends, Query

from stitch.api.db import og_field_source_actions as source_actions
from stitch.api.db.config import UnitOfWorkDep
from stitch.api.db.utils import OG_FIELD_SOURCE_VIEW_ADAPTER
from stitch.api.entities import OGFieldFilterOptionsResponse, OGFieldQueryParams
from stitch.api.v2.auth import require_auth, require_user
from stitch.api.v2.entities import SearchPage
from stitch.api.v2.ogsi.visibility import visible_values
from stitch.api.v2.permissions import SOURCE_READ_ANY, SOURCE_WRITE
from stitch.api.v2.typings import AuthenticatedUser, TokenClaims
from stitch.ogsi.model import OGFieldSource, OGFieldSourceView

router = APIRouter(tags=["oil_gas_fields_sources"])

SourceReader = Annotated[TokenClaims, Depends(require_auth(SOURCE_READ_ANY))]


@router.post("/")
async def create_source(
    source: OGFieldSource,
    uow: UnitOfWorkDep,
    user: Annotated[AuthenticatedUser, Depends(require_user(SOURCE_WRITE))],
) -> OGFieldSourceView:
    saved = await source_actions.create_source(uow.session, user, source)
    return OG_FIELD_SOURCE_VIEW_ADAPTER.validate_python(saved)


@router.get("/")
async def query_sources(
    uow: UnitOfWorkDep,
    claims: SourceReader,
    params: Annotated[OGFieldQueryParams, Query()],
) -> SearchPage[OGFieldSourceView]:
    items, total, options = await source_actions.search_sources(
        uow.session, params, visible_values(claims)
    )
    return SearchPage(
        items=[OG_FIELD_SOURCE_VIEW_ADAPTER.validate_python(item) for item in items],
        total_count=total,
        page=params.page,
        page_size=params.page_size,
        filter_options=OGFieldFilterOptionsResponse.model_validate(options),
    )


@router.get("/{id}")
async def get_source_by_id(
    id: int,
    uow: UnitOfWorkDep,
    claims: SourceReader,
    include_source_record: bool = False,
) -> OGFieldSourceView | OGFieldSource:
    source = await source_actions.get_source(uow.session, id, visible_values(claims))
    if include_source_record:
        return source
    return OG_FIELD_SOURCE_VIEW_ADAPTER.validate_python(source)
