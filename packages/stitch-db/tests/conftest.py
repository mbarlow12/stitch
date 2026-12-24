import os
from uuid import uuid4

import pytest
import sqlalchemy as sa

from stitch.db import schema


@pytest.fixture
def db():
    url = os.getenv("STITCH_TEST_POSTGRES_URL")
    if not url:
        if os.getenv("STITCH_REQUIRE_POSTGRES_TESTS"):
            pytest.fail("STITCH_TEST_POSTGRES_URL is required")
        pytest.skip("Set STITCH_TEST_POSTGRES_URL to run PostgreSQL tests")

    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    namespace = f"stitch_db_{uuid4().hex}"
    # Closing the connection rolls back the schema, tables and test data together.
    with engine.connect() as conn:
        conn.execute(sa.schema.CreateSchema(namespace))
        conn.exec_driver_sql(f"SET LOCAL search_path TO {namespace}")
        schema.Base.metadata.create_all(conn)
        yield conn


@pytest.fixture
def seeded(db):
    audit = dict(created_by_id=1, last_updated_by_id=1)
    db.execute(sa.insert(schema.User), dict(id=1, sub="tester"))
    dataset = dict(key="new-source", display_name="New", visibility="shared")
    db.execute(sa.insert(schema.Dataset), dict(dataset, default_priority=1))
    source = dict(source=dataset["key"], source_record={}, **audit)
    db.execute(sa.insert(schema.Source), source)
    db.execute(sa.insert(schema.Resource), dict(id=1, **audit))
    return db
