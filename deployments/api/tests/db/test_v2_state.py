from collections.abc import AsyncIterator
from typing import Any

import pytest
from sqlalchemy import Engine, delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from stitch.api.db.errors import (
    InvalidActionError,
    ResourceIntegrityError,
    ResourceNotFoundError,
)
from stitch.api.v2.persistence.queries import current_resource_id, select_candidates
from stitch.api.v2.persistence.state import rebuild_state
from stitch.api.v2.persistence.tables import (
    OilGasFieldPriority,
    OilGasFieldResource,
    OilGasFieldResourceState,
    OilGasFieldSource,
    User,
)
from stitch.api.v2.persistence.writes import (
    add_sources,
    create_sources,
    merge_resources,
    reorder_field,
)
from stitch.ogsi.model import GemSource, WoodMacSource
from stitch.ogsi.model.og_field import OilGasFieldBase, OilGasOwner
from tests.utils import make_source_record

from .read_model.postgres import requires_postgres
from .v2_dataset import BLANK, MERGED_AWAY, RESOLVED, SETS

pytestmark = [pytest.mark.anyio, requires_postgres]

USER = 2

type State = dict[tuple[int, int], tuple[dict[str, Any], dict[str, str]]]


@pytest.fixture
async def session(v2_engine: Engine) -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(v2_engine.url, poolclass=NullPool)
    async with AsyncSession(engine) as session:
        session.add(User(id=USER, sub="user-2", visibility_set_id=1))
        await rebuild_state(session)
        yield session
    await engine.dispose()


async def read_state(session: AsyncSession) -> State:
    rows = await session.execute(select(*OilGasFieldResourceState.__table__.columns))
    return {
        (row["visibility_set_id"], row["resource_id"]): (
            {
                field: row[field]
                for field in OilGasFieldBase.model_fields
                if row[field] is not None
            },
            row["provenance"],
        )
        for row in rows.mappings()
    }


async def check_state(session: AsyncSession) -> State:
    """Check that state equals the first visible candidate for every value."""
    resource = OilGasFieldResource
    current = select(resource.id).where(resource.merged_into_id.is_(None))
    ids = (await session.scalars(current)).all()
    expected: State = {(set_id, id_): ({}, {}) for set_id in SETS for id_ in ids}
    for set_id in SETS:
        candidates = await session.execute(select_candidates(set_id, ids))
        for row in candidates:
            values, provenance = expected[set_id, row.resource_id]
            values.setdefault(row.attribute, row.value)
            provenance.setdefault(row.attribute, row.source)
    state = await read_state(session)
    assert state == expected
    return state


async def read_priorities(
    session: AsyncSession, resource: int
) -> dict[str, list[tuple[int, int]]]:
    stored = OilGasFieldPriority
    rows = await session.execute(
        select(stored.attribute, stored.priority, stored.source_id)
        .where(stored.resource_id == resource)
        .order_by(stored.attribute, stored.priority)
    )
    priorities: dict[str, list[tuple[int, int]]] = {}
    for attribute, priority, source in rows:
        priorities.setdefault(attribute, []).append((priority, source))
    return priorities


async def test_new_sources_drop_blank_values_and_leave_state_alone(session):
    before = await read_state(session)
    record = make_source_record()
    owners = [OilGasOwner(name="Acme")]
    gem = GemSource(
        name="Kilo", country=None, basin="", owners=owners, source_record=record
    )
    wm = WoodMacSource(name=None, country="NOR", latitude=0, source_record=record)
    ids = await create_sources(session, USER, [gem, wm])
    source = OilGasFieldSource
    rows = await session.execute(
        select(source.id, source.attributes, source.created_by_id)
        .where(source.id.in_(ids))
        .order_by(source.id)
    )
    assert [tuple(row) for row in rows] == [
        (ids[0], {"name": "Kilo", "owners": [{"name": "Acme", "stake": None}]}, USER),
        (ids[1], {"country": "NOR", "latitude": 0}, USER),
    ]
    assert await read_state(session) == before


async def test_new_resource_gets_default_priorities(session):
    resource = await add_sources(session, USER, [1, 2, 3])
    assert await read_priorities(session, resource) == {
        "name": [(1, 2), (2, 3), (3, 1)],
        "country": [(1, 2), (2, 1)],
        "field_status": [(1, 2), (2, 3)],
        "discovery_year": [(1, 3), (2, 1)],
        "latitude": [(1, 3)],
    }
    state = await check_state(session)
    assert state[4, resource][0]["name"] == "Bravo"


