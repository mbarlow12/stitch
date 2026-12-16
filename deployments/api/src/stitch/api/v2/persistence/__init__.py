from .errors import ResourceNotFoundError
from sqlalchemy.orm import selectinload
from sqlalchemy import select
from stitch.api.db.model import ResourceModel
from stitch.api.db.model.common import Base
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from stitch.api.db.config import SessionFactoryDep
from collections.abc import AsyncIterator, Callable
from fastapi import Request
from dataclasses import dataclass
from stitch.ogsi.model import OGFieldResource

from .typings import Repository


class BaseRepository[Entity, Key, Row: Base]:
    def __init__(
        self,
        session: AsyncSession,
        model: type[Row],
        to_entity: Callable[[Row], Entity],
        insert_values: Callable[[Entity], dict[str, object]],
    ) -> None:
        self._session = session
        self._model = model
        self._to_entity = to_entity
        self._insert_values = insert_values

    async def get(self, id: Key) -> Entity | None:
        row = await self._session.get(self._model, key)
        return self._to_entity(row) if row is not None else None


class OilGasFieldResourceRespository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def get(self, id: int) -> OGFieldResource | None:
        stmt = (
            select(ResourceModel)
            .options(selectinload(ResourceModel.memberships))
            .where(ResourceModel.id == id)
        )
        model = await self._session.scalar(stmt)
        if model is None:
            raise ResourceNotFoundError(
                f"No Resource with id `{id}` found.",
            )
        await self._session.refresh(model, ["memberships"])
        return await resource_model_to_entity(
            session, model, licensed_sources=licensed_sources
        )


class OilGasFieldSourceRespository: ...


class OilGasFieldMergeRepository: ...


@dataclass(frozen=True)
class OilGasFieldPersistence:
    resources: OilGasFieldResourceRespository


async def get_persistence(
    sessions: SessionFactoryDep,
) -> AsyncIterator[OilGasFieldPersistence]:
    async with sessions() as session, session.begin():
        yield OilGasFieldPersistence(
            resources=OilGasFieldResourceRespository(session=session)
        )
