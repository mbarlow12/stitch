from collections.abc import AsyncIterator, Callable, Collection, Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from stitch.api.db.config import get_session_factory
from stitch.api.db.model import UserModel
from stitch.api.v2.app import create_v2_app
from stitch.api.v2.auth import StaticAuthProvider, get_auth_provider
from stitch.api.v2.entities import Merge
from stitch.api.v2.permissions import ALL_PERMISSIONS, SOURCE_WRITE
from stitch.api.v2.persistence import get_persistence, get_persistence_
from stitch.api.v2.typings import TokenClaims
from stitch.ogsi.model import SOURCE_PRIORITY
from tests.db.read_model.postgres import requires_postgres
from tests.db.v2_dataset import CCR, PUBLIC, WM, seed_access, v2_schema

pytestmark = pytest.mark.anyio


type SessionFactory = async_sessionmaker[AsyncSession]


@pytest.fixture
async def current_tables(
    integration_session_factory: SessionFactory, test_user_model: UserModel
) -> SessionFactory:
    async with integration_session_factory.begin() as session:
        session.add(test_user_model)
    return integration_session_factory


@pytest.fixture
def v2_tables() -> Iterator[SessionFactory]:
    visibilities = {"wm": WM, "ccr": CCR}
    datasets = [
        {
            "id": rank,
            "key": key,
            "visibility_id": visibilities.get(key, PUBLIC),
            "default_priority": rank,
        }
        for rank, key in enumerate(SOURCE_PRIORITY, start=1)
    ]
    with v2_schema() as engine:
        with Session(engine) as session, session.begin():
            seed_access(session, datasets)
        yield async_sessionmaker(
            create_async_engine(engine.url, poolclass=NullPool), expire_on_commit=False
        )


@pytest.fixture(params=["current", pytest.param("v2", marks=requires_postgres)])
def draft_app(
    request: pytest.FixtureRequest, current_tables: SessionFactory
) -> FastAPI:
    app = create_v2_app()
    session_factory = current_tables
    if request.param == "v2":
        session_factory = request.getfixturevalue("v2_tables")
        app.dependency_overrides[get_persistence] = get_persistence_
    app.dependency_overrides[get_session_factory] = lambda: session_factory
    return app


@pytest.fixture
def grant(draft_app: FastAPI) -> Callable[[Collection[str]], None]:
    def _grant(permissions: Collection[str]) -> None:
        claims = TokenClaims(sub="test|user-1", permissions=frozenset(permissions))
        provider = StaticAuthProvider(claims)
        draft_app.dependency_overrides[get_auth_provider] = lambda: provider

    return _grant


@pytest.fixture
async def client(
    draft_app: FastAPI, grant: Callable[[Collection[str]], None]
) -> AsyncIterator[AsyncClient]:
    grant(ALL_PERMISSIONS)
    async with AsyncClient(
        transport=ASGITransport(app=draft_app),
        base_url="http://test/oil-gas-fields",
    ) as client:
        yield client


def source(key: str, name: str, **values: Any) -> dict[str, Any]:
    record = {"observed_at": "2026-01-01T00:00:00Z", "producer": "test", "payload": {}}
    return {
        "source": key,
        "name": name,
        "country": "SAU",
        "source_record": record,
        **values,
    }


async def send(client: AsyncClient, method: str, path: str, body: Any = None) -> Any:
    response = await client.request(method, path, json=body)
    assert response.status_code == 200, response.text
    return response.json()


async def create_resource(client: AsyncClient, *sources: int | dict[str, Any]) -> int:
    created = await send(client, "POST", "/", {"source_data": list(sources)})
    return created["id"]


def ranked(detail: dict[str, Any], field: str) -> list[int]:
    return [value["source_id"] for value in detail["priorities"][field]]


async def test_resource_is_created_from_new_and_existing_sources(client):
    existing = await send(client, "POST", "/sources/", source("gem", "Ghawar"))
    body = {"source_data": [existing["id"], source("rmi", "Ghawar North")]}
    created = await send(client, "POST", "/", body)

    assert created["data"]["name"] == "Ghawar North"
    assert {item["source"] for item in created["source_data"]} == {"gem", "rmi"}
    assert await send(client, "GET", f"/{created['id']}") == created
    listed = await send(client, "GET", "/")
    assert [item["id"] for item in listed["items"]] == [created["id"]]


