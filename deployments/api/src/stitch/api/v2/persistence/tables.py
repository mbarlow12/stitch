from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    Double,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    MetaData,
    String,
    Table,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from stitch.api.entities import FILTER_OPTION_FIELDS, MergeCandidateStatus
from stitch.ogsi.model import OGFieldName, OGSISrcKey


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "pk": "pk_%(table_name)s",
            "fk": "fk_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
        }
    )
    type_annotation_map = {datetime: DateTime(timezone=True), float: Double}


class Audited:
    created: Mapped[datetime] = mapped_column(server_default=func.now())
    updated: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now()
    )
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    last_updated_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))


class Visibility(Base):
    __tablename__ = "visibilities"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(unique=True)


class VisibilitySet(Base):
    __tablename__ = "visibility_sets"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(unique=True)


visibility_set_members = Table(
    "visibility_set_members",
    Base.metadata,
    Column("visibility_set_id", ForeignKey("visibility_sets.id"), primary_key=True),
    Column("visibility_id", ForeignKey("visibilities.id"), primary_key=True),
)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    sub: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str | None]
    email: Mapped[str | None]
    visibility_set_id: Mapped[int] = mapped_column(ForeignKey("visibility_sets.id"))


class OilGasFieldSourceDataset(Base):
    __tablename__ = "oil_gas_field_source_datasets"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[OGSISrcKey] = mapped_column(String, unique=True)
    visibility_id: Mapped[int] = mapped_column(ForeignKey("visibilities.id"))
    default_priority: Mapped[int] = mapped_column(unique=True)


class OilGasFieldSource(Audited, Base):
    __tablename__ = "oil_gas_field_sources"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    dataset_id: Mapped[int] = mapped_column(
        ForeignKey("oil_gas_field_source_datasets.id")
    )
    attributes: Mapped[dict[OGFieldName, Any]] = mapped_column(JSONB)
    source_record: Mapped[dict[str, Any]] = mapped_column(JSONB)

    __table_args__ = (
        CheckConstraint(
            """NOT jsonb_path_exists(attributes, 'strict $.* ? (@ == null || @ == "")')""",
            name="attributes_not_blank",
        ),
    )


class OilGasFieldResource(Audited, Base):
    __tablename__ = "oil_gas_field_resources"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    merged_into_id: Mapped[int | None] = mapped_column(
        ForeignKey("oil_gas_field_resources.id"), index=True
    )


oil_gas_field_source_memberships = Table(
    "oil_gas_field_source_memberships",
    Base.metadata,
    Column("resource_id", ForeignKey("oil_gas_field_resources.id"), primary_key=True),
    Column(
        "source_id",
        ForeignKey("oil_gas_field_sources.id"),
        primary_key=True,
        index=True,
    ),
)


class OilGasFieldPriority(Base):
    __tablename__ = "oil_gas_field_priorities"

    resource_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    attribute: Mapped[OGFieldName] = mapped_column(String, primary_key=True)
    source_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    priority: Mapped[int]

    __table_args__ = (
        UniqueConstraint("resource_id", "attribute", "priority"),
        ForeignKeyConstraint(
            ["resource_id", "source_id"],
            [
                "oil_gas_field_source_memberships.resource_id",
                "oil_gas_field_source_memberships.source_id",
            ],
        ),
    )


class OilGasFieldResourceState(Base):
    __tablename__ = "oil_gas_field_resource_state"

    resource_id: Mapped[int] = mapped_column(
        ForeignKey("oil_gas_field_resources.id", ondelete="CASCADE"), primary_key=True
    )
    visibility_set_id: Mapped[int] = mapped_column(
        ForeignKey("visibility_sets.id", ondelete="CASCADE"), primary_key=True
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
    latitude: Mapped[float | None]
    longitude: Mapped[float | None]
    discovery_year: Mapped[int | None]
    production_start_year: Mapped[int | None]
    fid_year: Mapped[int | None]
    owners: Mapped[Any | None] = mapped_column(JSONB(none_as_null=True))
    operators: Mapped[Any | None] = mapped_column(JSONB(none_as_null=True))

    provenance: Mapped[dict[str, Any]] = mapped_column(JSONB)

    __table_args__ = (
        Index(None, "visibility_set_id", "name", "resource_id"),
        *(Index(None, "visibility_set_id", field) for field in FILTER_OPTION_FIELDS),
    )


class MergeCandidate(Audited, Base):
    __tablename__ = "merge_candidates"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    resource_ids: Mapped[list[int]] = mapped_column(ARRAY(BigInteger), unique=True)
    status: Mapped[MergeCandidateStatus] = mapped_column(
        String, default=MergeCandidateStatus.PENDING
    )
    review_notes: Mapped[str | None]
    merged_resource_id: Mapped[int | None] = mapped_column(
        ForeignKey("oil_gas_field_resources.id")
    )
    reviewed_at: Mapped[datetime | None]
    reviewed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
