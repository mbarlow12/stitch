import uuid
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, create_engine, func, insert, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from stitch.api.entities import OGFieldQueryParams
from stitch.api.v2.persistence.queries import (
    count_resources,
    count_sources,
    current_resource_id,
    resource_filter_options,
    select_candidates,
    select_merge_candidates,
    select_resources,
    select_sources,
    source_filter_options,
)
from stitch.api.v2.persistence.tables import (
    Base,
    MergeCandidate,
    OilGasFieldPriority,
    OilGasFieldResource,
    OilGasFieldResourceState,
    OilGasFieldSource,
    OilGasFieldSourceDataset,
    User,
    Visibility,
    VisibilitySet,
    oil_gas_field_source_memberships,
    visibility_set_members,
)

from .read_model.postgres import POSTGRES_URL, requires_postgres

pytestmark = requires_postgres

PUBLIC, WM, CCR = 1, 2, 3
VISIBILITIES = {PUBLIC: "public", WM: "wm", CCR: "ccr"}
SETS = {
    1: ("public", [PUBLIC]),
    2: ("public + wm", [PUBLIC, WM]),
    3: ("public + ccr", [PUBLIC, CCR]),
    4: ("public + wm + ccr", [PUBLIC, WM, CCR]),
}
DATASETS = {WM: "wm", CCR: "ccr", PUBLIC: "gem"}
SOURCES = {
    1: (PUBLIC, {"name": "Alpha", "country": "NOR", "discovery_year": 1999}),
    2: (WM, {"name": "Bravo", "country": "DNK", "field_status": "Producing"}),
    3: (
        CCR,
        {
            "name": "Charlie",
            "field_status": "Abandoned",
            "discovery_year": 2001,
            "latitude": 61.5,
        },
    ),
    9: (PUBLIC, {"name": "India", "country": "KEN", "discovery_year": 975}),
    10: (PUBLIC, {"name": "Juliet", "country": "KEN", "latitude": 2.5}),
    11: (WM, {"name": "India", "field_status": "Producing"}),
    12: (CCR, {"field_status": "Planned", "discovery_year": 1980}),
}
PRIORITIES = {
    1: {
        "name": [(1, 3), (2, 2), (3, 1)],
        "country": [(1, 1), (2, 2)],
        "field_status": [(1, 2), (2, 3)],
        "discovery_year": [(1, 3), (2, 1)],
        "latitude": [(1, 3)],
    },
    5: {
        "name": [(1, 11), (4, 10), (9, 9)],
        "country": [(2, 9), (5, 10)],
        "field_status": [(4, 12), (6, 11)],
        "discovery_year": [(3, 12), (7, 9)],
        "latitude": [(1, 10)],
    },
}
FIELDS = ("name", "country", "field_status", "discovery_year", "latitude")
RESOLVED = {
    (1, 1): ("Alpha", "NOR", None, 1999, None),
    (2, 1): ("Bravo", "NOR", "Producing", 1999, None),
    (3, 1): ("Charlie", "NOR", "Abandoned", 2001, 61.5),
    (4, 1): ("Charlie", "NOR", "Producing", 2001, 61.5),
    (1, 5): ("Juliet", "KEN", None, 975, 2.5),
    (2, 5): ("India", "KEN", "Producing", 975, 2.5),
    (3, 5): ("Juliet", "KEN", "Planned", 1980, 2.5),
    (4, 5): ("India", "KEN", "Planned", 1980, 2.5),
}
BLANK, MERGED_AWAY = 7, 8
AUDIT = {"created_by_id": 1, "last_updated_by_id": 1}


def seed(session: Session) -> None:
    def add(table, rows):
        session.execute(insert(table), rows)

    add(Visibility, [{"id": id_, "name": name} for id_, name in VISIBILITIES.items()])
    add(VisibilitySet, [{"id": id_, "name": name} for id_, (name, _) in SETS.items()])
    add(
        visibility_set_members,
        [
            {"visibility_set_id": set_id, "visibility_id": visibility}
            for set_id, (_, members) in SETS.items()
            for visibility in members
        ],
    )
    add(User, [{"id": 1, "sub": "user-1", "visibility_set_id": 1}])
    add(
        OilGasFieldSourceDataset,
        [
            {"id": id_, "key": key, "visibility_id": id_, "default_priority": rank}
            for rank, (id_, key) in enumerate(DATASETS.items(), start=1)
        ],
    )
    add(
        OilGasFieldSource,
        [
            {"id": id_, "dataset_id": dataset, "attributes": attributes, **AUDIT}
            for id_, (dataset, attributes) in SOURCES.items()
        ],
    )
    add(OilGasFieldResource, [{"id": id_, **AUDIT} for id_ in (*PRIORITIES, BLANK)])
    add(OilGasFieldResource, [{"id": MERGED_AWAY, "merged_into_id": 5, **AUDIT}])
    add(
        oil_gas_field_source_memberships,
        [
            {"resource_id": resource, "source_id": source}
            for resource, attributes in PRIORITIES.items()
            for source in {s for rows in attributes.values() for _, s in rows}
        ],
    )
    add(
        OilGasFieldPriority,
        [
            {
                "resource_id": resource,
                "attribute": attribute,
                "source_id": source,
                "priority": priority,
            }
            for resource, attributes in PRIORITIES.items()
            for attribute, rows in attributes.items()
            for priority, source in rows
        ],
    )
    blank_rows = {(set_id, BLANK): (None,) * len(FIELDS) for set_id in SETS}
    add(
        OilGasFieldResourceState,
        [
            {
                "visibility_set_id": set_id,
                "resource_id": resource,
                "provenance": {},
                **dict(zip(FIELDS, values, strict=True)),
            }
            for (set_id, resource), values in (RESOLVED | blank_rows).items()
        ],
    )


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    assert POSTGRES_URL is not None
    schema = f"v2_test_{uuid.uuid4().hex[:8]}"
    admin = create_engine(POSTGRES_URL)
    with admin.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(
        POSTGRES_URL, connect_args={"options": f"-csearch_path={schema}"}
    )
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as session, session.begin():
            seed(session)
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    with Session(engine) as session:
        yield session


