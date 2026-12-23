from collections.abc import Callable, Collection, Sequence
from typing import Any

from sqlalchemy import (
    ColumnElement,
    CompoundSelect,
    Select,
    SQLColumnExpression,
    func,
    literal,
    or_,
    select,
    union_all,
)

from stitch.api.entities import (
    FILTER_OPTION_FIELDS,
    OGFieldFilterParams,
    OGFieldQueryParams,
    OGFieldResourceQueryParams,
    OGFieldSortParams,
)
from stitch.ogsi.model import OGFieldName, OGSISrcKey

from .tables import (
    MergeCandidate,
    OilGasFieldPriority,
    OilGasFieldResource,
    OilGasFieldResourceState,
    OilGasFieldSource,
    OilGasFieldSourceDataset,
    oil_gas_field_source_memberships,
    visibility_set_members,
)

type ColumnFor = Callable[[str], SQLColumnExpression[Any]]
type Conditions = list[ColumnElement[bool]]

_SEARCH_FIELDS = ("name", "name_local", "basin", "state_province", "region")
_FILTER_FIELDS = [field for field in OGFieldFilterParams.model_fields if field != "q"]
_ID_FIELDS = ("id", "resource_id")

_state = OilGasFieldResourceState
_source = OilGasFieldSource
_dataset = OilGasFieldSourceDataset
_priority = OilGasFieldPriority


def visibility_set_for(sources: Collection[OGSISrcKey]) -> Select[int]:
    """Find the visibility set that shows exactly these datasets."""
    members = visibility_set_members.c
    return (
        select(members.visibility_set_id)
        .join(_dataset, _dataset.visibility_id == members.visibility_id)
        .group_by(members.visibility_set_id)
        .having(func.count() == len(sources), func.bool_and(_dataset.key.in_(sources)))
        .limit(1)
    )


def select_resources(
    visibility_set_id: int, params: OGFieldResourceQueryParams
) -> Select[OilGasFieldResourceState]:
    return (
        select(_state)
        .where(*_state_conditions(visibility_set_id, params))
        .order_by(*_order_by(_state_column, params))
        .limit(params.limit)
        .offset(params.offset)
    )


def count_resources(visibility_set_id: int, params: OGFieldFilterParams) -> Select[int]:
    return select(func.count(_state.resource_id)).where(
        *_state_conditions(visibility_set_id, params)
    )


def resource_filter_options(
    visibility_set_id: int, params: OGFieldFilterParams
) -> CompoundSelect[str, str]:
    return _filter_options(_state_column, _state_conditions(visibility_set_id, params))


def current_resource_id(id: int) -> Select[int]:
    resource = OilGasFieldResource
    return select(func.coalesce(resource.merged_into_id, resource.id)).where(
        resource.id == id
    )


def select_candidates(
    visibility_set_id: int, resource_ids: Collection[int]
) -> Select[int, OGFieldName, int, OGSISrcKey, Any, int, int]:
    return (
        select(
            _priority.resource_id,
            _priority.attribute,
            _priority.source_id,
            _dataset.key.label("source"),
            _source.attributes[_priority.attribute].label("value"),
            _priority.priority,
            _dataset.default_priority,
        )
        .join(_source, _source.id == _priority.source_id)
        .join(_dataset, _dataset.id == _source.dataset_id)
        .where(
            _priority.resource_id.in_(resource_ids),
            _source.attributes.has_key(_priority.attribute),
            _is_visible(visibility_set_id),
        )
        .order_by(_priority.resource_id, _priority.attribute, _priority.priority)
    )


def select_source(
    id: int, sources: Collection[OGSISrcKey]
) -> Select[int, OGSISrcKey, dict[OGFieldName, Any], dict[str, Any]]:
    return (
        select(
            _source.id,
            _dataset.key.label("source"),
            _source.attributes,
            _source.source_record,
        )
        .join(_dataset, _dataset.id == _source.dataset_id)
        .where(_source.id == id, _dataset.key.in_(sources))
    )


def readable_source_ids(
    ids: Collection[int], sources: Collection[OGSISrcKey]
) -> Select[int]:
    return (
        select(_source.id)
        .join(_dataset, _dataset.id == _source.dataset_id)
        .where(_source.id.in_(ids), _dataset.key.in_(sources))
    )


def select_sources(
    visibility_set_id: int, params: OGFieldQueryParams
) -> Select[int, OGSISrcKey, dict[OGFieldName, Any]]:
    return (
        select(_source.id, _dataset.key.label("source"), _source.attributes)
        .where(*_source_conditions(visibility_set_id, params))
        .order_by(*_order_by(_source_json, params))
        .limit(params.limit)
        .offset(params.offset)
    )


