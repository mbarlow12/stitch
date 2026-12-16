from stitch.api.entities import MergeCandidateStatus
from stitch.api.v2.permissions import (
    MERGE_CANDIDATE_READ,
    MERGE_CANDIDATE_CREATE,
    MERGE_CANDIDATE_REVIEW,
)
from fastapi import Depends
from stitch.api.v2.typings import AuthenticatedUser
from typing import Annotated
from stitch.api.v2.ogsi.visibility import visible_values
from stitch.api.v2.entities import MergeList, MergeListItem
from stitch.api.db.config import UnitOfWorkDep
from stitch.api.db import merge_candidate_actions as actions
from stitch.api.v2.auth import TokenClaims, require_auth, require_user

Reader = Annotated[TokenClaims, Depends(require_auth(MERGE_CANDIDATE_READ))]
Proposer = Annotated[AuthenticatedUser, Depends(require_user(MERGE_CANDIDATE_CREATE))]
Reviewer = Annotated[AuthenticatedUser, Depends(require_user(MERGE_CANDIDATE_REVIEW))]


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
