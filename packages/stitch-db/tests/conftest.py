import pytest
import sqlalchemy as sa

from stitch.db import schema


@pytest.fixture
def db():
    engine = sa.create_engine("sqlite://")
    with engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA foreign_keys=ON")
        schema.Base.metadata.create_all(conn)
        yield conn
    engine.dispose()


@pytest.fixture
def seeded(db):
    audit = dict(created_by_id=1, last_updated_by_id=1)
    db.execute(sa.insert(schema.User), dict(id=1, sub="tester"))
    dataset = dict(key="new-source", display_name="New", visibility="shared")
    db.execute(sa.insert(schema.Dataset), dict(dataset, default_priority=1))
    source = dict(id=1, source=dataset["key"], source_record={}, **audit)
    db.execute(sa.insert(schema.Source), source)
    db.execute(sa.insert(schema.Resource), dict(id=1, **audit))
    return db
