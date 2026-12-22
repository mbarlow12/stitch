from math import ceil
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, computed_field

from stitch.ogsi.model import (
    SOURCE_PRIORITY,
    OGFieldSourceValueView,
)
from stitch.ogsi.model.types import (
    FieldStatus,
    LocationType,
    OGSISrcKey,
    PrimaryHydrocarbonGroup,
    ProductionConventionality,
)

OGSI_SOURCE_DEFAULT: tuple[OGSISrcKey, ...] = SOURCE_PRIORITY


class Timestamped(BaseModel):
    created: datetime = Field(default_factory=datetime.now)
    updated: datetime = Field(default_factory=datetime.now)




class User(BaseModel):
    id: int = Field(...)
    sub: str = Field(...)
    role: str | None = None
    email: EmailStr | None = None
    name: str | None = None


class TokenClaimsView(BaseModel):
    sub: str
    email: str | None = None
    name: str | None = None
    permissions: list[str] = Field(default_factory=list)
    raw: dict[str, Any] = Field(default_factory=dict)


class AuthMeView(BaseModel):
    user: User | None = None
    claims: TokenClaimsView


class PaginationParams(BaseModel):
    page: int = Field(1, ge=1)
    page_size: int = Field(50, ge=1, le=200)

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size

    @property
    def limit(self) -> int:
        return self.page_size


class PaginatedResponse[T](BaseModel):
    items: list[T]
    total_count: int
    page: int
    page_size: int

    @computed_field
    @property
    def total_pages(self) -> int:
        return ceil(self.total_count / self.page_size)


SortableField = Literal[
    "name",
    "name_local",
    "basin",
    "state_province",
    "region",
    "id",
    "country",
    "field_status",
    "location_type",
    "production_conventionality",
    "primary_hydrocarbon_group",
    "discovery_year",
    "production_start_year",
    "fid_year",
    "latitude",
    "longitude",
    "resource_id",
]


class OGFieldFilterParams(BaseModel):

    q: str | None = None
    id: int | None = None
    name: str | None = None
    name_local: str | None = None
    basin: list[str] | None = None
    state_province: list[str] | None = None
    region: list[str] | None = None
    country: list[str] | None = None
    field_status: list[FieldStatus] | None = None
    location_type: LocationType | None = None
    production_conventionality: ProductionConventionality | None = None
    primary_hydrocarbon_group: list[PrimaryHydrocarbonGroup] | None = None


class OGFieldSortParams(BaseModel):
    sort_by: SortableField = "name"
    sort_order: Literal["asc", "desc"] = "asc"


class OGFieldResourceQueryParams(
    PaginationParams, OGFieldFilterParams, OGFieldSortParams
):
    pass


class OGFieldQueryParams(OGFieldResourceQueryParams):
    source: list[OGSISrcKey] = Field(default_factory=lambda: list(OGSI_SOURCE_DEFAULT))


class OGFieldFilterOptionsResponse(BaseModel):

    basin: list[str]
    country: list[str]
    field_status: list[str]
    primary_hydrocarbon_group: list[str]
    region: list[str]
    state_province: list[str]


FILTER_OPTION_FIELDS: tuple[str, ...] = tuple(OGFieldFilterOptionsResponse.model_fields)


class MergeCandidateStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    DENIED = "DENIED"


class MergeCandidateCreateRequest(BaseModel):
    resource_ids: list[int] = Field(..., min_length=2)


class MergeCandidateReviewRequest(BaseModel):
    review_notes: str | None = None


class SetFieldPriorityRequest(BaseModel):

    ordered_source_pks: list[int]


class MergeCandidateView(BaseModel):
    id: int
    resource_ids: list[int]
    status: MergeCandidateStatus
    review_notes: str | None = None
    merged_resource_id: int | None = None
    created: datetime
    updated: datetime
    created_by_id: int
    last_updated_by_id: int
    reviewed_at: datetime | None = None
    reviewed_by_id: int | None = None


class MergeCandidateListItemView(MergeCandidateView):

    name: str | None = None


class MergeCandidateFilterParams(BaseModel):

    status: list[MergeCandidateStatus] | None = None
    q: str | None = None


class MergeCandidateSortParams(BaseModel):
    sort_by: Literal["created", "reviewed_at", "name", "status"] = "created"
    sort_order: Literal["asc", "desc"] = "desc"


class MergeCandidateQueryParams(
    PaginationParams, MergeCandidateFilterParams, MergeCandidateSortParams
):
    pass


class MergeCandidatePage(PaginatedResponse[MergeCandidateListItemView]):

    status_counts: dict[MergeCandidateStatus, int]


class ComparisonValueView(OGFieldSourceValueView):

    resource_id: int


class FieldComparisonView(BaseModel):

    field: str
    status: Literal["match", "different"]
    values: list[ComparisonValueView]


class MergeCandidateDetailView(MergeCandidateListItemView):
    compare: list[FieldComparisonView]


class MergeReviewRequest(BaseModel):

    model_config = ConfigDict(extra="forbid")

    status: Literal[MergeCandidateStatus.APPROVED, MergeCandidateStatus.DENIED]
    review_notes: str | None = None


class MergeSuggestions(BaseModel):

    groups: list[list[int]]
    already_queued: int


class MergesCreatedResponse(BaseModel):
    created: list[MergeCandidateView]
    skipped: list[list[int]]
