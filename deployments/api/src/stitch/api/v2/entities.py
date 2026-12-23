from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from stitch.api.entities import (
    FieldComparisonView,
    MergeCandidateCreateRequest,
    MergeCandidateReviewRequest,
    MergeCandidateStatus,
    OGFieldFilterOptionsResponse,
    PaginatedResponse,
    SetFieldPriorityRequest,
)
from stitch.ogsi.model import (
    OGFieldDetailView,
    OGFieldListItemView,
    OGFieldName,
    OGFieldSource,
    OGFieldSourceValueView,
    OGFieldSourceView,
)


class ErrorResponse(BaseModel):
    detail: str


class V2PaginatedResponse[T](PaginatedResponse[T]):
    filter_options: OGFieldFilterOptionsResponse


class ResourcePaginatedResponse(V2PaginatedResponse[OGFieldListItemView]):
    pass


class SourcePaginatedResponse(V2PaginatedResponse[OGFieldSourceView]):
    pass


class SourceAdditions(BaseModel, extra="forbid"):
    source_data: list[int | OGFieldSource] = Field(min_length=1)


class FieldPriority(SetFieldPriorityRequest, extra="forbid"):
    field: OGFieldName


class ResourceSources(BaseModel):
    source_data: list[OGFieldSourceView]


class ResourceDetail(OGFieldDetailView):
    priorities: dict[str, list[OGFieldSourceValueView]]


class Merge(BaseModel):
    id: int
    resource_ids: list[int]
    status: MergeCandidateStatus
    review_notes: str | None = None
    created: datetime
    updated: datetime
    created_by_id: int
    last_updated_by_id: int
    reviewed_at: datetime | None = None
    reviewed_by_id: int | None = None


class MergeListItem(Merge):
    name: str | None = None


class MergeQueryParams(BaseModel):
    resource_id: int | None = None


class MergeDetail(MergeListItem):
    compare: list[FieldComparisonView]


class MergeList(BaseModel):
    items: list[MergeListItem]
    status_counts: dict[MergeCandidateStatus, int]


class MergeSuggestions(BaseModel):
    match_groups: list[list[int]]


class MergeCreate(MergeCandidateCreateRequest, extra="forbid"):
    pass


class RelatedMergeCreate(BaseModel, extra="forbid"):
    resource_ids: list[int] = Field(min_length=1)


class MergeDeny(MergeCandidateReviewRequest, extra="forbid"):
    status: Literal["DENIED"]


class MergeApproval(MergeCandidateReviewRequest, extra="forbid"):
    constituents: list[int] = Field(min_length=2)
