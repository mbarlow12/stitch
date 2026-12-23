from collections import Counter
from collections.abc import Collection, Iterable, Sequence
from typing import Any, Never

from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from stitch.api.entities import (
    FILTER_OPTION_FIELDS,
    ComparisonValueView,
    FieldComparisonView,
    MergeCandidateStatus,
    OGFieldFilterOptionsResponse,
    OGFieldQueryParams,
    OGFieldResourceQueryParams,
)
from stitch.api.errors import (
    ResourceNotFoundError,
    SourceIntegrityError,
    SourceNotFoundError,
    UnsupportedAccessError,
)
from stitch.api.v2.entities import (
    Merge,
    MergeCreate,
    MergeDeny,
    MergeDetail,
    MergeList,
    MergeListItem,
    MergeQueryParams,
    ResourceDetail,
    ResourcePaginatedResponse,
    SourceAdditions,
    SourcePaginatedResponse,
)
from stitch.api.v2.ogsi.visibility import Visibility
from stitch.api.v2.typings import AuthenticatedUser
from stitch.ogsi.model import (
    OG_FIELD_SOURCE_VIEW_ADAPTER,
    OGFieldListItemView,
    OGFieldName,
    OGFieldSource,
    OGFieldSourceValueView,
    OGFieldSourceView,
)
from stitch.ogsi.model.og_field import OilGasFieldBase

from . import queries, writes
from .tables import MergeCandidate
from .typings import Repository

_SOURCE_ADAPTER: TypeAdapter[OGFieldSource] = TypeAdapter(OGFieldSource)
_BLANK = dict.fromkeys(OilGasFieldBase.model_fields)


class SQLAlchemyResourceRepository_(
    Repository[
        SourceAdditions,
        Never,
        OGFieldResourceQueryParams,
        ResourceDetail,
        ResourcePaginatedResponse,
        frozenset[Visibility],
    ]
):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, id: int, visibility: frozenset[Visibility]) -> ResourceDetail:
        set_id = await _visibility_set_id(self._session, visibility)
        current_id = await self._session.scalar(queries.current_resource_id(id))
        if current_id is None:
            raise ResourceNotFoundError(f"No Resource with id `{id}` found.")
        result = await self._session.execute(
            queries.select_candidates(set_id, [current_id])
        )
        candidates = result.all()
        by_field: dict[str, list[Any]] = {field: [] for field in _BLANK}
        for row in candidates:
            by_field[row.attribute].append(row)
        winners = {field: rows[0] for field, rows in by_field.items() if rows}
        values = {field: row.value for field, row in winners.items()}
        origins = {field: row.source for field, row in winners.items()}
        return ResourceDetail(
            id=current_id,
            requested_resource_id=id if id != current_id else None,
            data=OilGasFieldBase(**(_BLANK | values)),
            provenance=_BLANK | origins,
            source_data=_source_views(candidates),
            priorities={field: _ranked(rows) for field, rows in by_field.items()},
        )

    async def query(
        self, params: OGFieldResourceQueryParams, visibility: frozenset[Visibility]
    ) -> ResourcePaginatedResponse:
        set_id = await _visibility_set_id(self._session, visibility)
        rows = await self._session.scalars(queries.select_resources(set_id, params))
        total = await self._session.scalar(queries.count_resources(set_id, params))
        options = await self._session.execute(
            queries.resource_filter_options(set_id, params)
        )
        return ResourcePaginatedResponse(
            items=[
                OGFieldListItemView(
                    id=row.resource_id,
                    data=OilGasFieldBase.model_validate(row, from_attributes=True),
                    provenance=_BLANK | row.provenance,
                )
                for row in rows
            ],
            total_count=total or 0,
            page=params.page,
            page_size=params.page_size,
            filter_options=_filter_options(options),
        )

    async def create(
        self,
        user: AuthenticatedUser,
        request: SourceAdditions,
        visibility: frozenset[Visibility],
    ) -> int:
        source_ids = await _save_sources(
            self._session, user, request.source_data, visibility
        )
        return await writes.add_sources(self._session, user.id, source_ids)

    async def update(
        self,
        id: int,
        user: AuthenticatedUser,
        request: Never,
        visibility: frozenset[Visibility],
    ) -> None:
        raise NotImplementedError("Resources have no fields of their own to update.")


