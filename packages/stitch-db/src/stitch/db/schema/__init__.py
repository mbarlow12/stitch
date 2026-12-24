"""Independent PostgreSQL schema for Stitch."""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, ForeignKey, Index, UniqueConstraint
from sqlalchemy import DateTime, SmallInteger, String
from sqlalchemy.dialects.postgresql import BIGINT, DOUBLE_PRECISION, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .common import Audited, Base as Base


class Dataset(Base):
    __tablename__ = "datasets"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(10), unique=True)
    display_name: Mapped[str]
    description: Mapped[str | None]
    visibility: Mapped[str]
    default_priority: Mapped[int] = mapped_column(unique=True)
    metadata_: Mapped[dict[str, object]] = mapped_column(
        "metadata", JSONB(none_as_null=True), server_default="{}"
    )


class User(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("sub", name="uq_users_sub"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    sub: Mapped[str] = mapped_column(String(255), index=True)
    name: Mapped[str | None] = mapped_column(String(255))
    email: Mapped[str | None] = mapped_column(String(255))


class Resource(Audited, Base):
    __tablename__ = "og_field_resources"
    __table_args__ = (Index("rp_repointed_id_idx", "repointed_id"),)

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True)
    repointed_id: Mapped[int | None] = mapped_column(
        ForeignKey("og_field_resources.id")
    )


class Source(Audited, Base):
    __tablename__ = "oil_gas_field_sources"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True)
    source: Mapped[str] = mapped_column(ForeignKey(Dataset.key))
    source_record: Mapped[dict[str, object]] = mapped_column(JSONB)


class MembershipStatus(StrEnum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    INVALID = "INVALID"


class Membership(Audited, Base):
    __tablename__ = "og_field_memberships"
    __table_args__ = (
        UniqueConstraint(
            "resource_id", "source_pk", name="uq_membership_resource_source"
        ),
    )

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True)
    resource_id: Mapped[int] = mapped_column(ForeignKey(Resource.id))
    source: Mapped[str] = mapped_column(ForeignKey(Dataset.key))
    source_pk: Mapped[int] = mapped_column(ForeignKey(Source.id))
    status: Mapped[MembershipStatus] = mapped_column(default=MembershipStatus.ACTIVE)


_FILTER_FIELDS = (
    "basin",
    "country",
    "field_status",
    "primary_hydrocarbon_group",
    "region",
    "state_province",
)


class ResourceState(Base):
    __tablename__ = "og_field_resource_state"
    __table_args__ = (
        CheckConstraint(
            "permission_mask BETWEEN 0 AND 3", name="ck_resource_state_permission_mask"
        ),
        Index("ix_resource_state_mask_resource", "permission_mask", "resource_id"),
        Index("ix_resource_state_mask_name", "permission_mask", "name", "resource_id"),
        *(
            Index(f"ix_resource_state_mask_{field}", "permission_mask", field)
            for field in _FILTER_FIELDS
        ),
    )

    resource_id: Mapped[int] = mapped_column(
        ForeignKey(Resource.id, ondelete="CASCADE"), primary_key=True
    )
    permission_mask: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    name: Mapped[str | None]
    country: Mapped[str | None]
    name_local: Mapped[str | None]
    state_province: Mapped[str | None]
    region: Mapped[str | None]
    basin: Mapped[str | None]
    reservoir_formation: Mapped[str | None]
    location_type: Mapped[str | None]
    production_conventionality: Mapped[str | None]
    primary_hydrocarbon_group: Mapped[str | None]
    field_status: Mapped[str | None]
    latitude: Mapped[float | None] = mapped_column(DOUBLE_PRECISION)
    longitude: Mapped[float | None] = mapped_column(DOUBLE_PRECISION)
    discovery_year: Mapped[int | None]
    production_start_year: Mapped[int | None]
    fid_year: Mapped[int | None]
    owners: Mapped[list[object] | None] = mapped_column(JSONB(none_as_null=True))
    operators: Mapped[list[object] | None] = mapped_column(JSONB(none_as_null=True))
    provenance: Mapped[dict[str, object]] = mapped_column(JSONB)


# The long-form value and priority tables use the same 18 attributes as the state table.
_ATTRIBUTES = [
    name
    for name in ResourceState.__table__.columns.keys()
    if name not in {"resource_id", "permission_mask", "provenance"}
]
_VALID_COLUMN = "colname IN (" + ", ".join(f"'{name}'" for name in _ATTRIBUTES) + ")"


class SourceValue(Base):
    __tablename__ = "oil_gas_field_source_values"
    __table_args__ = (
        UniqueConstraint("source_pk", "colname", name="uq_source_value_colname"),
        CheckConstraint(
            "(CASE WHEN value_text IS NOT NULL THEN 1 ELSE 0 END"
            " + CASE WHEN value_num IS NOT NULL THEN 1 ELSE 0 END"
            " + CASE WHEN value_json IS NOT NULL THEN 1 ELSE 0 END) = 1",
            name="ck_source_value_exactly_one",
        ),
        CheckConstraint(_VALID_COLUMN, name="ck_source_value_colname"),
        CheckConstraint("value_text <> ''", name="ck_source_value_text_nonempty"),
        Index("ix_source_value_colname_text", "colname", "value_text"),
        Index("ix_source_value_colname_num", "colname", "value_num"),
    )

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True)
    source_pk: Mapped[int] = mapped_column(ForeignKey(Source.id, ondelete="CASCADE"))
    colname: Mapped[str] = mapped_column(String(50))
    value_text: Mapped[str | None]
    value_num: Mapped[float | None] = mapped_column(DOUBLE_PRECISION)
    # Bind absent values as SQL NULL for the exactly-one-value constraint.
    value_json: Mapped[object | None] = mapped_column(JSONB(none_as_null=True))


class FieldPriority(Audited, Base):
    __tablename__ = "og_field_resource_source_priority"
    __table_args__ = (CheckConstraint(_VALID_COLUMN, name="ck_field_priority_colname"),)

    resource_id: Mapped[int] = mapped_column(
        ForeignKey(Resource.id, ondelete="CASCADE"), primary_key=True
    )
    source_pk: Mapped[int] = mapped_column(
        ForeignKey(Source.id, ondelete="CASCADE"), primary_key=True
    )
    colname: Mapped[str] = mapped_column(String(50), primary_key=True)
    source: Mapped[str] = mapped_column(ForeignKey(Dataset.key))
    priority: Mapped[int]


class MergeCandidate(Audited, Base):
    __tablename__ = "merge_candidates"
    __table_args__ = (
        UniqueConstraint("fingerprint", name="uc_merge_candidate_fingerprint"),
    )

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True)
    status: Mapped[str] = mapped_column(String(20), default="PENDING")
    fingerprint: Mapped[str] = mapped_column(String(255))
    review_notes: Mapped[str | None]
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_by_id: Mapped[int | None] = mapped_column(ForeignKey(User.id))
    merged_resource_id: Mapped[int | None] = mapped_column(ForeignKey(Resource.id))


class MergeCandidateItem(Base):
    __tablename__ = "merge_candidate_items"
    __table_args__ = (
        UniqueConstraint(
            "merge_candidate_id", "resource_id", name="uc_merge_candidate_resource_id"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    merge_candidate_id: Mapped[int] = mapped_column(ForeignKey(MergeCandidate.id))
    resource_id: Mapped[int] = mapped_column(ForeignKey(Resource.id))
    position: Mapped[int]
