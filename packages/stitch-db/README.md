# stitch-db

`stitch.db` exports structural entity and async repository protocols for datasets, sources, resources, and merges.
`Persistence` groups caller-supplied repositories behind `PersistenceFacade`. The caller owns the transaction.
Inputs require no ID. A resource can contain both new and stored sources. Stored resources expose only stored sources.

`stitch.db.schema.Base.metadata` owns an independent copy of the API schema. A source key references
`datasets.key`, which identifies a collection with shared metadata, visibility, and default priority.
The package provides no database operations, migrations, or access enforcement.

Run `make pkg-test-exact-db` from the workspace root for in-memory SQLite tests and offline PostgreSQL DDL checks.
