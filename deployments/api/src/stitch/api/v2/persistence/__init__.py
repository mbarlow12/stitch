from collections.abc import Sequence
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends
from stitch.api.db import link_actions
from stitch.api.db import merge_candidate_actions as merge_actions
from stitch.api.db import og_field_resource_actions as resource_actions
from stitch.api.db import og_field_source_actions as source_actions
from stitch.api.db.config import UnitOfWork, UnitOfWorkDep
from stitch.api.entities import MergeCandidateReviewRequest
from stitch.api.v2.ogsi.visibility import Visibility
from stitch.api.v2.typings import AuthenticatedUser
from stitch.ogsi.model import OGFieldName, OGFieldSource

from .repositories import (
    OilGasFieldPersistence_,
    SQLAlchemyMergeRepository_,
    SQLAlchemyResourceRepository_,
    SQLAlchemySourceRepository_,
)
from .sqlalchemy import (
    SQLAlchemyMergeRepository,
    SQLAlchemyResourceRepository,
    SQLAlchemySourceRepository,
)
from .typings import (
    MergeRepository,
    PersistenceLayer,
    ResourceRepository,
    SourceRepository,
)


@dataclass(frozen=True)
class OilGasFieldPersistence:
    resources: ResourceRepository
    sources: SourceRepository
    merges: MergeRepository
    _uow: UnitOfWork

    async def add_sources(
        self,
        resource_id: int,
        user: AuthenticatedUser,
        sources: Sequence[int | OGFieldSource],
        visibility: frozenset[Visibility],
    ) -> None:
        await source_actions.add_sources(
            self._uow.session, user, sources, visibility, resource_id
        )

    async def set_source_priority(
        self,
        resource_id: int,
        user: AuthenticatedUser,
        attribute: OGFieldName,
        source_ids: Sequence[int],
        visibility: frozenset[Visibility],
    ) -> None:
        await resource_actions.set_field_source_priority(
            self._uow.session, user, resource_id, attribute, source_ids, visibility
        )

    async def suggest_merges(
        self, visibility: frozenset[Visibility]
    ) -> list[list[int]]:
        session = self._uow.session
        groups = await link_actions.match(session, visibility)
        existing = await merge_actions.existing_candidate_resource_sets(session)
        return [list(group) for group in groups if frozenset(group) not in existing]

    async def approve_merge(
        self,
        user: AuthenticatedUser,
        resource_ids: Sequence[int],
        review_notes: str | None = None,
    ) -> int:
        session = self._uow.session
        candidate_id = await merge_actions.pending_candidate_id(session, resource_ids)
        approved = await merge_actions.approve_merge_candidate(
            session,
            user,
            candidate_id,
            MergeCandidateReviewRequest(review_notes=review_notes),
        )
        assert approved.merged_resource_id is not None
        return approved.merged_resource_id

    async def release(self) -> None:
        await self._uow.rollback()


async def get_persistence(
    uow: UnitOfWorkDep,
) -> PersistenceLayer[
    ResourceRepository,
    SourceRepository,
    MergeRepository,
    OGFieldSource,
    OGFieldName,
    frozenset[Visibility],
]:
    return OilGasFieldPersistence(
        resources=SQLAlchemyResourceRepository(uow.session),
        sources=SQLAlchemySourceRepository(uow.session),
        merges=SQLAlchemyMergeRepository(uow.session),
        _uow=uow,
    )


PersistenceDep = Annotated[OilGasFieldPersistence, Depends(get_persistence)]


async def get_persistence_(
    uow: UnitOfWorkDep,
) -> PersistenceLayer[
    SQLAlchemyResourceRepository_,
    SQLAlchemySourceRepository_,
    SQLAlchemyMergeRepository_,
    OGFieldSource,
    OGFieldName,
    frozenset[Visibility],
]:
    return OilGasFieldPersistence_(uow.session)
