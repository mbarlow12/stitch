import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from stitch.api.entities import OGFieldQueryParams
from stitch.api.errors import (
    InvalidActionError,
    ResourceNotFoundError,
    SourceIntegrityError,
    SourceNotFoundError,
    UnsupportedAccessError,
)
from stitch.api.v2.entities import MergeCreate, MergeDeny, SourceAdditions
from stitch.api.v2.ogsi.visibility import Visibility
from stitch.api.v2.persistence.repositories import OilGasFieldPersistence_
from stitch.api.v2.persistence.tables import MergeCandidate
from stitch.api.v2.typings import AuthenticatedUser, TokenClaims
from stitch.ogsi.model import GemSource
from tests.utils import make_source_record

from .read_model.postgres import requires_postgres
from .v2_dataset import BLANK

pytestmark = [pytest.mark.anyio, requires_postgres]

GEM: frozenset[Visibility] = frozenset({"gem"})
GEM_WM: frozenset[Visibility] = frozenset({"gem", "wm"})
ALL: frozenset[Visibility] = frozenset({"gem", "wm", "ccr"})
USER = AuthenticatedUser(id=1, sub="test|user-1", claims=TokenClaims(sub="test|user-1"))


@pytest.fixture
def persistence(v2_session: AsyncSession) -> OilGasFieldPersistence_:
    return OilGasFieldPersistence_(v2_session)


def gem(name: str, **values) -> GemSource:
    record = make_source_record()
    return GemSource(name=name, country="NOR", source_record=record, **values)


async def propose(persistence: OilGasFieldPersistence_, *resource_ids: int) -> int:
    request = MergeCreate(resource_ids=list(resource_ids))
    return await persistence.merges.create(USER, request, ALL)


async def add_resource(persistence: OilGasFieldPersistence_, name: str) -> int:
    request = SourceAdditions(source_data=[gem(name)])
    return await persistence.resources.create(USER, request, ALL)


@pytest.mark.parametrize(
    ("visibility", "names"),
    [
        (GEM, ["Alpha"]),
        (GEM_WM, ["Bravo", "Alpha"]),
        (ALL, ["Charlie", "Bravo", "Alpha"]),
    ],
)
async def test_resource_shows_only_visible_sources(persistence, visibility, names):
    detail = await persistence.resources.get(1, visibility)
    assert detail.data.name == names[0]
    assert [value.value for value in detail.priorities["name"]] == names
    assert {source.source for source in detail.source_data} == visibility
    page = await persistence.resources.query(OGFieldQueryParams(id=1), visibility)
    assert [item.data for item in page.items] == [detail.data]
    assert page.items[0].provenance == detail.provenance


async def test_override_means_the_order_differs_from_the_default(persistence):
    stored = (await persistence.resources.get(1, ALL)).priorities["name"]
    assert [value.source_id for value in stored] == [3, 2, 1]
    assert all(value.is_override for value in stored)
    await persistence.set_source_priority(1, USER, "name", [2, 3, 1], ALL)
    default = (await persistence.resources.get(1, ALL)).priorities["name"]
    assert not any(value.is_override for value in default)


async def test_merged_and_missing_resources(persistence):
    await propose(persistence, 1, BLANK)
    merged = await persistence.approve_merge(USER, [1, BLANK])
    detail = await persistence.resources.get(BLANK, ALL)
    assert (detail.id, detail.requested_resource_id) == (merged, BLANK)
    with pytest.raises(ResourceNotFoundError):
        await persistence.resources.get(404, ALL)


@pytest.mark.parametrize("visibility", [frozenset(), frozenset({"wm"})])
async def test_lists_need_a_supported_visibility_set(persistence, visibility):
    with pytest.raises(UnsupportedAccessError):
        await persistence.resources.query(OGFieldQueryParams(), visibility)
    with pytest.raises(UnsupportedAccessError):
        await persistence.sources.query(OGFieldQueryParams(), visibility)


async def test_only_visible_sources_can_be_added(persistence):
    for hidden in (2, 404):
        with pytest.raises(SourceNotFoundError):
            await persistence.add_sources(BLANK, USER, [1, hidden], GEM)
    with pytest.raises(SourceIntegrityError):
        await persistence.add_sources(BLANK, USER, [gem("Kilo", id=5)], ALL)
    await persistence.add_sources(BLANK, USER, [1, 2, gem("Kilo")], ALL)
    detail = await persistence.resources.get(BLANK, ALL)
    assert [value.value for value in detail.priorities["name"]] == [
        "Bravo",
        "Alpha",
        "Kilo",
    ]


async def test_merge_comparison_uses_visible_values(persistence):
    id = await propose(persistence, 1, 5)
    detail = await persistence.merges.get(id, GEM)
    compare = {field.field: field for field in detail.compare}
    assert detail.name == "Alpha"
    assert compare["name"].status == "different"
    assert [value.source_id for value in compare["name"].values] == [1, 9, 10]
    assert compare["basin"].status == "match"
    assert compare["basin"].values == []


async def test_a_group_can_be_proposed_once(persistence):
    id = await propose(persistence, 5, 1)
    with pytest.raises(InvalidActionError, match="already exists"):
        await propose(persistence, 1, 5)
    deny = MergeDeny(status="DENIED")
    await persistence.merges.update(id, USER, deny, ALL)
    with pytest.raises(InvalidActionError, match="not pending"):
        await persistence.merges.update(id, USER, deny, ALL)
    with pytest.raises(InvalidActionError, match="No pending"):
        await persistence.approve_merge(USER, [1, 5])


async def test_approval_updates_other_pending_merges(persistence, v2_session):
    other = await add_resource(persistence, "Kilo")
    approved = await propose(persistence, 1, 5)
    contained = await propose(persistence, 1, 5, BLANK)
    kept = await propose(persistence, 1, other)
    await propose(persistence, 5, other)  # repeats `kept` once merged
    unrelated = await propose(persistence, BLANK, other)
    merged = await persistence.approve_merge(USER, [1, 5], "Same field")

    candidate = MergeCandidate
    stored = await v2_session.execute(
        select(candidate.id, candidate.resource_ids, candidate.status).order_by(
            candidate.id
        )
    )
    assert [tuple(row) for row in stored] == [
        (approved, [1, 5], "APPROVED"),
        (contained, [BLANK, merged], "PENDING"),
        (kept, [other, merged], "PENDING"),
        (unrelated, [BLANK, other], "PENDING"),
    ]
    detail = await persistence.merges.get(approved, ALL)
    assert (detail.review_notes, detail.reviewed_by_id) == ("Same field", 1)


async def test_suggestions_join_matches_and_respect_denials(persistence):
    a, b, c = [await add_resource(persistence, "Kilo") for _ in range(3)]
    d = await add_resource(persistence, "Lima")
    await persistence.add_sources(c, USER, [gem(" lima ")], ALL)
    assert await persistence.suggest_merges(ALL) == [[a, b, c, d]]

    denied = await propose(persistence, a, c)
    await persistence.merges.update(denied, USER, MergeDeny(status="DENIED"), ALL)
    assert await persistence.suggest_merges(ALL) == [[a, b, d]]
    await propose(persistence, a, b, d)
    assert await persistence.suggest_merges(ALL) == []
