from typing import Annotated

from fastapi import APIRouter, Depends
from stitch.api.v2.auth import require_auth
from stitch.api.v2.entities import (
    Merge,
    MergeCreate,
    MergeDeny,
    MergeDetail,
    MergeList,
    MergeQueryParams,
    MergeSuggestions,
)
from stitch.api.v2.ogsi.visibility import visible_values
from stitch.api.v2.permissions import (
    MERGE_CANDIDATE_CREATE,
)
from stitch.api.v2.persistence import PersistenceDep
from stitch.api.v2.typings import TokenClaims

from ._util import Proposer, Reader, Reviewer, error_response

router = APIRouter(tags=["merges"])


@router.post(
    "/",
    responses={
        400: error_response("Invalid or duplicate merge group."),
        404: error_response("A constituent resource was not found."),
    },
)
async def create_merge(
    request: MergeCreate, user: Proposer, persistence: PersistenceDep
) -> Merge:
    visibility = visible_values(user.claims)
    merge_id = await persistence.merges.create(user, request, visibility)
    return await persistence.merges.get(merge_id, visibility)


@router.get("/")
async def query_merges(claims: Reader, persistence: PersistenceDep) -> MergeList:
    return await persistence.merges.query(MergeQueryParams(), visible_values(claims))


@router.get("/suggest")
async def get_merge_suggestions(
    claims: Annotated[TokenClaims, Depends(require_auth(MERGE_CANDIDATE_CREATE))],
    persistence: PersistenceDep,
) -> MergeSuggestions:
    groups = await persistence.suggest_merges(visible_values(claims))
    return MergeSuggestions(match_groups=groups)


@router.get("/{id}", responses={404: error_response("Merge candidate not found.")})
async def get_merge_by_id(
    id: int, claims: Reader, persistence: PersistenceDep
) -> MergeDetail:
    return await persistence.merges.get(id, visible_values(claims))


@router.put(
    "/{id}",
    responses={
        400: error_response(
            "The candidate is no longer pending or the replacement group is invalid."
        ),
        404: error_response("Merge candidate or constituent resource not found."),
    },
)
async def replace_merge(
    id: int, request: MergeCreate, user: Reviewer, persistence: PersistenceDep
) -> Merge:
    visibility = visible_values(user.claims)
    await persistence.merges.update(id, user, request, visibility)
    return await persistence.merges.get(id, visibility)


@router.patch(
    "/{id}",
    responses={
        400: error_response("Only pending merge candidates can be denied."),
        404: error_response("Merge candidate not found."),
    },
)
async def update_merge(
    id: int, request: MergeDeny, user: Reviewer, persistence: PersistenceDep
) -> Merge:
    visibility = visible_values(user.claims)
    await persistence.merges.update(id, user, request, visibility)
    return await persistence.merges.get(id, visibility)
