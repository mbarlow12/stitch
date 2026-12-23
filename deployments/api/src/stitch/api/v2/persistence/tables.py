"""Table declarations for the v2 schema. Queries live in `queries.py`."""

from __future__ import annotations

from typing import Any, cast
from uuid import UUID

from sqlalchemy import (
    DDL,
    CheckConstraint,
    Column,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    PrimaryKeyConstraint,
    String,
    Table,
    UniqueConstraint,
    Uuid,
    and_,
    event,
)
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    foreign,
    mapped_column,
    relationship,
)
from stitch.api.db.model.types import (
    PORTABLE_FLOAT,
    PORTABLE_JSON,
    PORTABLE_JSON_NULL,
)
from stitch.ogsi.model import OGSISrcKey

from .state_sync import state_sync_statements


class Base(DeclarativeBase): ...


class Visibility(Base):
    __tablename__ = "visibilities"
    __table_args__ = (UniqueConstraint("name", name="uq_visibilities_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)


user_visibilities = Table(
    "user_visibilities",
    Base.metadata,
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("visibility_id", ForeignKey("visibilities.id"), primary_key=True),
)


class VisibilitySet(Base):
    """A combination of visibilities a user can hold, such as public + wm."""

    __tablename__ = "visibility_sets"
    __table_args__ = (UniqueConstraint("name", name="uq_visibility_sets_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)


visibility_set_members = Table(
    "visibility_set_members",
    Base.metadata,
    Column("visibility_set_id", ForeignKey("visibility_sets.id"), primary_key=True),
    Column("visibility_id", ForeignKey("visibilities.id"), primary_key=True),
)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("sub", name="uq_users_sub"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sub: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)

    visibilities: Mapped[list[Visibility]] = relationship(
        secondary=user_visibilities, lazy="selectin"
    )


class OilGasFieldAttributes(Base):
    __tablename__ = "oil_gas_field_attributes"
    __table_args__ = (
        UniqueConstraint("attribute_name", name="uq_oil_gas_field_attribute_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    attribute_name: Mapped[str] = mapped_column(String(50), nullable=False)


class OilGasFieldSource(Base):
    __tablename__ = "oil_gas_field_sources"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    origin: Mapped[OGSISrcKey] = mapped_column(String(10), nullable=False)
    # No default: a source must never become visible by omission.
    visibility_id: Mapped[int] = mapped_column(
        ForeignKey("visibilities.id"), nullable=False
    )

    values: Mapped[list[OilGasFieldSourceValue]] = relationship(
        cascade="all, delete-orphan", lazy="selectin"
    )


class OilGasFieldSourceValue(Base):
    __tablename__ = "oil_gas_field_source_values"

    source_id: Mapped[UUID] = mapped_column(
        ForeignKey("oil_gas_field_sources.id"), primary_key=True
    )
    attribute_id: Mapped[int] = mapped_column(
        ForeignKey("oil_gas_field_attributes.id"), primary_key=True
    )
    value_text: Mapped[str | None] = mapped_column(String, nullable=True)
    value_num: Mapped[float | None] = mapped_column(PORTABLE_FLOAT, nullable=True)
    value_json: Mapped[Any | None] = mapped_column(PORTABLE_JSON_NULL, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "(CASE WHEN value_text IS NOT NULL THEN 1 ELSE 0 END"
            " + CASE WHEN value_num IS NOT NULL THEN 1 ELSE 0 END"
            " + CASE WHEN value_json IS NOT NULL THEN 1 ELSE 0 END) = 1",
            name="ck_source_value_exactly_one",
        ),
        CheckConstraint("value_text <> ''", name="ck_source_value_text_nonempty"),
        Index("ix_source_value_attr_text", "attribute_id", "value_text"),
        Index("ix_source_value_attr_num", "attribute_id", "value_num"),
    )


oil_gas_field_source_memberships = Table(
    "oil_gas_field_source_memberships",
    Base.metadata,
    Column("resource_id", ForeignKey("oil_gas_field_resources.id"), primary_key=True),
    Column("source_id", ForeignKey("oil_gas_field_sources.id"), primary_key=True),
    Index("ix_source_membership_source_id", "source_id"),
)


class OilGasFieldResourceAttributePriority(Base):
    __tablename__ = "oil_gas_field_resource_attr_priorities"

    resource_id: Mapped[UUID] = mapped_column(Uuid)
    source_id: Mapped[UUID] = mapped_column(Uuid)
    attribute_id: Mapped[int] = mapped_column(Integer)
    priority: Mapped[int] = mapped_column(Integer, nullable=False)

    __table_args__ = (
        # The source value leads so filters can go from a matching value to its
        # resources; the unique constraint below covers lookups by resource.
        PrimaryKeyConstraint(
            "source_id",
            "attribute_id",
            "resource_id",
            name="pk_resource_attr_priority",
        ),
        UniqueConstraint(
            "resource_id", "attribute_id", "priority", name="uq_resource_attr_priority"
        ),
        ForeignKeyConstraint(
            ["source_id", "attribute_id"],
            [
                "oil_gas_field_source_values.source_id",
                "oil_gas_field_source_values.attribute_id",
            ],
            name="fk_priority_source_value",
        ),
        # Only a resource's own sources can be prioritized. This also guarantees
        # that the resource exists.
        ForeignKeyConstraint(
            ["resource_id", "source_id"],
            [
                "oil_gas_field_source_memberships.resource_id",
                "oil_gas_field_source_memberships.source_id",
            ],
            name="fk_priority_membership",
        ),
    )


class OilGasFieldResource(Base):
    __tablename__ = "oil_gas_field_resources"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)

    sources: Mapped[list[OilGasFieldSource]] = relationship(
        secondary=oil_gas_field_source_memberships, lazy="selectin"
    )
    prioritized_values: Mapped[list[OilGasFieldSourceValue]] = relationship(
        secondary=OilGasFieldResourceAttributePriority.__table__,
        primaryjoin=id == foreign(OilGasFieldResourceAttributePriority.resource_id),
        secondaryjoin=and_(
            OilGasFieldSourceValue.source_id
            == foreign(OilGasFieldResourceAttributePriority.source_id),
            OilGasFieldSourceValue.attribute_id
            == foreign(OilGasFieldResourceAttributePriority.attribute_id),
        ),
        order_by=OilGasFieldResourceAttributePriority.priority,
        viewonly=True,
        lazy="selectin",
    )


class OilGasFieldResourceState(Base):
    """What a resource looks like to users holding a given visibility set.

    There is one row per resource and visibility set. A user holds exactly one
    set, so filtering by it leaves one plain row per resource to query.

    Triggers maintain the rows on PostgreSQL (see `state_sync.py`). Never write to
    this table directly.
    """

    __tablename__ = "oil_gas_field_resource_state"

    visibility_set_id: Mapped[int] = mapped_column(
        ForeignKey("visibility_sets.id", ondelete="CASCADE")
    )
    resource_id: Mapped[UUID] = mapped_column(
        ForeignKey("oil_gas_field_resources.id", ondelete="CASCADE")
    )

    name: Mapped[str | None]
    name_local: Mapped[str | None]
    country: Mapped[str | None]
    state_province: Mapped[str | None]
    region: Mapped[str | None]
    basin: Mapped[str | None]
    reservoir_formation: Mapped[str | None]
    location_type: Mapped[str | None]
    production_conventionality: Mapped[str | None]
    primary_hydrocarbon_group: Mapped[str | None]
    field_status: Mapped[str | None]
    latitude: Mapped[float | None] = mapped_column(PORTABLE_FLOAT)
    longitude: Mapped[float | None] = mapped_column(PORTABLE_FLOAT)
    discovery_year: Mapped[int | None]
    production_start_year: Mapped[int | None]
    fid_year: Mapped[int | None]
    owners: Mapped[Any | None] = mapped_column(PORTABLE_JSON_NULL)
    operators: Mapped[Any | None] = mapped_column(PORTABLE_JSON_NULL)

    # Attribute name -> origin of the source that supplied the value.
    provenance: Mapped[dict[str, Any]] = mapped_column(PORTABLE_JSON, nullable=False)

    # Reads always start from one visibility set, so it leads every read index.
    __table_args__ = (
        PrimaryKeyConstraint(
            "visibility_set_id", "resource_id", name="pk_resource_state"
        ),
        Index("ix_resource_state_resource", "resource_id"),
        Index("ix_resource_state_name", "visibility_set_id", "name", "resource_id"),
        Index("ix_resource_state_country", "visibility_set_id", "country"),
        Index("ix_resource_state_province", "visibility_set_id", "state_province"),
        Index("ix_resource_state_region", "visibility_set_id", "region"),
        Index("ix_resource_state_basin", "visibility_set_id", "basin"),
        Index("ix_resource_state_status", "visibility_set_id", "field_status"),
        Index(
            "ix_resource_state_hydrocarbon",
            "visibility_set_id",
            "primary_hydrocarbon_group",
        ),
    )


for _statement in state_sync_statements(
    cast(Table, OilGasFieldResourceState.__table__)
):
    event.listen(
        Base.metadata, "after_create", DDL(_statement).execute_if(dialect="postgresql")
    )
