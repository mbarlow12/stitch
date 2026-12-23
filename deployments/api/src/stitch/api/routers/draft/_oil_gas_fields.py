from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from stitch.api import llm
from stitch.api.entities import (
    OGFieldResourceQueryParams,
)
from stitch.api.v2.auth import check_permissions, require_auth, require_user
from stitch.api.v2.entities import (
    FieldPriority,
    Merge,
    MergeApproval,
    MergeCreate,
    MergeList,
    MergeQueryParams,
    RelatedMergeCreate,
    ResourceDetail,
    ResourcePaginatedResponse,
    ResourceSources,
    SourceAdditions,
)
from stitch.api.v2.ogsi.visibility import SOURCE_READ_PERMISSIONS, visible_values
from stitch.api.v2.permissions import (
    MERGE_CANDIDATE_REVIEW,
    RESOURCE_READ,
    RESOURCE_WRITE,
    SERVICE_LLM_SUGGEST,
    SOURCE_WRITE,
)
from stitch.api.v2.persistence import PersistenceDep
from stitch.api.v2.typings import AuthenticatedUser, TokenClaims
from stitch.core.llm import (
    AzureResponsesError,
    FieldSuggestion,
    LLMConfigurationError,
    ModelOutputError,
    suggest_missing_field_values,
)

from ._util import Proposer, Reader, error_response

router = APIRouter(tags=["oil-gas-fields"])

ResourceReader = Annotated[TokenClaims, Depends(require_auth(RESOURCE_READ))]


@router.post(
    "/",
    responses={
        400: error_response("Invalid source additions or no eligible pending merge."),
        404: error_response("A constituent resource or visible source was not found."),
    },
)
async def create_resource(
    request: SourceAdditions | MergeApproval,
    user: Annotated[AuthenticatedUser, Depends(require_user())],
    persistence: PersistenceDep,
) -> ResourceDetail:
    visibility = visible_values(user.claims)
    if isinstance(request, MergeApproval):
        check_permissions(user.claims.permissions, [MERGE_CANDIDATE_REVIEW])
        resource_id = await persistence.approve_merge(
            user, request.constituents, request.review_notes
        )
    else:
        check_permissions(user.claims.permissions, [RESOURCE_WRITE])
        resource_id = await persistence.resources.create(user, request, visibility)
    return await persistence.resources.get(resource_id, visibility)


@router.get("/")
async def query_resources(
    persistence: PersistenceDep,
    claims: ResourceReader,
    params: Annotated[OGFieldResourceQueryParams, Query()],
) -> ResourcePaginatedResponse:
    return await persistence.resources.query(params, visible_values(claims))


@router.get(
    "/{id}",
    responses={
        400: error_response("The resource has no resolved view."),
        404: error_response(
            "Resource not found or its current ID could not be resolved."
        ),
    },
)
async def get_resource(
    id: int, claims: ResourceReader, persistence: PersistenceDep
) -> ResourceDetail:
    return await persistence.resources.get(id, visible_values(claims))


@router.patch(
    "/{id}",
    responses={
        400: error_response(
            "Invalid source additions, field priority order, or resource state."
        ),
        404: error_response("Resource or visible source not found."),
    },
)
async def update_resource(
    id: int,
    request: SourceAdditions | FieldPriority,
    user: Annotated[AuthenticatedUser, Depends(require_user(RESOURCE_WRITE))],
    persistence: PersistenceDep,
) -> ResourceDetail:
    visibility = visible_values(user.claims)
    if isinstance(request, FieldPriority):
        check_permissions(user.claims.permissions, SOURCE_READ_PERMISSIONS)
        await persistence.set_source_priority(
            id, user, request.field, request.ordered_source_pks, visibility
        )
    else:
        check_permissions(user.claims.permissions, [SOURCE_WRITE])
        await persistence.add_sources(id, user, request.source_data, visibility)
    return await persistence.resources.get(id, visibility)


@router.get("/{id}/merges")
async def get_resource_merges(
    id: int, claims: Reader, persistence: PersistenceDep
) -> MergeList:
    params = MergeQueryParams(resource_id=id)
    return await persistence.merges.query(params, visible_values(claims))


@router.post(
    "/{id}/merges",
    responses={
        400: error_response("Invalid or duplicate merge group."),
        404: error_response("A constituent resource was not found."),
    },
)
async def create_resource_merge(
    id: int, request: RelatedMergeCreate, user: Proposer, persistence: PersistenceDep
) -> Merge:
    group = MergeCreate(resource_ids=[id, *request.resource_ids])
    visibility = visible_values(user.claims)
    merge_id = await persistence.merges.create(user, group, visibility)
    return await persistence.merges.get(merge_id, visibility)


@router.get(
    "/{id}/suggest",
    responses={
        400: error_response("The resource has no resolved view."),
        404: error_response(
            "Resource not found or its current ID could not be resolved."
        ),
        502: error_response(
            "The suggestion provider failed or returned invalid output."
        ),
        503: error_response(
            "Database unavailable or suggestion service not configured."
        ),
    },
)
async def get_attribute_suggestions(
    id: int,
    persistence: PersistenceDep,
    claims: Annotated[
        TokenClaims, Depends(require_auth(RESOURCE_READ, SERVICE_LLM_SUGGEST))
    ],
    field: Annotated[list[llm.AllowedSuggestionField] | None, Query()] = None,
) -> list[FieldSuggestion]:
    try:
        context = await persistence.resources.get_suggestion_context(
            id, visible_values(claims)
        )
        return await suggest_missing_field_values(
            detail_view=context,
            resource_id=id,
            fields=field or llm.ALL_SUGGESTION_FIELDS,
        )
    except LLMConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (AzureResponsesError, ModelOutputError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get(
    "/{id}/sources",
    responses={
        400: error_response("The resource has no resolved view."),
        404: error_response(
            "Resource not found or its current ID could not be resolved."
        ),
    },
)
async def get_resource_sources(
    id: int, claims: ResourceReader, persistence: PersistenceDep
) -> ResourceSources:
    resource = await persistence.resources.get(id, visible_values(claims))
    return ResourceSources(source_data=resource.source_data)


@router.post(
    "/{id}/sources",
    responses={
        400: error_response("Invalid source additions or resource state."),
        404: error_response("Resource or visible source not found."),
    },
)
async def attach_sources(
    id: int,
    request: SourceAdditions,
    user: Annotated[
        AuthenticatedUser, Depends(require_user(RESOURCE_WRITE, SOURCE_WRITE))
    ],
    persistence: PersistenceDep,
) -> ResourceSources:
    visibility = visible_values(user.claims)
    await persistence.add_sources(id, user, request.source_data, visibility)
    resource = await persistence.resources.get(id, visibility)
    return ResourceSources(source_data=resource.source_data)