def count_sources(visibility_set_id: int, params: OGFieldQueryParams) -> Select[int]:
    return select(func.count(_source.id)).where(
        *_source_conditions(visibility_set_id, params)
    )


def source_filter_options(
    visibility_set_id: int, params: OGFieldQueryParams
) -> CompoundSelect[str, str]:
    return _filter_options(_source_text, _source_conditions(visibility_set_id, params))


def select_merge_candidates(
    visibility_set_id: int, resource_id: int | None = None
) -> Select[MergeCandidate, str | None]:
    candidate = MergeCandidate
    related_ids = func.array_append(
        candidate.resource_ids, candidate.merged_resource_id
    )
    name = (
        select(_state.name)
        .where(
            _state.visibility_set_id == visibility_set_id,
            _state.resource_id == func.any(related_ids),
            _state.name.is_not(None),
        )
        .order_by(_state.resource_id)
        .limit(1)
        .scalar_subquery()
    )
    stmt = select(candidate, name.label("name")).order_by(
        candidate.created.desc(), candidate.id.desc()
    )
    if resource_id is not None:
        stmt = stmt.where(literal(resource_id) == func.any(related_ids))
    return stmt


def resources_sharing_a_name(
    sources: Collection[OGSISrcKey],
) -> Select[Sequence[int]]:
    """Group current resources that have a source with the same name and country."""
    membership, resource = oil_gas_field_source_memberships.c, OilGasFieldResource
    name = func.lower(func.trim(_source.attributes["name"].astext))
    country = func.upper(func.trim(_source.attributes["country"].astext))
    resource_id = membership.resource_id.distinct()
    return (
        select(func.array_agg(resource_id))
        .select_from(_source)
        .join(_dataset, _dataset.id == _source.dataset_id)
        .join(oil_gas_field_source_memberships, membership.source_id == _source.id)
        .join(resource, resource.id == membership.resource_id)
        .where(
            resource.merged_into_id.is_(None),
            _dataset.key.in_(sources),
            name != "",
            country != "",
        )
        .group_by(name, country)
        .having(func.count(resource_id) > 1)
    )


def _state_column(field: str) -> SQLColumnExpression[Any]:
    return getattr(_state, "resource_id" if field in _ID_FIELDS else field)


def _source_json(field: str) -> SQLColumnExpression[Any]:
    return _source.id if field in _ID_FIELDS else _source.attributes[field]


def _source_text(field: str) -> SQLColumnExpression[Any]:
    return _source.id if field in _ID_FIELDS else _source.attributes[field].astext


def _is_visible(visibility_set_id: int) -> ColumnElement[bool]:
    members = visibility_set_members.c
    return _dataset.visibility_id.in_(
        select(members.visibility_id).where(
            members.visibility_set_id == visibility_set_id
        )
    )


def _state_conditions(
    visibility_set_id: int, params: OGFieldFilterParams
) -> Conditions:
    return [
        _state.visibility_set_id == visibility_set_id,
        *_filters(_state_column, params),
    ]


def _source_conditions(
    visibility_set_id: int, params: OGFieldQueryParams
) -> Conditions:
    return [
        _source.dataset_id == _dataset.id,
        _dataset.key.in_(params.source),
        _is_visible(visibility_set_id),
        *_filters(_source_text, params),
    ]


def _filters(column: ColumnFor, params: OGFieldFilterParams) -> Conditions:
    conditions: Conditions = []
    if params.q:
        term = f"%{params.q}%"
        conditions.append(or_(*(column(field).ilike(term) for field in _SEARCH_FIELDS)))
    for field in _FILTER_FIELDS:
        wanted = getattr(params, field)
        if wanted is None or wanted == []:
            continue
        values = wanted if isinstance(wanted, list) else [wanted]
        conditions.append(column(field).in_(values))
    return conditions


def _order_by(
    column: ColumnFor, params: OGFieldSortParams
) -> tuple[SQLColumnExpression[Any], SQLColumnExpression[Any]]:
    sort = column(params.sort_by)
    ordered = sort.desc() if params.sort_order == "desc" else sort.asc()
    return ordered.nulls_last(), column("id")


def _filter_options(
    column: ColumnFor, conditions: Conditions
) -> CompoundSelect[str, str]:
    return union_all(
        *(
            select(literal(field).label("field"), column(field).label("value"))
            .where(*conditions, column(field).is_not(None))
            .distinct()
            for field in FILTER_OPTION_FIELDS
        )
    )
