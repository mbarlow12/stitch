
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
        await self._uow.rollback()


async def get_persistence(uow: UnitOfWorkDep) -> OilGasFieldPersistence:
    return OilGasFieldPersistence(
        resources=SQLAlchemyResourceRepository(uow.session),
        sources=SQLAlchemySourceRepository(uow.session),
        merges=SQLAlchemyMergeRepository(uow.session),
        _uow=uow,
    )


PersistenceDep = Annotated[OilGasFieldPersistence, Depends(get_persistence)]
