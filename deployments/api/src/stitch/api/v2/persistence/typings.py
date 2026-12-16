from typing import Protocol

from stitch.api import llm
from stitch.api.entities import (
    OGFieldQueryParams,
    OGFieldResourceQueryParams,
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
from stitch.ogsi.model import OGFieldSource, OGFieldSourceView


class ResourceRepository(Protocol):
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
    async def get_suggestion_context(
        self, id: int, visibility: frozenset[Visibility]
    ) -> llm.OGFieldSuggestable: ...


class SourceRepository(Protocol):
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
