"""Queries over the v2 schema. Table declarations live in `tables.py`."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from uuid import UUID

from sqlalchemy import CTE, ScalarSelect, Select, and_, exists, func, select
from sqlalchemy.orm import LoaderCriteriaOption, aliased, with_loader_criteria

from .tables import (
    OilGasFieldAttributes,
    OilGasFieldResource,
    OilGasFieldResourceAttributePriority,
    OilGasFieldResourceState,
    OilGasFieldSource,
    OilGasFieldSourceValue,
    user_visibilities,
    visibility_set_members,
)

_prio = OilGasFieldResourceAttributePriority
_attribute = OilGasFieldAttributes
# Aliased so the loader options from `visible_to` are not applied a second time
# inside these queries, which already check visibility themselves.
_value = aliased(OilGasFieldSourceValue)
_source = aliased(OilGasFieldSource)


def _visibility_ids(user_id: int) -> Select[int]:
    return select(user_visibilities.c.visibility_id).where(
        user_visibilities.c.user_id == user_id
    )


def visible_source_ids(user_id: int) -> Select[UUID]:
    return select(_source.id).where(_source.visibility_id.in_(_visibility_ids(user_id)))


def visible_to(user_id: int) -> tuple[LoaderCriteriaOption, LoaderCriteriaOption]:
    """Loader options that hide sources, and their values, the user cannot see."""
    return (
        with_loader_criteria(
            OilGasFieldSource,
            OilGasFieldSource.visibility_id.in_(_visibility_ids(user_id)),
        ),
        with_loader_criteria(
            OilGasFieldSourceValue,
            OilGasFieldSourceValue.source_id.in_(visible_source_ids(user_id)),
        ),
    )


def _select_resolved(
    user_id: int,
) -> Select[UUID, UUID, str, str | None, float | None, Any | None]:
    """Select the top visible value for each resource and attribute.

    A value is on top when the user can see its source, and can see no other
    source that ranks above it. Phrasing this as NOT EXISTS, rather than ranking
    every row, lets the database start from a filter's matching values.
    """
    better = aliased(OilGasFieldResourceAttributePriority)
    has_better = exists().where(
        better.resource_id == _prio.resource_id,
        better.attribute_id == _prio.attribute_id,
        better.priority < _prio.priority,
        better.source_id.in_(visible_source_ids(user_id)),
    )
    return (
        select(
            _prio.resource_id,
            _prio.source_id,
            _attribute.attribute_name,
            _value.value_text,
            _value.value_num,
            _value.value_json,
        )
        .join_from(
            _prio,
            _value,
            and_(
                _value.source_id == _prio.source_id,
                _value.attribute_id == _prio.attribute_id,
            ),
        )
        .join(_attribute, _attribute.id == _prio.attribute_id)
        .where(_prio.source_id.in_(visible_source_ids(user_id)), ~has_better)
    )


def resolved_values(user_id: int) -> CTE:
    """The highest-priority value the user can see, per resource and attribute."""
    return _select_resolved(user_id).cte("resolved_values")


def _visibility_set_id(user_id: int) -> ScalarSelect[int]:
    """The set whose members are exactly the visibilities the user holds."""
    members, held = visibility_set_members.c, user_visibilities.c
    held_count = select(func.count()).where(held.user_id == user_id).scalar_subquery()
    return (
        select(members.visibility_set_id)
        .outerjoin(
            user_visibilities,
            and_(held.visibility_id == members.visibility_id, held.user_id == user_id),
        )
        .group_by(members.visibility_set_id)
        .having(
            func.count() == func.count(held.visibility_id),
            func.count() == held_count,
        )
        .scalar_subquery()
    )


def select_visible_state(user_id: int) -> Select[OilGasFieldResourceState]:
    """One row per resource, as the user sees it. Filter and sort it as usual."""
    return select(OilGasFieldResourceState).where(
        OilGasFieldResourceState.visibility_set_id == _visibility_set_id(user_id)
    )


def fill_state() -> Select[Any]:
    """Rebuild every state row from the base tables. PostgreSQL only.

    Triggers keep the rows current, so this is needed only after loading data
    with the triggers disabled.
    """
    return select(func.fill_oil_gas_field_resource_state())


def select_resources_matching(
    user_id: int, filters: Mapping[str, str | float]
) -> Select[OilGasFieldResource]:
    """Resources whose resolved values equal every filter."""
    stmt = select(OilGasFieldResource).options(*visible_to(user_id))
    for name, value in filters.items():
        column = _value.value_text if isinstance(value, str) else _value.value_num
        matching = (
            _select_resolved(user_id)
            .where(_attribute.attribute_name == name, column == value)
            .with_only_columns(_prio.resource_id)
        )
        stmt = stmt.where(OilGasFieldResource.id.in_(matching))
    return stmt
