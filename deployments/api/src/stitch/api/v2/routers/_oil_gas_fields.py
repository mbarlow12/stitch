from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from stitch.api import llm
from stitch.api.db import merge_candidate_actions, og_field_source_actions
from stitch.api.db import og_field_resource_actions as resource_actions
from stitch.api.db.config import UnitOfWorkDep
from stitch.api.db.utils import resource_to_detail_view
from stitch.api.entities import (
    OGFieldFilterOptionsResponse,
    OGFieldResourceQueryParams,
)
from stitch.api.v2.auth import check_permissions, require_auth, require_user
from stitch.api.v2.entities import (
    FieldPriority,
    MergeApproval,
    ResourceDetail,
    ResourceSources,
    SearchPage,
    SourceAdditions,
    MergeList,
    RelatedMergeCreate,
    Merge,
    MergeCreate,
)
from stitch.api.v2.ogsi.visibility import SOURCE_READ_PERMISSIONS, visible_values
from stitch.api.v2.permissions import (
    MERGE_CANDIDATE_REVIEW,
    RESOURCE_READ,
    RESOURCE_WRITE,
    SERVICE_LLM_SUGGEST,
    SOURCE_WRITE,
)
from stitch.api.v2.typings import AuthenticatedUser, TokenClaims
from stitch.core.llm import (
    AzureResponsesError,
    FieldSuggestion,
    LLMConfigurationError,
    ModelOutputError,
)
from stitch.ogsi.model import OGFieldListItemView
from ._merges import create_merge
from ._util import _list_merges, Reader, Proposer

router = APIRouter(tags=["oil-gas-fields"])

ResourceReader = Annotated[TokenClaims, Depends(require_auth(RESOURCE_READ))]


@router.post("/")
async def create_resource(
    request: SourceAdditions | MergeApproval,
    user: Annotated[AuthenticatedUser, Depends(require_user())],
    uow: UnitOfWorkDep,
) -> ResourceDetail:
    if isinstance(request, MergeApproval):
        check_permissions(user.claims.permissions, [MERGE_CANDIDATE_REVIEW])
        candidate_id = await merge_candidate_actions.pending_candidate_id(
            uow.session, request.constituents
        )
        approved = await merge_candidate_actions.approve_merge_candidate(
            uow.session, user, candidate_id, request
        )
        assert approved.merged_resource_id is not None
        resource_id = approved.merged_resource_id
    else:
        check_permissions(user.claims.permissions, [RESOURCE_WRITE])
        resource_id = await og_field_source_actions.add_sources(
            uow.session, user, request.source_data, visible_values(user.claims)
        )
    return await get_resource(resource_id, user.claims, uow)


@router.get("/")
async def query_resources(
    uow: UnitOfWorkDep,
    claims: ResourceReader,
    params: Annotated[OGFieldResourceQueryParams, Query()],
) -> SearchPage[OGFieldListItemView]:
    visibility = visible_values(claims)
    items, total_count = await resource_actions.query(uow.session, params, visibility)
    options = await resource_actions.filter_options(uow.session, params, visibility)
    return SearchPage(
        items=items,
        total_count=total_count,
        page=params.page,
        page_size=params.page_size,
        filter_options=OGFieldFilterOptionsResponse.model_validate(options),
    )


@router.get("/{id}")
async def get_resource(
    id: int, claims: ResourceReader, uow: UnitOfWorkDep
) -> ResourceDetail:
    visibility = visible_values(claims)
    resource = await resource_actions.get_resolved(uow.session, id, visibility)
    detail = resource_to_detail_view(
        resource, requested_resource_id=id if resource.id != id else None
    )
    priorities = await resource_actions.field_priorities(
        uow.session, detail.id, visibility
    )
    return ResourceDetail(**detail.model_dump(), priorities=priorities)


@router.patch("/{id}")
async def update_resource(
    id: int,
    request: SourceAdditions | FieldPriority,
    user: Annotated[AuthenticatedUser, Depends(require_user(RESOURCE_WRITE))],
    uow: UnitOfWorkDep,
) -> ResourceDetail:
    visibility = visible_values(user.claims)
    if isinstance(request, FieldPriority):
        check_permissions(user.claims.permissions, SOURCE_READ_PERMISSIONS)
        await resource_actions.set_field_source_priority(
            session=uow.session,
            user=user,
            id=id,
            field=request.field,
            ordered_source_pks=request.ordered_source_pks,
            licensed_sources=visibility,
        )
    else:
        check_permissions(user.claims.permissions, [SOURCE_WRITE])
        await og_field_source_actions.add_sources(
            uow.session, user, request.source_data, visibility, id
        )
    return await get_resource(id, user.claims, uow)


@router.get("/{id}/merges")
async def get_resource_merges(id: int, claims: Reader, uow: UnitOfWorkDep) -> MergeList:
    return await _list_merges(claims, uow, id)


@router.post("/{id}/merges")
async def create_resource_merge(
    id: int, request: RelatedMergeCreate, user: Proposer, uow: UnitOfWorkDep
) -> Merge:
    group = MergeCreate(resource_ids=[id, *request.resource_ids])
    return await create_merge(group, user, uow)


@router.get("/{id}/suggest")
async def get_attribute_suggestions(
    id: int,
    uow: UnitOfWorkDep,
    claims: Annotated[
        TokenClaims, Depends(require_auth(RESOURCE_READ, SERVICE_LLM_SUGGEST))
    ],
    field: Annotated[list[llm.AllowedSuggestionField] | None, Query()] = None,
) -> list[FieldSuggestion]:
    try:
        return await llm.og_suggest_missing_field_values(
            session=uow.session,
            resource_id=id,
            fields=field or llm.ALL_SUGGESTION_FIELDS,
            licensed_sources=visible_values(claims),
        )
    except LLMConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (AzureResponsesError, ModelOutputError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/{id}/sources")
async def get_resource_sources(
    id: int, claims: ResourceReader, uow: UnitOfWorkDep
) -> ResourceSources:
    resource = await resource_actions.get_resolved(
        uow.session, id, visible_values(claims)
    )
    return ResourceSources(source_data=resource_to_detail_view(resource).source_data)


@router.post("/{id}/sources")
async def attach_sources(
    id: int,
    request: SourceAdditions,
    user: Annotated[
        AuthenticatedUser, Depends(require_user(RESOURCE_WRITE, SOURCE_WRITE))
    ],
    uow: UnitOfWorkDep,
) -> ResourceSources:
    await og_field_source_actions.add_sources(
        uow.session, user, request.source_data, visible_values(user.claims), id
    )
    return await get_resource_sources(id, user.claims, uow)
