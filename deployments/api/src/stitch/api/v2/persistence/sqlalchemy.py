from sqlalchemy.ext.asyncio import AsyncSession
from stitch.api import llm
from stitch.api.db import link_actions
from stitch.api.db import merge_candidate_actions as merges
from stitch.api.db import og_field_resource_actions as resources
from stitch.api.db import og_field_source_actions as sources
from stitch.api.db.utils import OG_FIELD_SOURCE_VIEW_ADAPTER, resource_to_detail_view
from stitch.api.entities import (
    MergeCandidateStatus,
    OGFieldFilterOptionsResponse,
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
    MergeListItem,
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


class SQLAlchemyResourceRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, id: int, visibility: frozenset[Visibility]) -> ResourceDetail:
        resource = await resources.get_resolved(self._session, id, visibility)
        detail = resource_to_detail_view(
            resource, requested_resource_id=id if resource.id != id else None
        )
        priorities = await resources.field_priorities(
            self._session, detail.id, visibility
        )
        return ResourceDetail(**detail.model_dump(), priorities=priorities)

    async def query(
        self, params: OGFieldResourceQueryParams, visibility: frozenset[Visibility]
    ) -> ResourcePaginatedResponse:
        items, total = await resources.query(self._session, params, visibility)
        options = await resources.filter_options(self._session, params, visibility)
        return ResourcePaginatedResponse(
            items=items,
            total_count=total,
            page=params.page,
            page_size=params.page_size,
            filter_options=OGFieldFilterOptionsResponse.model_validate(options),
        )

    async def create(
        self,
        user: AuthenticatedUser,
        request: SourceAdditions,
        visibility: frozenset[Visibility],
    ) -> ResourceDetail:
        id = await sources.add_sources(
            self._session, user, request.source_data, visibility
        )
        return await self.get(id, visibility)

    async def add_sources(
        self,
        id: int,
        user: AuthenticatedUser,
        request: SourceAdditions,
        visibility: frozenset[Visibility],
    ) -> None:
        await sources.add_sources(
            self._session, user, request.source_data, visibility, id
        )

    async def get_sources(
        self, id: int, visibility: frozenset[Visibility]
    ) -> ResourceSources:
        resource = await resources.get_resolved(self._session, id, visibility)
        return ResourceSources(
            source_data=resource_to_detail_view(resource).source_data
        )

    async def set_field_priority(
        self,
        id: int,
        user: AuthenticatedUser,
        request: FieldPriority,
        visibility: frozenset[Visibility],
    ) -> None:
        await resources.set_field_source_priority(
            self._session,
            user,
            id,
            request.field,
            request.ordered_source_pks,
            visibility,
        )

    async def get_suggestion_context(
        self, id: int, visibility: frozenset[Visibility]
    ) -> llm.OGFieldSuggestable:
        resource = await resources.get_resolved(self._session, id, visibility)
        return llm.OGFieldSuggestable(**resource_to_detail_view(resource).model_dump())


class SQLAlchemySourceRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self, user: AuthenticatedUser, source: OGFieldSource
    ) -> OGFieldSourceView:
        saved = await sources.create_source(self._session, user, source)
        return OG_FIELD_SOURCE_VIEW_ADAPTER.validate_python(saved)

    async def query(
        self, params: OGFieldQueryParams, visibility: frozenset[Visibility]
    ) -> SourcePaginatedResponse:
        items, total, options = await sources.search_sources(
            self._session, params, visibility
        )
        return SourcePaginatedResponse(
            items=[
                OG_FIELD_SOURCE_VIEW_ADAPTER.validate_python(item) for item in items
            ],
            total_count=total,
            page=params.page,
            page_size=params.page_size,
            filter_options=OGFieldFilterOptionsResponse.model_validate(options),
        )

    async def get(
        self,
        id: int,
        visibility: frozenset[Visibility],
        *,
        include_source_record: bool = False,
    ) -> OGFieldSourceView | OGFieldSource:
        source = await sources.get_source(self._session, id, visibility)
        if include_source_record:
            return source
        return OG_FIELD_SOURCE_VIEW_ADAPTER.validate_python(source)


class SQLAlchemyMergeRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, user: AuthenticatedUser, request: MergeCreate) -> Merge:
        created = await merges.create_merge_candidate(self._session, user, request)
        return Merge.model_validate(created, from_attributes=True)

    async def list(
        self, visibility: frozenset[Visibility], resource_id: int | None = None
    ) -> MergeList:
        candidates = await merges.all_merge_candidates(
            self._session, visibility, resource_id
        )
        counts = dict.fromkeys(MergeCandidateStatus, 0)
        items = []
        for candidate in candidates:
            counts[candidate.status] += 1
            items.append(MergeListItem.model_validate(candidate, from_attributes=True))
        return MergeList(items=items, status_counts=counts)

    async def suggest(self, visibility: frozenset[Visibility]) -> MergeSuggestions:
        groups = await link_actions.match(self._session, visibility)
        existing = await merges.existing_candidate_resource_sets(self._session)
        return MergeSuggestions(
            match_groups=[
                list(group) for group in groups if frozenset(group) not in existing
            ]
        )

    async def get(self, id: int, visibility: frozenset[Visibility]) -> MergeDetail:
        detail = await merges.get_merge_candidate(self._session, id, visibility)
        return MergeDetail.model_validate(detail, from_attributes=True)

    async def replace(
        self, id: int, user: AuthenticatedUser, request: MergeCreate
    ) -> Merge:
        updated = await merges.replace_merge_candidate(self._session, user, id, request)
        return Merge.model_validate(updated, from_attributes=True)

    async def deny(self, id: int, user: AuthenticatedUser, request: MergeDeny) -> Merge:
        denied = await merges.deny_merge_candidate(self._session, user, id, request)
        return Merge.model_validate(denied, from_attributes=True)

    async def approve(self, user: AuthenticatedUser, request: MergeApproval) -> int:
        candidate_id = await merges.pending_candidate_id(
            self._session, request.constituents
        )
        approved = await merges.approve_merge_candidate(
            self._session, user, candidate_id, request
        )
        assert approved.merged_resource_id is not None
        return approved.merged_resource_id
