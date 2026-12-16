from typing import Annotated, Any

from fastapi import Depends
from stitch.api.v2.auth import TokenClaims, require_auth, require_user
from stitch.api.v2.entities import ErrorResponse
from stitch.api.v2.permissions import (
    MERGE_CANDIDATE_CREATE,
    MERGE_CANDIDATE_READ,
    MERGE_CANDIDATE_REVIEW,
)
from stitch.api.v2.typings import AuthenticatedUser

Reader = Annotated[TokenClaims, Depends(require_auth(MERGE_CANDIDATE_READ))]
Proposer = Annotated[AuthenticatedUser, Depends(require_user(MERGE_CANDIDATE_CREATE))]
Reviewer = Annotated[AuthenticatedUser, Depends(require_user(MERGE_CANDIDATE_REVIEW))]


def error_response(description: str) -> dict[str, Any]:
    return {"model": ErrorResponse, "description": description}
