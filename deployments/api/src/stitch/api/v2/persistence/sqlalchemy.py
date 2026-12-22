from collections.abc import Sequence

from sqlalchemy.ext.asyncio import AsyncSession
from stitch.api import entities as live
from stitch.api import llm
from stitch.api.db import link_actions
from stitch.api.db import merge_candidate_actions as merges
from stitch.api.db import og_field_resource_actions as resources
from stitch.api.db import og_field_source_actions as sources
from stitch.api.db.utils import OG_FIELD_SOURCE_VIEW_ADAPTER, resource_to_detail_view
from stitch.api.entities import (
    MergeCandidateStatus,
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


class SQLAlchemyResourceRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_page(
        self, params: OGFieldQueryParams, visibility: frozenset[Visibility]
    ) -> PaginatedResponse[OGFieldListItemView]:
        items, total_count = await resources.query(
            session=self._session, params=params, licensed_sources=visibility
        )
        return PaginatedResponse(
            items=items,
            total_count=total_count,
            page=params.page,
            page_size=params.page_size,
        )

    async def filter_options(
        self, params: OGFieldFilterParams, visibility: frozenset[Visibility]
    ) -> OGFieldFilterOptionsResponse:
        options = await resources.filter_options(
            session=self._session, params=params, licensed_sources=visibility
        )
        return OGFieldFilterOptionsResponse(**options)

    async def create_resource(
        self, user: User, resource: OGFieldResource
    ) -> OGFieldResourceView:
        return await resources.create(
            session=self._session, user=user, resource=resource
        )

    async def get_detail(
        self, id: int, visibility: frozenset[Visibility]
    ) -> OGFieldDetailView:
        """A merged-away ``id`` returns the resource it was merged into, with
        ``requested_resource_id`` set to ``id``."""
        resource = await resources.get_resolved(
            session=self._session, id=id, licensed_sources=visibility
        )
        return resource_to_detail_view(
            resource=resource,
            requested_resource_id=id if resource.id != id else None,
        )

    async def list_sources(
        self, id: int, visibility: frozenset[Visibility]
    ) -> list[OGFieldSource]:
        resource = await resources.get_resolved(
            session=self._session, id=id, licensed_sources=visibility
        )
        return list(resource.source_data)

    async def create_source(
        self, id: int, user: User, source: OGFieldSource
    ) -> OGFieldSourceView:
        return OG_FIELD_SOURCE_VIEW_ADAPTER.validate_python(
            await sources.create_and_attach_source(
                session=self._session, user=user, source=source, resource_id=id
            )
        )

    async def list_field_values(
        self, id: int, field: OGFieldName, visibility: frozenset[Visibility]
    ) -> list[OGFieldSourceValueView]:
        return await resources.field_source_values(
            session=self._session, id=id, field=field, licensed_sources=visibility
        )

    async def reorder_field_values(
        self,
        id: int,
        user: User,
        field: OGFieldName,
        ordered_source_pks: Sequence[int],
        visibility: frozenset[Visibility],
    ) -> list[OGFieldSourceValueView]:
        return await resources.set_field_source_priority(
            session=self._session,
            user=user,
            id=id,
            field=field,
            ordered_source_pks=ordered_source_pks,
            licensed_sources=visibility,
        )

    async def get_suggestion_context(
        self, id: int, visibility: frozenset[Visibility]
    ) -> llm.OGFieldSuggestable:
        resource = await resources.get_resolved(self._session, id, visibility)
        return llm.OGFieldSuggestable(**resource_to_detail_view(resource).model_dump())

    # Used only by the draft API in v2/routers, which isn't mounted.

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


class SQLAlchemySourceRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_page(
        self, params: OGFieldQueryParams, visibility: frozenset[Visibility]
    ) -> PaginatedResponse[OGFieldSourceView]:
        items, total_count = await sources.query(
            session=self._session, params=params, licensed_sources=visibility
        )
        return PaginatedResponse(
            items=list(items),
            total_count=total_count,
            page=params.page,
            page_size=params.page_size,
        )

    async def get_record(
        self, id: int, visibility: frozenset[Visibility]
    ) -> OGFieldSource:
        return await sources.get_source_detail(
            session=self._session, id=id, licensed_sources=visibility
        )

    # Used only by the draft API in v2/routers, which isn't mounted.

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

    async def list_page(
        self,
        params: live.MergeCandidateQueryParams,
        visibility: frozenset[Visibility],
    ) -> live.MergeCandidatePage:
        return await merges.list_merge_candidates(
            session=self._session, params=params, licensed_sources=visibility
        )

    async def create_many(
        self, user: User, groups: Sequence[live.MergeCandidateCreateRequest]
    ) -> live.MergesCreatedResponse:
        """Queue each group, skipping any that already has a merge."""
        queued = await merges.existing_candidate_resource_sets(session=self._session)
        created: list[live.MergeCandidateView] = []
        skipped: list[list[int]] = []
        for group in groups:
            resource_set = frozenset(group.resource_ids)
            if resource_set in queued:
                skipped.append(group.resource_ids)
                continue
            queued.add(resource_set)
            created.append(
                await merges.create_merge_candidate(
                    session=self._session, user=user, request=group
                )
            )
        return live.MergesCreatedResponse(created=created, skipped=skipped)

    async def suggest_groups(
        self, visibility: frozenset[Visibility]
    ) -> live.MergeSuggestions:
        groups = await link_actions.match(
            session=self._session, licensed_sources=visibility
        )
        queued = await merges.existing_candidate_resource_sets(session=self._session)
        new_groups = [list(group) for group in groups if frozenset(group) not in queued]
        return live.MergeSuggestions(
            groups=new_groups, already_queued=len(groups) - len(new_groups)
        )

    async def get_detail(
        self, id: int, visibility: frozenset[Visibility]
    ) -> live.MergeCandidateDetailView:
        return await merges.get_merge_candidate(
            session=self._session, candidate_id=id, licensed_sources=visibility
        )

    async def review(
        self, id: int, user: User, request: live.MergeReviewRequest
    ) -> live.MergeCandidateView:
        decide = (
            merges.approve_merge_candidate
            if request.status == MergeCandidateStatus.APPROVED
            else merges.deny_merge_candidate
        )
        return await decide(
            session=self._session,
            user=user,
            candidate_id=id,
            request=live.MergeCandidateReviewRequest(review_notes=request.review_notes),
        )

    # Used only by the draft API in v2/routers, which isn't mounted.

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
