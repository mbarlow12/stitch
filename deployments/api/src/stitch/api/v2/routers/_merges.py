from typing import Annotated

from fastapi import APIRouter, Depends
from stitch.api.v2.auth import require_auth
from stitch.api.v2.entities import (
    Merge,
    MergeCreate,
    MergeDeny,
    MergeDetail,
    MergeList,
    MergeSuggestions,
)
from stitch.api.v2.ogsi.visibility import visible_values
from stitch.api.v2.permissions import (
    MERGE_CANDIDATE_CREATE,
)
from stitch.api.v2.persistence import PersistenceDep
from stitch.api.v2.typings import TokenClaims

from ._util import Proposer, Reader, Reviewer

router = APIRouter(tags=["merges"])


@router.post("/")
async def create_merge(
    request: MergeCreate, user: Proposer, persistence: PersistenceDep
) -> Merge:
    return await persistence.merges.create(user, request)


@router.get("/")
async def query_merges(claims: Reader, persistence: PersistenceDep) -> MergeList:
    return await persistence.merges.list(visible_values(claims))


@router.get("/suggest")
async def get_merge_suggestions(
    claims: Annotated[TokenClaims, Depends(require_auth(MERGE_CANDIDATE_CREATE))],
    persistence: PersistenceDep,
) -> MergeSuggestions:
    return await persistence.merges.suggest(visible_values(claims))


@router.get("/{id}")
async def get_merge_by_id(
    id: int, claims: Reader, persistence: PersistenceDep
) -> MergeDetail:
    return await persistence.merges.get(id, visible_values(claims))


@router.put("/{id}")
async def replace_merge(
    id: int, request: MergeCreate, user: Reviewer, persistence: PersistenceDep
) -> Merge:
    return await persistence.merges.replace(id, user, request)


@router.patch("/{id}")
async def update_merge(
    id: int, request: MergeDeny, user: Reviewer, persistence: PersistenceDep
) -> Merge:
    return await persistence.merges.deny(id, user, request)
