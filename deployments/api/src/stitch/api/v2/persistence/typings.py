from collections.abc import Sequence
from typing import Protocol

from stitch.api import entities as live
from stitch.api import llm
from stitch.api.entities import (
    OGFieldFilterOptionsResponse,
    OGFieldFilterParams,
    OGFieldQueryParams,
    OGFieldResourceQueryParams,
    PaginatedResponse,
    User,
)
from stitch.api.v2.entities import (
    FieldPriority,
    Merge,
    MergeApproval,
    MergeCreate,
    MergeDeny,
    MergeDetail,
    MergeList,
    MergeSuggestions,
    ResourceDetail,
    ResourcePaginatedResponse,
    ResourceSources,
    SourceAdditions,
    SourcePaginatedResponse,
)
from stitch.api.v2.ogsi.visibility import Visibility
from stitch.api.v2.typings import AuthenticatedUser
from stitch.ogsi.model import (
    OGFieldDetailView,
    OGFieldListItemView,
    OGFieldName,
    OGFieldResource,
    OGFieldResourceView,
    OGFieldSource,
    OGFieldSourceValueView,
    OGFieldSourceView,
)


class ResourceRepository(Protocol):
    async def list_page(
        self, params: OGFieldQueryParams, visibility: frozenset[Visibility]
    ) -> PaginatedResponse[OGFieldListItemView]: ...
    async def filter_options(
        self, params: OGFieldFilterParams, visibility: frozenset[Visibility]
    ) -> OGFieldFilterOptionsResponse: ...
    async def create_resource(
        self, user: User, resource: OGFieldResource
    ) -> OGFieldResourceView: ...
    async def get_detail(
        self, id: int, visibility: frozenset[Visibility]
    ) -> OGFieldDetailView: ...
    async def list_sources(
        self, id: int, visibility: frozenset[Visibility]
    ) -> list[OGFieldSource]: ...
    async def create_source(
        self, id: int, user: User, source: OGFieldSource
    ) -> OGFieldSourceView: ...
    async def list_field_values(
        self, id: int, field: OGFieldName, visibility: frozenset[Visibility]
    ) -> list[OGFieldSourceValueView]: ...
    async def reorder_field_values(
        self,
        id: int,
        user: User,
        field: OGFieldName,
        ordered_source_pks: Sequence[int],
        visibility: frozenset[Visibility],
    ) -> list[OGFieldSourceValueView]: ...
    async def get_suggestion_context(
        self, id: int, visibility: frozenset[Visibility]
    ) -> llm.OGFieldSuggestable: ...

    # Used only by the draft API in v2/routers, which isn't mounted.
    async def get(
        self, id: int, visibility: frozenset[Visibility]
    ) -> ResourceDetail: ...
    async def query(
        self, params: OGFieldResourceQueryParams, visibility: frozenset[Visibility]
    ) -> ResourcePaginatedResponse: ...
    async def create(
        self,
        user: AuthenticatedUser,
        request: SourceAdditions,
        visibility: frozenset[Visibility],
    ) -> ResourceDetail: ...
    async def add_sources(
        self,
        id: int,
        user: AuthenticatedUser,
        request: SourceAdditions,
        visibility: frozenset[Visibility],
    ) -> None: ...
    async def get_sources(
        self, id: int, visibility: frozenset[Visibility]
    ) -> ResourceSources: ...
    async def set_field_priority(
        self,
        id: int,
        user: AuthenticatedUser,
        request: FieldPriority,
        visibility: frozenset[Visibility],
    ) -> None: ...


class SourceRepository(Protocol):
    async def list_page(
        self, params: OGFieldQueryParams, visibility: frozenset[Visibility]
    ) -> PaginatedResponse[OGFieldSourceView]: ...
    async def get_record(
        self, id: int, visibility: frozenset[Visibility]
    ) -> OGFieldSource: ...

    # Used only by the draft API in v2/routers, which isn't mounted.
    async def create(
        self, user: AuthenticatedUser, source: OGFieldSource
    ) -> OGFieldSourceView: ...
    async def query(
        self, params: OGFieldQueryParams, visibility: frozenset[Visibility]
    ) -> SourcePaginatedResponse: ...
    async def get(
        self,
        id: int,
        visibility: frozenset[Visibility],
        *,
        include_source_record: bool = False,
    ) -> OGFieldSourceView | OGFieldSource: ...


class MergeRepository(Protocol):
    async def list_page(
        self,
        params: live.MergeCandidateQueryParams,
        visibility: frozenset[Visibility],
    ) -> live.MergeCandidatePage: ...
    async def create_many(
        self, user: User, groups: Sequence[live.MergeCandidateCreateRequest]
    ) -> live.MergesCreatedResponse: ...
    async def suggest_groups(
        self, visibility: frozenset[Visibility]
    ) -> live.MergeSuggestions: ...
    async def get_detail(
        self, id: int, visibility: frozenset[Visibility]
    ) -> live.MergeCandidateDetailView: ...
    async def review(
        self, id: int, user: User, request: live.MergeReviewRequest
    ) -> live.MergeCandidateView: ...

    # Used only by the draft API in v2/routers, which isn't mounted.
    async def create(self, user: AuthenticatedUser, request: MergeCreate) -> Merge: ...
    async def list(
        self, visibility: frozenset[Visibility], resource_id: int | None = None
    ) -> MergeList: ...
    async def suggest(self, visibility: frozenset[Visibility]) -> MergeSuggestions: ...
    async def get(self, id: int, visibility: frozenset[Visibility]) -> MergeDetail: ...
    async def replace(
        self, id: int, user: AuthenticatedUser, request: MergeCreate
    ) -> Merge: ...
    async def deny(
        self, id: int, user: AuthenticatedUser, request: MergeDeny
    ) -> Merge: ...
    async def approve(self, user: AuthenticatedUser, request: MergeApproval) -> int: ...
