import pytest
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError

from stitch.db import schema


def test_schema_lifecycle(db):
    tables = sa.inspect(db).get_table_names()
    assert len(tables) == 10
    assert set(tables) == set(schema.Base.metadata.tables)
    schema.Base.metadata.drop_all(db)
    assert not sa.inspect(db).get_table_names()


def test_postgres_ddl():
    statements = []

    def collect(ddl, *args, **kwargs):
        statements.append(str(ddl.compile(dialect=postgresql.dialect())))

    schema.Base.metadata.create_all(sa.create_mock_engine("postgresql://", collect))
    ddl = "\n".join(statements)
    assert "metadata JSONB" in ddl and "value_num DOUBLE PRECISION" in ddl
    assert "CREATE INDEX ix_resource_state_mask_name" in ddl


@pytest.mark.parametrize(
    "values",
    [
        {},
        {"value_text": ""},
        {"value_text": "A", "value_num": 1},
        {"colname": "unknown", "value_json": []},
    ],
)
def test_invalid_source_values(seeded, values):
    row = dict(source_pk=1, colname="name") | values
    with pytest.raises(IntegrityError, match="ck_source_value_"):
        seeded.execute(sa.insert(schema.SourceValue), row)


def test_source_value_uniqueness_and_sql_null(seeded):
    row = dict(source_pk=1, colname="latitude", value_num=0, value_json=None)
    seeded.execute(sa.insert(schema.SourceValue), row)
    with pytest.raises(IntegrityError, match="uq_source_value_colname"):
        seeded.execute(sa.insert(schema.SourceValue), row)


@pytest.mark.parametrize("mask", [-1, 4])
def test_invalid_permission_mask(seeded, mask):
    row = dict(resource_id=1, permission_mask=mask, provenance={})
    with pytest.raises(IntegrityError, match="ck_resource_state_permission_mask"):
        seeded.execute(sa.insert(schema.ResourceState), row)


def test_unique_membership(seeded):
    audit = dict(created_by_id=1, last_updated_by_id=1)
    row = dict(resource_id=1, source_pk=1, source="new-source", **audit)
    seeded.execute(sa.insert(schema.Membership), row)
    with pytest.raises(IntegrityError, match="uq_membership_resource_source"):
        seeded.execute(sa.insert(schema.Membership), row)


def test_unique_merge_item(seeded):
    row = dict(id=1, fingerprint="example", created_by_id=1, last_updated_by_id=1)
    seeded.execute(sa.insert(schema.MergeCandidate), row)
    item = dict(merge_candidate_id=1, resource_id=1, position=0)
    seeded.execute(sa.insert(schema.MergeCandidateItem), item)
    with pytest.raises(IntegrityError, match="uc_merge_candidate_resource_id"):
        seeded.execute(sa.insert(schema.MergeCandidateItem), dict(item, position=1))
