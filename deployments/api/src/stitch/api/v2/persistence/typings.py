from collections.abc import Sequence
from typing import Any, Never, Protocol

from stitch.api import entities as live
from stitch.api import llm
from stitch.api.entities import (
    OGFieldQueryParams,
    OGFieldResourceQueryParams,
    PaginatedResponse,
    User,
)
from stitch.api.v2.entities import (
    MergeCreate,
    MergeDeny,
    MergeDetail,
    MergeList,
    MergeQueryParams,
    ResourceDetail,
    ResourcePaginatedResponse,
    SourceAdditions,
    SourcePaginatedResponse,
)
from stitch.api.v2.ogsi.visibility import Visibility
from stitch.api.v2.typings import AuthenticatedUser
from stitch.ogsi.model import (
    OGFieldDetailView,
    OGFieldName,
    OGFieldResource,
    OGFieldResourceView,
    OGFieldSource,
    OGFieldSourceValueView,
    OGFieldSourceView,
)


class Repository[TCreate, TUpdate, TQuery, TDetail, TPage, TVisibility](Protocol):
    async def get(self, id: int, visibility: TVisibility) -> TDetail: ...
    async def query(self, params: TQuery, visibility: TVisibility) -> TPage: ...
    async def create(
        self, user: AuthenticatedUser, request: TCreate, visibility: TVisibility
    ) -> int: ...
    async def update(
        self,
        id: int,
        user: AuthenticatedUser,
        request: TUpdate,
        visibility: TVisibility,
    ) -> None: ...


type AnyRepository = Repository[Any, Any, Any, Any, Any, Any]


class PersistenceLayer[
    TResources: AnyRepository,
    TSources: AnyRepository,
    TMerges: AnyRepository,
    TSource,
    TAttribute: str,
    TVisibility,
](Protocol):
    @property
    def resources(self) -> TResources: ...
    @property
    def sources(self) -> TSources: ...
    @property
    def merges(self) -> TMerges: ...

    async def add_sources(
        self,
        resource_id: int,
        user: AuthenticatedUser,
        sources: Sequence[int | TSource],
        visibility: TVisibility,
    ) -> None: ...
    async def set_source_priority(
        self,
        resource_id: int,
        user: AuthenticatedUser,
        attribute: TAttribute,
        source_ids: Sequence[int],
        visibility: TVisibility,
    ) -> None: ...
    async def suggest_merges(self, visibility: TVisibility) -> list[list[int]]: ...
    async def approve_merge(
        self,
        user: AuthenticatedUser,
        resource_ids: Sequence[int],
        review_notes: str | None = None,
    ) -> int: ...
    async def release(self) -> None: ...


class ResourceRepository(
    Repository[
        SourceAdditions,
        Never,
        OGFieldResourceQueryParams,
        ResourceDetail,
        ResourcePaginatedResponse,
        frozenset[Visibility],
    ],
    Protocol,
):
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


class SourceRepository(
    Repository[
        OGFieldSource,
        Never,
        OGFieldQueryParams,
        OGFieldSource,
        SourcePaginatedResponse,
        frozenset[Visibility],
    ],
    Protocol,
):
    async def list_page(
        self, params: OGFieldQueryParams, visibility: frozenset[Visibility]
    ) -> PaginatedResponse[OGFieldSourceView]: ...
    async def get_record(
        self, id: int, visibility: frozenset[Visibility]
    ) -> OGFieldSource: ...


class MergeRepository(
    Repository[
        MergeCreate,
        MergeCreate | MergeDeny,
        MergeQueryParams,
        MergeDetail,
        MergeList,
        frozenset[Visibility],
    ],
    Protocol,
):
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
