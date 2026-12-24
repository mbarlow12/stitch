import pytest
import sqlalchemy as sa
from psycopg import errors
from sqlalchemy.exc import DBAPIError, IntegrityError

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
    ("change", "error"),
    [
        ({"key": "new-source"}, errors.UniqueViolation),
        ({"default_priority": 1}, errors.UniqueViolation),
        ({"key": "longer-than-ten"}, errors.StringDataRightTruncation),
        ({"key": None}, errors.NotNullViolation),
        ({"display_name": None}, errors.NotNullViolation),
        ({"visibility": None}, errors.NotNullViolation),
        ({"default_priority": None}, errors.NotNullViolation),
        ({"metadata": None}, errors.NotNullViolation),
    ],
)
def test_invalid_dataset(seeded, change, error):
    with pytest.raises(DBAPIError) as exc:
        seeded.execute(datasets.insert(), details | change)
    assert isinstance(exc.value.orig, error)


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
    with pytest.raises(IntegrityError) as exc, seeded.begin_nested():
        seeded.execute(sa.insert(model), dict(row, source="unknown"))
    assert isinstance(exc.value.orig, errors.ForeignKeyViolation)
    seeded.execute(sa.insert(model), dict(row, source="new-source"))
