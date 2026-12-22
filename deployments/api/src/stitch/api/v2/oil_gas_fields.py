"""v2 oil & gas field routes.

Routes are matched in declaration order and ``{id}`` matches any segment, so
the fixed paths (``/filter-options``, ``/sources``, ``/merges``...) must stay
above the ``/{id}`` routes at the bottom of this file.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from stitch.api.auth import (
    AuthenticatedUser,
    TokenClaims,
    licensed_sources,
    require_auth,
    require_user,
)
from stitch.api.auth.permissions import (
    MERGE_CANDIDATE_CREATE,
    MERGE_CANDIDATE_READ,
    MERGE_CANDIDATE_REVIEW,
    RESOURCE_READ,
    RESOURCE_WRITE,
    SOURCE_READ_ANY,
    SOURCE_READ_PERMISSIONS,
    SOURCE_WRITE,
    SERVICE_LLM_SUGGEST,
)
from stitch.api.entities import (
    MergeCandidateCreateRequest,
    MergeCandidateDetailView,
    MergeCandidatePage,
    MergeCandidateQueryParams,
    MergeCandidateView,
    MergeReviewRequest,
    MergesCreatedResponse,
    MergeSuggestions,
    OGFieldFilterOptionsResponse,
    OGFieldFilterParams,
    OGFieldQueryParams,
    PaginatedResponse,
    SetFieldPriorityRequest,
)
from stitch.api.llm import FieldSuggestionRequest
from stitch.api.v2.persistence import PersistenceDep
from stitch.core.llm import (
    AzureResponsesError,
    FieldSuggestion,
    LLMConfigurationError,
    ModelOutputError,
    suggest_missing_field_values,
)
from stitch.ogsi.model import (
    OGFieldDetailView,
    OGFieldListItemView,
    OGFieldName,
    OGFieldResource,
    OGFieldResourceView,
    OGFieldSource,
    OGFieldSourceValueView,
    OGFieldSourceView,
)

router = APIRouter(prefix="/oil-gas-fields", tags=["oil_gas_fields"])


@router.get("")
async def list_resources(
    *,
    persistence: PersistenceDep,
    user: Annotated[AuthenticatedUser, Depends(require_user(RESOURCE_READ))],
    params: Annotated[OGFieldQueryParams, Query()],
) -> PaginatedResponse[OGFieldListItemView]:
    return await persistence.resources.list_page(params, licensed_sources(user.claims))


@router.post("", response_model=OGFieldResourceView)
async def create_resource(
    *,
    persistence: PersistenceDep,
    user: Annotated[AuthenticatedUser, Depends(require_user(RESOURCE_WRITE))],
    resource_in: OGFieldResource,
) -> OGFieldResourceView:
    return await persistence.resources.create_resource(user, resource_in)


@router.get("/filter-options")
async def get_filter_options(
    *,
    persistence: PersistenceDep,
    user: Annotated[AuthenticatedUser, Depends(require_user())],
    params: Annotated[OGFieldFilterParams, Query()],
) -> OGFieldFilterOptionsResponse:
    return await persistence.resources.filter_options(
        params, licensed_sources(user.claims)
    )


@router.get("/sources")
async def list_sources(
    *,
    persistence: PersistenceDep,
    user: Annotated[AuthenticatedUser, Depends(require_user(SOURCE_READ_ANY))],
    params: Annotated[OGFieldQueryParams, Query()],
) -> PaginatedResponse[OGFieldSourceView]:
    return await persistence.sources.list_page(params, licensed_sources(user.claims))


@router.get("/sources/{id}")
async def get_source(
    *,
    persistence: PersistenceDep,
    user: Annotated[AuthenticatedUser, Depends(require_user(SOURCE_READ_ANY))],
    id: int,
) -> OGFieldSource:
    return await persistence.sources.get_record(id, licensed_sources(user.claims))


@router.get("/merges", response_model=MergeCandidatePage)
async def list_merges(
    *,
    persistence: PersistenceDep,
    user: Annotated[AuthenticatedUser, Depends(require_user(MERGE_CANDIDATE_READ))],
    params: Annotated[MergeCandidateQueryParams, Query()],
) -> MergeCandidatePage:
    return await persistence.merges.list_page(params, licensed_sources(user.claims))


@router.post("/merges")
async def create_merges(
    *,
    persistence: PersistenceDep,
    user: Annotated[AuthenticatedUser, Depends(require_user(MERGE_CANDIDATE_CREATE))],
    request: list[MergeCandidateCreateRequest],
) -> MergesCreatedResponse:
    """Queue one or more merges for review.

    A group that already has a merge (whatever its status) is skipped and
    returned in ``skipped``. Any other invalid group fails the whole request.
    """
    return await persistence.merges.create_many(user, request)


@router.get("/merges/suggest")
async def suggest_merges(
    *,
    persistence: PersistenceDep,
    user: Annotated[AuthenticatedUser, Depends(require_user(MERGE_CANDIDATE_CREATE))],
) -> MergeSuggestions:
    """Groups of likely duplicates that aren't queued yet. To queue them all,
    POST the groups to ``/merges``."""
    return await persistence.merges.suggest_groups(licensed_sources(user.claims))


@router.get("/merges/{id}", response_model=MergeCandidateDetailView)
async def get_merge(
    *,
    persistence: PersistenceDep,
    user: Annotated[AuthenticatedUser, Depends(require_user(MERGE_CANDIDATE_READ))],
    id: int,
) -> MergeCandidateDetailView:
    return await persistence.merges.get_detail(id, licensed_sources(user.claims))


@router.patch("/merges/{id}", response_model=MergeCandidateView)
async def review_merge(
    *,
    persistence: PersistenceDep,
    user: Annotated[AuthenticatedUser, Depends(require_user(MERGE_CANDIDATE_REVIEW))],
    id: int,
    request: MergeReviewRequest,
) -> MergeCandidateView:
    """Approve or deny a pending merge. Approving merges the resources."""
    return await persistence.merges.review(id, user, request)


# --- Routes under /{id} stay below every fixed path. ---


@router.get("/{id}", response_model=OGFieldDetailView)
async def get_resource(
    *,
    persistence: PersistenceDep,
    user: Annotated[AuthenticatedUser, Depends(require_user(RESOURCE_READ))],
    id: int,
) -> OGFieldDetailView:
    """The resource's detail view. A merged-away ``id`` returns the resource it
    was merged into, with ``requested_resource_id`` set to ``id``."""
    return await persistence.resources.get_detail(id, licensed_sources(user.claims))


@router.get("/{id}/sources")
async def list_resource_sources(
    *,
    persistence: PersistenceDep,
    user: Annotated[AuthenticatedUser, Depends(require_user(RESOURCE_READ))],
    id: int,
) -> list[OGFieldSource]:
    """The sources the caller can see on resource ``id`` (following merges)."""
    return await persistence.resources.list_sources(id, licensed_sources(user.claims))


@router.post("/{id}/sources", response_model=OGFieldSourceView)
async def create_resource_source(
    *,
    persistence: PersistenceDep,
    user: Annotated[
        AuthenticatedUser, Depends(require_user(RESOURCE_WRITE, SOURCE_WRITE))
    ],
    id: int,
    source: OGFieldSource,
) -> OGFieldSourceView:
    """Create a source and attach it to resource ``id``."""
    return await persistence.resources.create_source(id, user, source)


@router.post("/{id}/suggest")
async def suggest_field_values(
    *,
    persistence: PersistenceDep,
    claims: Annotated[
        TokenClaims, Depends(require_auth(RESOURCE_READ, SERVICE_LLM_SUGGEST))
    ],
    id: int,
    request: FieldSuggestionRequest,
) -> list[FieldSuggestion]:
    context = await persistence.resources.get_suggestion_context(
        id, licensed_sources(claims)
    )
    # LLM calls can be slow; release the DB connection so other requests aren't blocked.
    await persistence.release()

    try:
        return await suggest_missing_field_values(
            resource_id=id, detail_view=context, fields=request.fields
        )
    except LLMConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (AzureResponsesError, ModelOutputError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/{id}/fields/{field}/sources", response_model=list[OGFieldSourceValueView])
async def list_field_source_values(
    *,
    persistence: PersistenceDep,
    user: Annotated[AuthenticatedUser, Depends(require_user(RESOURCE_READ))],
    id: int,
    field: OGFieldName,
) -> list[OGFieldSourceValueView]:
    return await persistence.resources.list_field_values(
        id, field, licensed_sources(user.claims)
    )


# Requires read access to every source: reordering rewrites the field's whole
# ordering, including sources the caller might not see.
@router.put(
    "/{id}/fields/{field}/sources/priority",
    response_model=list[OGFieldSourceValueView],
)
async def set_field_source_priority(
    *,
    persistence: PersistenceDep,
    user: Annotated[
        AuthenticatedUser,
        Depends(require_user(RESOURCE_WRITE, *SOURCE_READ_PERMISSIONS)),
    ],
    id: int,
    field: OGFieldName,
    request: SetFieldPriorityRequest,
) -> list[OGFieldSourceValueView]:
    return await persistence.resources.reorder_field_values(
        id, user, field, request.ordered_source_pks, licensed_sources(user.claims)
    )
