"""v2 schema and queries, using resources R1 and R5 of the resolved-query fixture."""

from collections.abc import Iterator
from uuid import UUID

import pytest
from sqlalchemy import create_engine, event, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from stitch.api.v2.persistence.queries import (
    resolved_values,
    select_resources_matching,
    select_visible_state,
)
from stitch.api.v2.persistence.tables import (
    Base,
    OilGasFieldAttributes,
    OilGasFieldResource,
    OilGasFieldResourceAttributePriority,
    OilGasFieldResourceState,
    OilGasFieldSource,
    OilGasFieldSourceValue,
    User,
    Visibility,
    VisibilitySet,
    oil_gas_field_source_memberships,
    user_visibilities,
    visibility_set_members,
)

PUBLIC, WM, CCR = 1, 2, 3
# User id -> visibilities. User 5 has been granted nothing.
USERS = {
    1: [PUBLIC],
    2: [PUBLIC, WM],
    3: [PUBLIC, CCR],
    4: [PUBLIC, WM, CCR],
    5: [],
}
# Visibility set -> members, and the name each set sees for resources 1 and 5.
SETS = {
    1: ("public", [PUBLIC]),
    2: ("public + wm", [PUBLIC, WM]),
    3: ("public + ccr", [PUBLIC, CCR]),
    4: ("public + wm + ccr", [PUBLIC, WM, CCR]),
}
STATE_NAMES = {
    1: {1: "Alpha", 5: "Juliet"},
    2: {1: "Bravo", 5: "India"},
    3: {1: "Charlie", 5: "Juliet"},
    4: {1: "Charlie", 5: "India"},
}
ATTRS = {"name": 1, "country": 2, "status": 3, "discovery_year": 4, "depth_m": 5}
SOURCES = {
    1: (PUBLIC, {"name": "Alpha", "country": "Norway", "discovery_year": 1999}),
    2: (WM, {"name": "Bravo", "country": "Denmark", "status": "producing"}),
    3: (
        CCR,
        {
            "name": "Charlie",
            "status": "shut-in",
            "discovery_year": 2001,
            "depth_m": 3200,
        },
    ),
    9: (PUBLIC, {"name": "India", "country": "Kenya", "discovery_year": 1975}),
    10: (PUBLIC, {"name": "Juliet", "country": "Kenya", "depth_m": 2000}),
    11: (WM, {"name": "India", "status": "producing"}),
    12: (CCR, {"status": "idle", "discovery_year": 1980}),
}
# Resource -> attribute -> (priority, source).
PRIORITIES = {
    1: {
        "name": [(1, 3), (2, 2), (3, 1)],
        "country": [(1, 1), (2, 2)],
        "status": [(1, 2), (2, 3)],
        "discovery_year": [(1, 3), (2, 1)],
        "depth_m": [(1, 3)],
    },
    5: {
        "name": [(1, 11), (4, 10), (9, 9)],
        "country": [(2, 9), (5, 10)],
        "status": [(4, 12), (6, 11)],
        "discovery_year": [(3, 12), (7, 9)],
        "depth_m": [(1, 10)],
    },
}


