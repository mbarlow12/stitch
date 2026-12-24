from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase): ...


# SQLite requires INTEGER for generated row IDs. PostgreSQL uses BIGINT.
BIGINT = sa.BigInteger().with_variant(sqlite.INTEGER(), "sqlite")
FLOAT = (
    sa.Float()
    .with_variant(postgresql.DOUBLE_PRECISION(), "postgresql")
    .with_variant(sqlite.REAL(), "sqlite")
)
JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
# An absent source value must bind SQL NULL for the exactly-one-value check.
JSON_NULL = sa.JSON(none_as_null=True).with_variant(
    postgresql.JSONB(none_as_null=True), "postgresql"
)


class Audited:
    created: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now()
    )
    updated: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now(), onupdate=sa.func.now()
    )
    created_by_id: Mapped[int] = mapped_column(sa.ForeignKey("users.id"))
    last_updated_by_id: Mapped[int] = mapped_column(sa.ForeignKey("users.id"))
