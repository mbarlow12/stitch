from collections.abc import AsyncIterator, Iterator

import pytest
from sqlalchemy import Engine
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from stitch.api.v2.persistence.state import rebuild_state

from .v2_dataset import seed, v2_schema


@pytest.fixture(scope="module")
def v2_engine() -> Iterator[Engine]:
    with v2_schema() as engine:
        with Session(engine) as session, session.begin():
            seed(session)
        yield engine


@pytest.fixture
async def v2_session(v2_engine: Engine) -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(v2_engine.url, poolclass=NullPool)
    async with AsyncSession(engine) as session:
        await rebuild_state(session)
        yield session
    await engine.dispose()