def add_source_to_resource(session: Session, resource: int, source: int) -> None:
    session.execute(
        insert(oil_gas_field_source_memberships),
        [{"resource_id": resource, "source_id": source}],
    )


def add_priority(
    session: Session, resource: int, source: int, attribute: str, priority: int
) -> None:
    session.execute(
        insert(OilGasFieldPriority),
        [
            {
                "resource_id": resource,
                "source_id": source,
                "attribute": attribute,
                "priority": priority,
            }
        ],
    )


def test_schema_has_no_functions_or_triggers(session):
    here = "current_schema()::regnamespace"
    functions = f"SELECT count(*) FROM pg_proc WHERE pronamespace = {here}"
    triggers = (
        "SELECT count(*) FROM pg_trigger JOIN pg_class ON pg_class.oid = tgrelid"
        f" WHERE relnamespace = {here} AND NOT tgisinternal"
    )
    assert session.scalar(text(functions)) == 0
    assert session.scalar(text(triggers)) == 0


@pytest.mark.parametrize(("set_id", "resource"), RESOLVED)
def test_first_visible_candidate_wins(session, set_id, resource):
    rows = session.execute(select_candidates(set_id, [resource])).all()
    winners = {row.attribute: row.value for row in reversed(rows)}
    assert tuple(winners.get(field) for field in FIELDS) == RESOLVED[set_id, resource]
    assert {SOURCES[row.source_id][0] for row in rows} <= set(SETS[set_id][1])


def test_shared_source_ranks_separately_in_each_resource(session):
    add_source_to_resource(session, resource=5, source=1)
    add_priority(session, resource=5, source=1, attribute="name", priority=99)
    names = [
        (row.resource_id, row.source_id)
        for row in session.execute(select_candidates(1, [1, 5]))
        if row.attribute == "name"
    ]
    assert names == [(1, 1), (5, 10), (5, 9), (5, 1)]


def test_priority_without_a_source_value_is_skipped(session):
    before = session.execute(select_candidates(4, [1])).all()
    add_priority(session, resource=1, source=1, attribute="latitude", priority=0)
    assert session.execute(select_candidates(4, [1])).all() == before


def test_non_member_source_cannot_be_prioritized(session):
    with pytest.raises(IntegrityError, match="fk_oil_gas_field_priorities"):
        add_priority(session, resource=1, source=9, attribute="name", priority=9)


def test_priorities_cannot_tie(session):
    add_source_to_resource(session, resource=1, source=9)
    with pytest.raises(IntegrityError, match="uq_oil_gas_field_priorities"):
        add_priority(session, resource=1, source=9, attribute="name", priority=1)


@pytest.mark.parametrize("blank", [None, ""])
def test_source_attributes_cannot_be_blank(session, blank):
    source = {"id": 99, "dataset_id": PUBLIC, "attributes": {"name": blank}, **AUDIT}
    with pytest.raises(IntegrityError, match="attributes_not_blank"):
        session.execute(insert(OilGasFieldSource), [source])


@pytest.mark.parametrize(
    ("set_id", "params", "expected"),
    [
        (1, {}, [1, 5, BLANK]),
        (2, {"sort_order": "desc"}, [5, 1, BLANK]),
        (1, {"sort_by": "id", "sort_order": "desc"}, [BLANK, 5, 1]),
        (1, {"sort_by": "discovery_year"}, [5, 1, BLANK]),
        (1, {"id": 5}, [5]),
        (1, {"name": "India"}, []),
        (2, {"name": "India"}, [5]),
        (2, {"field_status": ["Producing"]}, [1, 5]),
        (4, {"field_status": ["Producing"]}, [1]),
        (4, {"field_status": ["Producing", "Planned"]}, [1, 5]),
        (4, {"field_status": ["Producing"], "country": ["KEN"]}, []),
        (1, {"country": []}, [1, 5, BLANK]),
        (1, {"q": "LPH"}, [1]),
        (2, {"q": "LPH"}, []),
    ],
)
def test_resources_are_filtered_and_sorted(session, set_id, params, expected):
    query = OGFieldQueryParams(**params)
    rows = session.scalars(select_resources(set_id, query)).all()
    assert [row.resource_id for row in rows] == expected
    assert session.scalar(count_resources(set_id, query)) == len(expected)


