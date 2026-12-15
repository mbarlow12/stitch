from __future__ import annotations
from uuid import UUID

from typing import Any, ClassVar

from sqlalchemy import (
    ForeignKey,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship, declared_attr
from stitch.api.db.model import OilGasFieldSourceValueModel
from stitch.api.db.model.types import PORTABLE_BIGINT, StitchJson
from stitch.ogsi.model import OGSISrcKey

from .base import Base
from .visibility import VisibilityORM


class V2Source(Base):
    __resource_name__: ClassVar[str] = "oil_gas_field"

    @declared_attr.directive
    @classmethod
    def __tablename__(cls) -> str:
        return f"stitch_{cls.__resource_name__}_sources"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)

    key: Mapped[OGSISrcKey] = mapped_column(nullable=False)

    source_record: Mapped[dict[str, Any]] = mapped_column(StitchJson, nullable=False)

    vis_id: Mapped[int] = mapped_column(
        PORTABLE_BIGINT, ForeignKey(VisibilityORM.id), nullable=False, default=1
    )

    values: Mapped[list[OilGasFieldSourceValueModel]] = relationship(
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class V2SourceValue(Base):
    __resource_name__: ClassVar[str] = "oil_gas_field"

    @declared_attr.directive
    @classmethod
    def __tablename__(cls) -> str:
        return f"stitch_{cls.__resource_name__}_source_values"

    id: Mapped[int] = mapped_column(
        PORTABLE_BIGINT, primary_key=True, autoincrement=True
    )
    source_pk: Mapped[int] = mapped_column(
        PORTABLE_BIGINT,
        ForeignKey("oil_gas_field_sources.id", ondelete="CASCADE"),
        nullable=False,
    )
    colname: Mapped[str] = mapped_column(String(50), nullable=False)
    value_text: Mapped[str | None] = mapped_column(String, nullable=True)
    value_num: Mapped[float | None] = mapped_column(PORTABLE_FLOAT, nullable=True)
    value_json: Mapped[Any | None] = mapped_column(PORTABLE_JSON_NULL, nullable=True)

    __table_args__ = (
        UniqueConstraint("source_pk", "colname", name="uq_source_value_colname"),
        CheckConstraint(
            "(CASE WHEN value_text IS NOT NULL THEN 1 ELSE 0 END"
            " + CASE WHEN value_num IS NOT NULL THEN 1 ELSE 0 END"
            " + CASE WHEN value_json IS NOT NULL THEN 1 ELSE 0 END) = 1",
            name="ck_source_value_exactly_one",
        ),
        CheckConstraint(
            "colname IN (" + ", ".join(f"'{n}'" for n in ATTRIBUTE_NAMES) + ")",
            name="ck_source_value_colname",
        ),
        CheckConstraint(
            "value_text <> ''",
            name="ck_source_value_text_nonempty",
        ),
        Index("ix_source_value_colname_text", "colname", "value_text"),
        Index("ix_source_value_colname_num", "colname", "value_num"),
    )
