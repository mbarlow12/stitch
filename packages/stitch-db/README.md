# stitch-db

`stitch.db` exports structural entity and async repository protocols for datasets, sources, resources, and merges.
`Persistence` groups caller-supplied repositories behind `PersistenceFacade`. The caller owns the transaction.
Inputs require no ID. A resource can contain both new and stored sources. Stored resources expose only stored sources.

`stitch.db.schema.Base.metadata` defines an independent PostgreSQL schema. A source key references
`datasets.key`, which identifies a collection with shared metadata, visibility, and default priority.
The package provides no database operations, migrations, or access enforcement.

Run `make pkg-test-exact-db` with `STITCH_TEST_POSTGRES_URL` pointing to a disposable PostgreSQL database
(e.g. `postgresql+psycopg://localhost/stitch_test`). Each test creates a private schema and rolls it back.
Without a URL, database tests skip locally. CI sets `STITCH_REQUIRE_POSTGRES_TESTS=1` to require them.