class SQLAlchemySourceRepository_(
    Repository[
        OGFieldSource,
        Never,
        OGFieldQueryParams,
        OGFieldSource,
        SourcePaginatedResponse,
        frozenset[Visibility],
    ]
):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, id: int, visibility: frozenset[Visibility]) -> OGFieldSource:
        result = await self._session.execute(queries.select_source(id, visibility))
        row = result.one_or_none()
        if row is None:
            raise SourceNotFoundError(f"No OG Field Source found for id `{id}`")
        source = {"id": id, "source": row.source, "source_record": row.source_record}
        return _SOURCE_ADAPTER.validate_python(_BLANK | row.attributes | source)

    async def query(
        self, params: OGFieldQueryParams, visibility: frozenset[Visibility]
    ) -> SourcePaginatedResponse:
        set_id = await _visibility_set_id(self._session, visibility)
        rows = await self._session.execute(queries.select_sources(set_id, params))
        total = await self._session.scalar(queries.count_sources(set_id, params))
        options = await self._session.execute(
            queries.source_filter_options(set_id, params)
        )
        return SourcePaginatedResponse(
            items=[_source_view(row.id, row.source, row.attributes) for row in rows],
            total_count=total or 0,
            page=params.page,
            page_size=params.page_size,
            filter_options=_filter_options(options),
        )

    async def create(
        self,
        user: AuthenticatedUser,
        request: OGFieldSource,
        visibility: frozenset[Visibility],
    ) -> int:
        [id] = await writes.create_sources(self._session, user.id, [request])
        return id

    async def update(
        self,
        id: int,
        user: AuthenticatedUser,
        request: Never,
        visibility: frozenset[Visibility],
    ) -> None:
        raise NotImplementedError("Sources cannot be changed after creation.")


class SQLAlchemyMergeRepository_(
    Repository[
        MergeCreate,
        MergeCreate | MergeDeny,
        MergeQueryParams,
        MergeDetail,
        MergeList,
        frozenset[Visibility],
    ]
):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, id: int, visibility: frozenset[Visibility]) -> MergeDetail:
        set_id = await _visibility_set_id(self._session, visibility)
        result = await self._session.execute(
            queries.select_merge_candidates(set_id).where(MergeCandidate.id == id)
        )
        row = result.one_or_none()
        if row is None:
            raise ResourceNotFoundError(f"No merge candidate found for id = {id}.")
        candidate, name = row
        candidates = await self._session.execute(
            queries.select_candidates(set_id, candidate.resource_ids)
        )
        return MergeDetail(
            **_merge_list_item(candidate, name).model_dump(),
            compare=_compare(candidate.resource_ids, candidates.all()),
        )

    async def query(
        self, params: MergeQueryParams, visibility: frozenset[Visibility]
    ) -> MergeList:
        set_id = await _visibility_set_id(self._session, visibility)
        rows = await self._session.execute(
            queries.select_merge_candidates(set_id, params.resource_id)
        )
        items = [_merge_list_item(candidate, name) for candidate, name in rows]
        counts = Counter(item.status for item in items)
        return MergeList(
            items=items,
            status_counts={status: counts[status] for status in MergeCandidateStatus},
        )

    async def create(
        self,
        user: AuthenticatedUser,
        request: MergeCreate,
        visibility: frozenset[Visibility],
    ) -> int:
        return await writes.create_merge_candidate(
            self._session, user.id, request.resource_ids
        )

    async def update(
        self,
        id: int,
        user: AuthenticatedUser,
        request: MergeCreate | MergeDeny,
        visibility: frozenset[Visibility],
    ) -> None:
        if isinstance(request, MergeDeny):
            await writes.deny_merge_candidate(
                self._session, user.id, id, request.review_notes
            )
        else:
            await writes.replace_merge_candidate(
                self._session, user.id, id, request.resource_ids
            )


class OilGasFieldPersistence_:
    def __init__(self, session: AsyncSession) -> None:
        self.resources = SQLAlchemyResourceRepository_(session)
        self.sources = SQLAlchemySourceRepository_(session)
        self.merges = SQLAlchemyMergeRepository_(session)
        self._session = session

    async def add_sources(
        self,
        resource_id: int,
        user: AuthenticatedUser,
        sources: Sequence[int | OGFieldSource],
        visibility: frozenset[Visibility],
    ) -> None:
        source_ids = await _save_sources(self._session, user, sources, visibility)
        await writes.add_sources(self._session, user.id, source_ids, resource_id)

    async def set_source_priority(
        self,
        resource_id: int,
        user: AuthenticatedUser,
        attribute: OGFieldName,
        source_ids: Sequence[int],
        visibility: frozenset[Visibility],
    ) -> None:
        await writes.reorder_field(
            self._session, user.id, resource_id, attribute, source_ids
        )

    async def suggest_merges(
        self, visibility: frozenset[Visibility]
    ) -> list[list[int]]:
        matches = await self._session.scalars(
            queries.resources_sharing_a_name(visibility)
        )
        result = await self._session.execute(
            select(MergeCandidate.resource_ids, MergeCandidate.status)
        )
        proposed = result.all()
        denied = [
            set(row.resource_ids)
            for row in proposed
            if row.status == MergeCandidateStatus.DENIED
        ]
        groups = [_without_denied(group, denied) for group in _connected(matches)]
        existing = [row.resource_ids for row in proposed]
        return sorted(
            group for group in groups if len(group) > 1 and group not in existing
        )

    async def approve_merge(
        self,
        user: AuthenticatedUser,
        resource_ids: Sequence[int],
        review_notes: str | None = None,
    ) -> int:
        return await writes.approve_merge_candidate(
            self._session, user.id, resource_ids, review_notes
        )

    async def release(self) -> None:
        await self._session.rollback()


