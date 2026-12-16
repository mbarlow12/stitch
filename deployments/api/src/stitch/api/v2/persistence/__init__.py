from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends
from stitch.api.db.config import SessionFactoryDep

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


async def get_persistence(
    sessions: SessionFactoryDep,
) -> AsyncIterator[OilGasFieldPersistence]:
    async with sessions.begin() as session:
        yield OilGasFieldPersistence(
            resources=SQLAlchemyResourceRepository(session),
            sources=SQLAlchemySourceRepository(session),
            merges=SQLAlchemyMergeRepository(session),
        )


PersistenceDep = Annotated[
    OilGasFieldPersistence, Depends(get_persistence, scope="function")
]