async def test_added_sources_go_last(session):
    before = await read_priorities(session, 1)
    shared = await read_priorities(session, 5)
    assert await add_sources(session, USER, [9, 11], resource_id=1) == 1
    after = await read_priorities(session, 1)
    assert after == {
        "name": [*before["name"], (4, 11), (5, 9)],
        "country": [*before["country"], (3, 9)],
        "field_status": [*before["field_status"], (3, 11)],
        "discovery_year": [*before["discovery_year"], (3, 9)],
        "latitude": before["latitude"],
    }
    assert await read_priorities(session, 5) == shared
    await check_state(session)

    await add_sources(session, USER, [11, 11, 9], resource_id=1)
    assert await read_priorities(session, 1) == after
    await check_state(session)


async def test_added_source_fills_a_blank_resource(session):
    await add_sources(session, USER, [2], resource_id=BLANK)
    state = await check_state(session)
    assert state[1, BLANK] == state[3, BLANK] == ({}, {})
    assert state[2, BLANK][0]["name"] == "Bravo"


async def test_reorder_changes_only_sets_that_see_the_winner(session):
    before = await check_state(session)
    await reorder_field(session, USER, 1, "name", [2, 3, 1])
    after = await check_state(session)
    assert {key for key in before if before[key] != after[key]} == {(4, 1)}
    assert after[4, 1][0]["name"] == "Bravo"
    assert after[4, 1][1]["name"] == "wm"


@pytest.mark.parametrize("order", [[], [3, 2], [3, 2, 1, 9], [3, 2, 2], [3, 2, 1, 1]])
async def test_reorder_needs_each_source_once(session, order):
    before = await read_priorities(session, 1)
    with pytest.raises(InvalidActionError, match="exactly once"):
        await reorder_field(session, USER, 1, "name", order)
    assert await read_priorities(session, 1) == before


async def test_merge_combines_sources_in_default_order(session):
    await add_sources(session, USER, [1], resource_id=5)
    merged = await merge_resources(session, USER, [1, 5])
    assert await read_priorities(session, merged) == {
        "name": [(1, 2), (2, 11), (3, 3), (4, 1), (5, 9), (6, 10)],
        "country": [(1, 2), (2, 1), (3, 9), (4, 10)],
        "field_status": [(1, 2), (2, 11), (3, 3), (4, 12)],
        "discovery_year": [(1, 3), (2, 12), (3, 1), (4, 9)],
        "latitude": [(1, 3), (2, 10)],
    }
    state = await check_state(session)
    assert {resource for _, resource in state} == {BLANK, merged}


async def test_merging_twice_resolves_in_one_step(session):
    first = await merge_resources(session, USER, [1, 5])
    second = await merge_resources(session, USER, [first, BLANK])
    for old in (1, 5, MERGED_AWAY, BLANK, first):
        assert await session.scalar(current_resource_id(old)) == second
    state = await check_state(session)
    assert {resource for _, resource in state} == {second}


@pytest.mark.parametrize("resources", [[], [1], [1, 1]])
async def test_merge_needs_two_resources(session, resources):
    with pytest.raises(InvalidActionError, match="at least two"):
        await merge_resources(session, USER, resources)


@pytest.mark.parametrize(
    ("resource", "error"),
    [(MERGED_AWAY, ResourceIntegrityError), (404, ResourceNotFoundError)],
)
async def test_writes_need_a_current_resource(session, resource, error):
    with pytest.raises(error):
        await add_sources(session, USER, [1], resource_id=resource)
    with pytest.raises(error):
        await reorder_field(session, USER, resource, "name", [1])
    with pytest.raises(error):
        await merge_resources(session, USER, [1, resource])
    await check_state(session)


async def test_writes_record_who_changed_each_resource(session):
    await add_sources(session, USER, [9], resource_id=1)
    await reorder_field(session, USER, 5, "country", [10, 9])
    resource = OilGasFieldResource
    changed = select(resource.id).where(
        resource.last_updated_by_id == USER, resource.updated > resource.created
    )
    assert set(await session.scalars(changed)) == {1, 5}

    merged = await merge_resources(session, USER, [5, BLANK])
    assert set(await session.scalars(changed)) == {1, 5, BLANK, MERGED_AWAY}
    created_by = select(resource.created_by_id).where(resource.id == merged)
    assert await session.scalar(created_by) == USER


async def test_rebuild_repairs_state(session):
    correct = await check_state(session)
    assert correct.keys() == RESOLVED.keys() | {(set_id, BLANK) for set_id in SETS}
    state = OilGasFieldResourceState
    await session.execute(delete(state).where(state.resource_id == 1))
    await session.execute(
        update(state).where(state.resource_id == 5).values(name="Wrong", basin="Wrong")
    )
    assert await read_state(session) != correct
    for _ in range(2):
        await rebuild_state(session)
        assert await read_state(session) == correct
