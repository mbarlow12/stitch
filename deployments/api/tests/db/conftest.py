import uuid
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, create_engine, make_url, text
from sqlalchemy.orm import Session

from stitch.api.v2.persistence.tables import Base

from .read_model.postgres import POSTGRES_URL
from .v2_dataset import seed


@pytest.fixture(scope="module")
def v2_engine() -> Iterator[Engine]:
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
        with Session(engine) as session, session.begin():
            seed(session)
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()