async def test_adding_sources_and_setting_priority(client):
    id = await create_resource(client, source("gem", "Ghawar"))
    body = {"source_data": [source("rmi", "Ghawar North")]}
    attached = await send(client, "POST", f"/{id}/sources", body)
    assert attached == await send(client, "GET", f"/{id}/sources")
    assert len(attached["source_data"]) == 2

    body = {"source_data": [source("wm", "Ghawar South")]}
    detail = await send(client, "PATCH", f"/{id}", body)
    assert len(detail["source_data"]) == 3

    ids = {item["source"]: item["id"] for item in detail["source_data"]}
    order = [ids["wm"], ids["gem"], ids["rmi"]]
    body = {"field": "name", "ordered_source_pks": order}
    reordered = await send(client, "PATCH", f"/{id}", body)
    assert ranked(reordered, "name") == order
    assert reordered["data"]["name"] == "Ghawar South"
    assert ranked(reordered, "country") == ranked(detail, "country")


async def test_source_record_is_returned_only_on_request(client):
    created = await send(client, "POST", "/sources/", source("gem", "Ghawar"))
    assert "source_record" not in created
    url = f"/sources/{created['id']}"
    assert await send(client, "GET", url) == created
    full = await send(client, "GET", f"{url}?include_source_record=true")
    assert full["source_record"]["producer"] == "test"
    assert full | created == full


async def test_source_can_be_created_without_permission_to_read_it(client, grant):
    grant({SOURCE_WRITE})
    created = await send(client, "POST", "/sources/", source("wm", "Ghawar"))
    assert created["name"] == "Ghawar"
    assert (await client.get(f"/sources/{created['id']}")).status_code == 403


async def test_merge_is_replaced_denied_and_listed(client):
    a, b, c = [
        await create_resource(client, source("gem", name)) for name in ("A", "B", "C")
    ]
    merge = await send(client, "POST", f"/{a}/merges", {"resource_ids": [b]})
    assert merge.keys() == Merge.model_fields.keys()
    assert merge["resource_ids"] == [a, b]
    other = await send(client, "POST", "/merges/", {"resource_ids": [b, c]})

    url = f"/merges/{merge['id']}"
    replaced = await send(client, "PUT", url, {"resource_ids": [a, c]})
    assert replaced["resource_ids"] == [a, c]
    body = {"status": "DENIED", "review_notes": "Different fields"}
    denied = await send(client, "PATCH", url, body)
    assert denied.keys() == Merge.model_fields.keys()
    assert (denied["status"], denied["review_notes"]) == ("DENIED", "Different fields")

    detail = await send(client, "GET", url)
    assert detail["name"] == "A"
    assert (detail["status"], detail["resource_ids"]) == ("DENIED", [a, c])
    listed = await send(client, "GET", "/merges/")
    assert {item["id"] for item in listed["items"]} == {merge["id"], other["id"]}
    assert listed["status_counts"] == {"PENDING": 1, "APPROVED": 0, "DENIED": 1}
    related = await send(client, "GET", f"/{b}/merges")
    assert [item["id"] for item in related["items"]] == [other["id"]]


async def test_approving_a_merge_creates_the_merged_resource(client):
    a = await create_resource(client, source("gem", "A"))
    b = await create_resource(client, source("rmi", "B"))
    merge = await send(client, "POST", "/merges/", {"resource_ids": [a, b]})
    approval = {"constituents": [b, a], "review_notes": "Same field"}
    merged = await send(client, "POST", "/", approval)

    assert merged["data"]["name"] == "B"
    assert len(merged["source_data"]) == 2
    old = await send(client, "GET", f"/{a}")
    assert (old["id"], old["requested_resource_id"]) == (merged["id"], a)
    detail = await send(client, "GET", f"/merges/{merge['id']}")
    assert (detail["status"], detail["review_notes"]) == ("APPROVED", "Same field")
    assert (await client.post("/", json=approval)).status_code == 400


async def test_suggested_merges_leave_out_queued_groups(client):
    a, b, c, d = [
        await create_resource(client, source("gem", name))
        for name in ("A", "A", "B", "B")
    ]
    await send(client, "POST", "/merges/", {"resource_ids": [a, b]})
    suggested = await send(client, "GET", "/merges/suggest")
    assert suggested == {"match_groups": [[c, d]]}
