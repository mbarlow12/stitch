import uuid
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from typing import Any

from sqlalchemy import Engine, create_engine, func, insert, make_url, select, text
from sqlalchemy.orm import Session

from stitch.api.v2.persistence.tables import (
    Base,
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

from .read_model.postgres import POSTGRES_URL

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
RECORD = {"observed_at": "2026-01-01T00:00:00Z", "producer": "test", "payload": {}}


@contextmanager
def v2_schema() -> Generator[Engine]:
    assert POSTGRES_URL is not None, "mark the test with requires_postgres"
    schema = f"v2_test_{uuid.uuid4().hex[:8]}"
    admin = create_engine(POSTGRES_URL)
    with admin.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    url = make_url(POSTGRES_URL)
    engine = create_engine(
        url.update_query_dict({"options": f"-csearch_path={schema}"})
    )
    try:
        Base.metadata.create_all(engine)
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


def seed_access(session: Session, datasets: Sequence[Mapping[str, Any]]) -> None:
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
    add(User, [{"id": 1, "sub": "test|user-1", "visibility_set_id": 1}])
    add(OilGasFieldSourceDataset, datasets)


def seed(session: Session) -> None:
    def add(table, rows):
        session.execute(insert(table), rows)

    seed_access(
        session,
        [
            {"id": id_, "key": key, "visibility_id": id_, "default_priority": rank}
            for rank, (id_, key) in enumerate(DATASETS.items(), start=1)
        ],
    )
    add(
        OilGasFieldSource,
        [
            {
                "id": id_,
                "dataset_id": dataset,
                "attributes": attributes,
                "source_record": RECORD,
                **AUDIT,
            }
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
    for table in (OilGasFieldSource, OilGasFieldResource):
        sequence = func.pg_get_serial_sequence(table.__tablename__, "id")
        session.execute(select(func.setval(sequence, 1000)))
