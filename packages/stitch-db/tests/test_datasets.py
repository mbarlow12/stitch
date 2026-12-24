import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError

from stitch.db import schema

datasets = schema.Base.metadata.tables["datasets"]
details = dict(key="extra", display_name="New", visibility="shared", default_priority=2)
link = dict(resource_id=1, source_pk=1)


def test_dataset_round_trip(seeded):
    metadata = {"license": {"year": 2026}}
    row = dict(details, description="Notes", metadata=metadata)
    seeded.execute(datasets.insert(), row)
    first, second = seeded.execute(datasets.select().order_by(datasets.c.id)).mappings()
    assert first.id != second.id
    assert first.description is None and first.metadata == {}
    assert second.description == "Notes" and second.metadata == metadata
    assert first.visibility == second.visibility == "shared"


@pytest.mark.parametrize(
    "change",
    [
        {"key": "new-source"},
        {"default_priority": 1},
        {"key": "longer-than-ten"},
        {"key": None},
        {"display_name": None},
        {"visibility": None},
        {"default_priority": None},
        {"metadata": None},
    ],
)
def test_invalid_dataset(seeded, change):
    with pytest.raises(IntegrityError):
        seeded.execute(datasets.insert(), details | change)


@pytest.mark.parametrize(
    ("model", "values"),
    [
        (schema.Source, dict(source_record={})),
        (schema.Membership, link),
        (schema.FieldPriority, dict(link, colname="name", priority=0)),
    ],
)
def test_dataset_reference(seeded, model, values):
    row = dict(values, created_by_id=1, last_updated_by_id=1)
    with pytest.raises(IntegrityError, match="FOREIGN KEY"):
        seeded.execute(sa.insert(model), dict(row, source="unknown"))
    seeded.execute(sa.insert(model), dict(row, source="new-source"))
