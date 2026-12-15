from stitch.ogsi.model import OGFieldName, OGFieldDetailView
from stitch.api.v2.auth import require_auth, licensed_sources
from stitch.api.v2.typings import TokenClaims
from stitch.api.entities import (
    OGFieldQueryParams,
    PaginatedResponse,
    OGFieldFilterOptionsResponse,
)
from typing import Annotated
from stitch.api.db.config import UnitOfWorkDep
import stitch.api.db.og_field_resource_actions as resource_actions
from fastapi import APIRouter, Query, Depends

router = APIRouter(tags=["oil-gas-fields"])


@router.post("/")
def create_resource(): ...


@router.get("/")
async def query_resources(
    uow: UnitOfWorkDep,
    claims: Annotated[TokenClaims, Depends(require_auth())],
    params: Annotated[OGFieldQueryParams, Query()],
):
    items, total_count, options = await resource_actions.query(
        session=uow.session,
        params=params,
        licensed_sources=licensed_sources(claims),
    )
    return PaginatedResponse(
        items=items,
        total_count=total_count,
        page=params.page,
        page_size=params.page_size,
        filter_options=OGFieldFilterOptionsResponse.model_validate(options),
    )


@router.get("/{id}")
async def get_resource(
    id: int,
    claims: Annotated[TokenClaims, Depends(require_auth())],
    uow: UnitOfWorkDep,
) -> OGFieldDetailView:
    resource = await resource_actions.get(uow.session, id, licensed_sources(claims))


@router.put("/{id}")
def replace_resource(id: int): ...


@router.patch("/{id}")
def update_resource(id: int): ...


@router.get("/{id}/fields")
async def get_resource_attributes(id: int):
    pass


@router.get("/{id}/fields/{field}")
async def get_resource_attribute(id: int, field: OGFieldName):
    pass


@router.get("/{id}/fields/{field}/sources")
async def list_field_source_values(id: int, field: OGFieldName):
    pass


@router.put("/{id}/fields/{field}/sources")
async def set_resource_attribute_sources(id: int, field: OGFieldName):
    pass


@router.get("/{id}/suggest")
def get_attribute_suggestions(id: int): ...


@router.get("/{id}/sources")
def get_resources_sources(id: int): ...
