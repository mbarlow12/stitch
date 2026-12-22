"""The interface between v2's route handlers and the database.

Handlers depend on ``PersistenceDep`` and never see a session. All of a
request's repositories share one unit of work, which commits when the handler
returns and rolls back if it raises.
"""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends
from stitch.api.db.config import UnitOfWork, UnitOfWorkDep

from .sqlalchemy import (
    SQLAlchemyMergeRepository,
    SQLAlchemyResourceRepository,
    SQLAlchemySourceRepository,
)
from .typings import MergeRepository, ResourceRepository, SourceRepository


@dataclass(frozen=True)
class OilGasFieldPersistence:
    resources: ResourceRepository
    sources: SourceRepository
    merges: MergeRepository
    _uow: UnitOfWork

    async def release(self) -> None:
        """Discard uncommitted work and free the database connection.

        Call before slow non-database work, so other requests aren't blocked.
        """
        await self._uow.rollback()


async def get_persistence(uow: UnitOfWorkDep) -> OilGasFieldPersistence:
    return OilGasFieldPersistence(
        resources=SQLAlchemyResourceRepository(uow.session),
        sources=SQLAlchemySourceRepository(uow.session),
        merges=SQLAlchemyMergeRepository(uow.session),
        _uow=uow,
    )


PersistenceDep = Annotated[OilGasFieldPersistence, Depends(get_persistence)]