@pytest.mark.parametrize(
    ("set_id", "params", "expected"),
    [
        (1, {}, [1, 9, 10]),
        (2, {}, [1, 2, 9, 11, 10]),
        (4, {"source": ["ccr"]}, [3, 12]),
        (1, {"source": ["ccr"]}, []),
        (4, {"sort_by": "discovery_year"}, [9, 12, 1, 3, 2, 10, 11]),
        (4, {"sort_by": "id", "sort_order": "desc"}, [12, 11, 10, 9, 3, 2, 1]),
        (4, {"id": 11}, [11]),
        (1, {"id": 11}, []),
        (4, {"country": ["KEN", "DNK"]}, [2, 9, 10]),
        (4, {"country": ["KEN"], "name": "India"}, [9]),
        (4, {"q": "ndi"}, [9, 11]),
    ],
)
def test_sources_are_filtered_and_sorted(session, set_id, params, expected):
    query = OGFieldQueryParams(**params)
    rows = session.execute(select_sources(set_id, query)).all()
    assert [row.id for row in rows] == expected
    assert [(DATASETS[SOURCES[row.id][0]], SOURCES[row.id][1]) for row in rows] == [
        (row.source, row.attributes) for row in rows
    ]
    assert session.scalar(count_sources(set_id, query)) == len(expected)


def test_paging_does_not_change_the_count(session):
    query = OGFieldQueryParams(page=2, page_size=2)
    resources = session.scalars(select_resources(1, query)).all()
    assert [row.resource_id for row in resources] == [BLANK]
    assert session.scalar(count_resources(1, query)) == 3
    assert [row.id for row in session.execute(select_sources(1, query))] == [10]
    assert session.scalar(count_sources(1, query)) == 3


@pytest.mark.parametrize(
    ("options", "set_id", "params", "expected"),
    [
        (resource_filter_options, 1, {}, {"NOR", "KEN"}),
        (resource_filter_options, 4, {}, {"NOR", "KEN", "Producing", "Planned"}),
        (resource_filter_options, 4, {"country": ["KEN"]}, {"KEN", "Planned"}),
        (source_filter_options, 1, {}, {"NOR", "KEN"}),
        (source_filter_options, 2, {}, {"NOR", "KEN", "DNK", "Producing"}),
        (source_filter_options, 4, {"source": ["ccr"]}, {"Abandoned", "Planned"}),
    ],
)
def test_filter_options_come_from_visible_matches(
    session, options, set_id, params, expected
):
    rows = session.execute(options(set_id, OGFieldQueryParams(**params))).all()
    assert len(rows) == len(expected)
    assert {row.value for row in rows} == expected
    assert {row.field for row in rows} <= {"country", "field_status"}


def test_merged_resource_resolves_to_the_current_one(session):
    assert session.scalar(current_resource_id(MERGED_AWAY)) == 5
    assert session.scalar(current_resource_id(5)) == 5
    assert session.scalar(current_resource_id(404)) is None


def test_merge_candidates_use_visible_names(session):
    pending = MergeCandidate(resource_ids=[1, 5], **AUDIT)
    session.add(pending)
    session.flush()
    names = {
        set_id: [name for _, name in session.execute(select_merge_candidates(set_id))]
        for set_id in SETS
    }
    assert names == {1: ["Alpha"], 2: ["Bravo"], 3: ["Charlie"], 4: ["Charlie"]}


def test_merge_candidates_can_be_listed_for_one_resource(session):
    pending = MergeCandidate(resource_ids=[1, BLANK], **AUDIT)
    approved = MergeCandidate(
        resource_ids=[MERGED_AWAY, 9001],
        status="APPROVED",
        merged_resource_id=5,
        **AUDIT,
    )
    session.add_all([pending, approved])
    session.flush()

    def listed(resource: int) -> list[tuple[MergeCandidate, str | None]]:
        return [tuple(r) for r in session.execute(select_merge_candidates(1, resource))]

    assert listed(1) == [(pending, "Alpha")]
    assert listed(5) == listed(MERGED_AWAY) == [(approved, "Juliet")]
    assert listed(404) == []
    assert session.scalar(select(func.count(MergeCandidate.id))) == 2


def test_duplicate_merge_group_is_rejected(session):
    session.add(MergeCandidate(resource_ids=[1, 5], **AUDIT))
    session.flush()
    session.add(MergeCandidate(resource_ids=[1, 5], **AUDIT))
    with pytest.raises(IntegrityError, match="uq_merge_candidates_resource_ids"):
        session.flush()
