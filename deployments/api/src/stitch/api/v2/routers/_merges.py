from typing import Annotated

from fastapi import APIRouter, Depends

from stitch.api.db import link_actions, merge_candidate_actions as actions
from stitch.api.db.config import UnitOfWorkDep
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
from stitch.api.v2.typings import TokenClaims
from ._util import _list_merges, Proposer, Reader, Reviewer

router = APIRouter(tags=["merges"])


@router.post("/")
async def create_merge(
    request: MergeCreate, user: Proposer, uow: UnitOfWorkDep
) -> Merge:
    created = await actions.create_merge_candidate(uow.session, user, request)
    return Merge.model_validate(created, from_attributes=True)


@router.get("/")
async def query_merges(claims: Reader, uow: UnitOfWorkDep) -> MergeList:
    return await _list_merges(claims, uow)


@router.get("/suggest")
async def get_merge_suggestions(
    claims: Annotated[TokenClaims, Depends(require_auth(MERGE_CANDIDATE_CREATE))],
    uow: UnitOfWorkDep,
) -> MergeSuggestions:
    groups = await link_actions.match(uow.session, visible_values(claims))
    existing = await actions.existing_candidate_resource_sets(uow.session)
    return MergeSuggestions(
        match_groups=[
            list(group) for group in groups if frozenset(group) not in existing
        ]
    )


@router.get("/{id}")
async def get_merge_by_id(id: int, claims: Reader, uow: UnitOfWorkDep) -> MergeDetail:
    detail = await actions.get_merge_candidate(uow.session, id, visible_values(claims))
    return MergeDetail.model_validate(detail, from_attributes=True)


@router.put("/{id}")
async def replace_merge(
    id: int, request: MergeCreate, user: Reviewer, uow: UnitOfWorkDep
) -> Merge:
    updated = await actions.replace_merge_candidate(uow.session, user, id, request)
    return Merge.model_validate(updated, from_attributes=True)


@router.patch("/{id}")
async def update_merge(
    id: int, request: MergeDeny, user: Reviewer, uow: UnitOfWorkDep
) -> Merge:
    denied = await actions.deny_merge_candidate(uow.session, user, id, request)
    return Merge.model_validate(denied, from_attributes=True)