async def _visibility_set_id(
    session: AsyncSession, visibility: frozenset[Visibility]
) -> int:
    set_id = await session.scalar(queries.visibility_set_for(visibility))
    if set_id is None:
        raise UnsupportedAccessError(
            "This account can't view oil & gas field data, because its source "
            "permissions don't match a supported access level. Ask an administrator "
            "to update them."
        )
    return set_id


async def _save_sources(
    session: AsyncSession,
    user: AuthenticatedUser,
    sources: Sequence[int | OGFieldSource],
    visibility: frozenset[Visibility],
) -> list[int]:
    """Create the new sources and check that the user can see the existing ones."""
    existing = {source for source in sources if isinstance(source, int)}
    new = [source for source in sources if not isinstance(source, int)]
    if any(source.id is not None for source in new):
        raise SourceIntegrityError("New sources cannot have an id.")
    readable = await session.scalars(queries.readable_source_ids(existing, visibility))
    if existing - set(readable):
        raise SourceNotFoundError("One or more sources were not found.")
    return [*existing, *await writes.create_sources(session, user.id, new)]


def _source_view(id: int, source: str, attributes: dict[Any, Any]) -> OGFieldSourceView:
    return OG_FIELD_SOURCE_VIEW_ADAPTER.validate_python(
        _BLANK | attributes | {"id": id, "source": source}
    )


def _default_order(row: Any) -> tuple[int, int]:
    return row.default_priority, row.source_id


def _source_views(candidates: Iterable[Any]) -> list[OGFieldSourceView]:
    sources: dict[tuple[int, str], dict[str, Any]] = {}
    for row in sorted(candidates, key=_default_order):
        attributes = sources.setdefault((row.source_id, row.source), {})
        attributes[row.attribute] = row.value
    return [_source_view(*key, attributes) for key, attributes in sources.items()]


def _ranked(candidates: list[Any]) -> list[OGFieldSourceValueView]:
    is_override = candidates != sorted(candidates, key=_default_order)
    return [
        OGFieldSourceValueView(
            source=row.source,
            source_id=row.source_id,
            value=row.value,
            priority=rank,
            is_override=is_override,
        )
        for rank, row in enumerate(candidates)
    ]


def _filter_options(rows: Iterable[Any]) -> OGFieldFilterOptionsResponse:
    options: dict[str, list[str]] = {field: [] for field in FILTER_OPTION_FIELDS}
    for field, value in rows:
        options[field].append(value)
    return OGFieldFilterOptionsResponse(
        **{field: sorted(values) for field, values in options.items()}
    )


def _merge_list_item(candidate: MergeCandidate, name: str | None) -> MergeListItem:
    merge = Merge.model_validate(candidate, from_attributes=True)
    return MergeListItem(**merge.model_dump(), name=name)


def _compare(
    resource_ids: Sequence[int], candidates: Sequence[Any]
) -> list[FieldComparisonView]:
    comparison = []
    for field in OilGasFieldBase.model_fields:
        rows = [row for row in candidates if row.attribute == field]
        winners = {row.resource_id: row.value for row in reversed(rows)}
        values = [winners.get(id) for id in resource_ids]
        comparison.append(
            FieldComparisonView(
                field=field,
                status="match" if all(v == values[0] for v in values) else "different",
                values=[
                    ComparisonValueView(
                        resource_id=row.resource_id,
                        source=row.source,
                        source_id=row.source_id,
                        value=row.value,
                        priority=row.default_priority,
                    )
                    for row in sorted(rows, key=_default_order)
                ],
            )
        )
    return comparison


def _connected(groups: Iterable[Collection[int]]) -> list[list[int]]:
    """Join groups that share a resource."""
    joined: dict[int, set[int]] = {}
    for group in groups:
        combined = set(group).union(*(joined.get(id, ()) for id in group))
        joined.update(dict.fromkeys(combined, combined))
    return [sorted(group) for id, group in joined.items() if id == min(group)]


def _without_denied(group: list[int], denied: list[set[int]]) -> list[int]:
    """Leave out resources whose merge with an earlier one was denied."""
    kept: list[int] = []
    for id in group:
        if not any(id in ids and ids.intersection(kept) for ids in denied):
            kept.append(id)
    return kept
