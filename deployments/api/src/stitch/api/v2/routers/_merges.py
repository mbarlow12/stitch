from typing import Annotated

from fastapi import APIRouter, Depends

from stitch.api.db import link_actions, merge_candidate_actions as actions
from stitch.api.db.config import UnitOfWorkDep
from stitch.api.entities import MergeCandidateStatus
from stitch.api.v2.auth import require_auth, require_user
from stitch.api.v2.entities import (
    Merge,
    MergeCreate,
    MergeDeny,
    MergeDetail,
    MergeList,
    MergeListItem,
    MergeSuggestions,
    RelatedMergeCreate,
)
from stitch.api.v2.ogsi.visibility import visible_values
from stitch.api.v2.permissions import (
    MERGE_CANDIDATE_CREATE,
    MERGE_CANDIDATE_READ,
    MERGE_CANDIDATE_REVIEW,
)
from stitch.api.v2.typings import AuthenticatedUser, TokenClaims

router = APIRouter(tags=["oil_gas_fields_merges"])

Reader = Annotated[TokenClaims, Depends(require_auth(MERGE_CANDIDATE_READ))]
Proposer = Annotated[AuthenticatedUser, Depends(require_user(MERGE_CANDIDATE_CREATE))]
Reviewer = Annotated[AuthenticatedUser, Depends(require_user(MERGE_CANDIDATE_REVIEW))]


@router.post("/merges/")
async def create_merge(
    request: MergeCreate, user: Proposer, uow: UnitOfWorkDep
) -> Merge:
    created = await actions.create_merge_candidate(uow.session, user, request)
    return Merge.model_validate(created, from_attributes=True)


async def _list_merges(
    claims: TokenClaims, uow: UnitOfWorkDep, resource_id: int | None = None
) -> MergeList:
    candidates = await actions.all_merge_candidates(
        uow.session, visible_values(claims), resource_id
    )
    counts = dict.fromkeys(MergeCandidateStatus, 0)
    items = []
    for candidate in candidates:
        counts[candidate.status] += 1
        items.append(MergeListItem.model_validate(candidate, from_attributes=True))
    return MergeList(items=items, status_counts=counts)


@router.get("/merges/")
async def query_merges(claims: Reader, uow: UnitOfWorkDep) -> MergeList:
    return await _list_merges(claims, uow)


@router.get("/merges/suggest")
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


@router.get("/merges/{id}")
async def get_merge_by_id(id: int, claims: Reader, uow: UnitOfWorkDep) -> MergeDetail:
    detail = await actions.get_merge_candidate(uow.session, id, visible_values(claims))
    return MergeDetail.model_validate(detail, from_attributes=True)


@router.put("/merges/{id}")
async def replace_merge(
    id: int, request: MergeCreate, user: Reviewer, uow: UnitOfWorkDep
) -> Merge:
    updated = await actions.replace_merge_candidate(uow.session, user, id, request)
    return Merge.model_validate(updated, from_attributes=True)


@router.patch("/merges/{id}")
async def update_merge(
    id: int, request: MergeDeny, user: Reviewer, uow: UnitOfWorkDep
) -> Merge:
    denied = await actions.deny_merge_candidate(uow.session, user, id, request)
    return Merge.model_validate(denied, from_attributes=True)


@router.get("/{id}/merges")
async def get_resource_merges(id: int, claims: Reader, uow: UnitOfWorkDep) -> MergeList:
    return await _list_merges(claims, uow, id)


@router.post("/{id}/merges")
async def create_resource_merge(
    id: int, request: RelatedMergeCreate, user: Proposer, uow: UnitOfWorkDep
) -> Merge:
    group = MergeCreate(resource_ids=[id, *request.resource_ids])
    return await create_merge(group, user, uow)