@pytest.fixture
def session() -> Iterator[Session]:
    engine = create_engine("sqlite://")
    event.listen(
        engine, "connect", lambda conn, _: conn.execute("PRAGMA foreign_keys=ON")
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.execute(
            insert(Visibility),
            [
                {"id": PUBLIC, "name": "public"},
                {"id": WM, "name": "wm"},
                {"id": CCR, "name": "ccr"},
            ],
        )
        session.execute(insert(User), [{"id": u, "sub": f"user-{u}"} for u in USERS])
        session.execute(
            insert(user_visibilities),
            [
                {"user_id": user, "visibility_id": visibility}
                for user, granted in USERS.items()
                for visibility in granted
            ],
        )
        session.execute(
            insert(OilGasFieldAttributes),
            [{"id": id_, "attribute_name": name} for name, id_ in ATTRS.items()],
        )
        session.execute(
            insert(OilGasFieldSource),
            [
                {"id": UUID(int=source), "origin": "gem", "visibility_id": visibility}
                for source, (visibility, _) in SOURCES.items()
            ],
        )
        session.execute(
            insert(OilGasFieldSourceValue),
            [
                {
                    "source_id": UUID(int=source),
                    "attribute_id": ATTRS[attr],
                    "value_text": value if isinstance(value, str) else None,
                    "value_num": None if isinstance(value, str) else value,
                }
                for source, (_, values) in SOURCES.items()
                for attr, value in values.items()
            ],
        )
        session.execute(
            insert(OilGasFieldResource), [{"id": UUID(int=r)} for r in PRIORITIES]
        )
        session.execute(
            insert(oil_gas_field_source_memberships),
            [
                {"resource_id": UUID(int=resource), "source_id": UUID(int=source)}
                for resource, attrs in PRIORITIES.items()
                for source in {s for rows in attrs.values() for _, s in rows}
            ],
        )
        session.execute(
            insert(OilGasFieldResourceAttributePriority),
            [
                {
                    "resource_id": UUID(int=resource),
                    "attribute_id": ATTRS[attr],
                    "source_id": UUID(int=source),
                    "priority": priority,
                }
                for resource, attrs in PRIORITIES.items()
                for attr, rows in attrs.items()
                for priority, source in rows
            ],
        )
        session.execute(
            insert(VisibilitySet),
            [{"id": id_, "name": name} for id_, (name, _) in SETS.items()],
        )
        session.execute(
            insert(visibility_set_members),
            [
                {"visibility_set_id": id_, "visibility_id": visibility}
                for id_, (_, members) in SETS.items()
                for visibility in members
            ],
        )
        session.execute(
            insert(OilGasFieldResourceState),
            [
                {
                    "visibility_set_id": set_id,
                    "resource_id": UUID(int=resource),
                    "name": name,
                    "provenance": {},
                }
                for set_id, names in STATE_NAMES.items()
                for resource, name in names.items()
            ],
        )
        yield session
    engine.dispose()


@pytest.mark.parametrize(
    ("user_id", "resource", "expected"),
    [
        (1, 1, ("Alpha", "Norway", None, 1999, None)),
        (2, 1, ("Bravo", "Norway", "producing", 1999, None)),
        (3, 1, ("Charlie", "Norway", "shut-in", 2001, 3200)),
        (4, 1, ("Charlie", "Norway", "producing", 2001, 3200)),
        (5, 1, (None, None, None, None, None)),
        (1, 5, ("Juliet", "Kenya", None, 1975, 2000)),
        (2, 5, ("India", "Kenya", "producing", 1975, 2000)),
        (3, 5, ("Juliet", "Kenya", "idle", 1980, 2000)),
        (4, 5, ("India", "Kenya", "idle", 1980, 2000)),
    ],
)
def test_resolved_values_use_top_visible_priority(session, user_id, resource, expected):
    resolved = resolved_values(user_id)
    rows = session.execute(
        select(resolved).where(resolved.c.resource_id == UUID(int=resource))
    ).all()
    record = {
        r.attribute_name: r.value_num if r.value_text is None else r.value_text
        for r in rows
    }
    assert len(rows) == len(record)
    assert tuple(record.get(attr) for attr in ATTRS) == expected


@pytest.mark.parametrize(
    ("filters", "expected_by_user"),
    [
        ({}, {1: {1, 5}, 2: {1, 5}, 3: {1, 5}, 4: {1, 5}, 5: {1, 5}}),
        ({"name": "India"}, {1: set(), 2: {5}, 3: set(), 4: {5}, 5: set()}),
        ({"status": "producing"}, {1: set(), 2: {1, 5}, 3: set(), 4: {1}, 5: set()}),
        (
            {"name": "India", "discovery_year": 1975},
            {1: set(), 2: {5}, 3: set(), 4: set(), 5: set()},
        ),
    ],
)
def test_filters_match_only_resolved_values(session, filters, expected_by_user):
    actual = {
        user_id: {
            r.id.int
            for r in session.scalars(select_resources_matching(user_id, filters))
        }
        for user_id in USERS
    }
    assert actual == expected_by_user


def test_loaded_resources_hide_sources_the_user_cannot_see(session):
    resources = session.scalars(select_resources_matching(1, {})).all()
    by_id = {r.id.int: r for r in resources}
    assert {s.id.int for s in by_id[1].sources} == {1}
    assert {v.source_id.int for v in by_id[1].prioritized_values} == {1}
    assert {s.id.int for s in by_id[5].sources} == {9, 10}


def test_source_requires_visibility(session):
    with pytest.raises(IntegrityError, match="visibility_id"):
        session.execute(
            insert(OilGasFieldSource), [{"id": UUID(int=99), "origin": "gem"}]
        )


def test_visible_state_has_one_row_per_resource(session):
    names = {
        user_id: {
            row.resource_id.int: row.name
            for row in session.scalars(select_visible_state(user_id))
        }
        for user_id in USERS
    }
    # Users 1-4 hold sets 1-4. User 5 holds nothing.
    assert names == {**STATE_NAMES, 5: {}}


def test_visible_state_can_be_filtered_and_sorted(session):
    state = OilGasFieldResourceState
    by_name = select_visible_state(2).order_by(state.name.desc())
    assert [r.name for r in session.scalars(by_name)] == ["India", "Bravo"]
    # Alpha exists in the table, but only for users who hold public alone.
    assert not session.scalars(
        select_visible_state(2).where(state.name == "Alpha")
    ).all()


def test_unlisted_visibility_combination_sees_nothing(session):
    session.execute(insert(User), [{"id": 6, "sub": "user-6"}])
    session.execute(insert(user_visibilities), [{"user_id": 6, "visibility_id": WM}])
    assert not session.scalars(select_visible_state(6)).all()


def add_membership(session: Session, resource: int, source: int) -> None:
    session.execute(
        insert(oil_gas_field_source_memberships),
        [{"resource_id": UUID(int=resource), "source_id": UUID(int=source)}],
    )


def add_priority(
    session: Session, resource: int, source: int, attr: str, priority: int
) -> None:
    session.execute(
        insert(OilGasFieldResourceAttributePriority),
        [
            {
                "resource_id": UUID(int=resource),
                "source_id": UUID(int=source),
                "attribute_id": ATTRS[attr],
                "priority": priority,
            }
        ],
    )


def test_member_source_value_can_be_prioritized(session):
    add_membership(session, resource=1, source=9)
    add_priority(session, resource=1, source=9, attr="name", priority=9)


def test_non_member_source_cannot_be_prioritized(session):
    with pytest.raises(IntegrityError, match="FOREIGN KEY"):
        add_priority(session, resource=1, source=9, attr="name", priority=9)


def test_missing_source_value_cannot_be_prioritized(session):
    add_membership(session, resource=1, source=9)
    with pytest.raises(IntegrityError, match="FOREIGN KEY"):
        add_priority(session, resource=1, source=9, attr="depth_m", priority=9)


def test_priorities_cannot_tie(session):
    add_membership(session, resource=1, source=9)
    with pytest.raises(IntegrityError, match=r"UNIQUE.*\.priority"):
        add_priority(session, resource=1, source=9, attr="name", priority=1)


def test_source_value_is_prioritized_once_per_resource(session):
    with pytest.raises(IntegrityError, match=r"UNIQUE.*\.source_id"):
        add_priority(session, resource=1, source=1, attr="name", priority=9)
