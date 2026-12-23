from collections.abc import Collection, Sequence

from sqlalchemy import BigInteger, bindparam, delete, insert, or_, select, text, update
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession

from stitch.api.db.errors import (
    InvalidActionError,
    ResourceIntegrityError,
    ResourceNotFoundError,
)
from stitch.ogsi.model import OGFieldName, OGFieldSource
from stitch.ogsi.model.og_field import OilGasFieldBase

from .state import refresh_state
from .tables import (
    OilGasFieldPriority,
    OilGasFieldResource,
    OilGasFieldSource,
    OilGasFieldSourceDataset,
    oil_gas_field_source_memberships,
)

_ATTRIBUTES = set(OilGasFieldBase.model_fields)

_source_ids = bindparam("source_ids", type_=ARRAY(BigInteger))

_INSERT_MEMBERSHIPS = text("""
INSERT INTO oil_gas_field_source_memberships (resource_id, source_id)
SELECT :resource_id, unnest(:source_ids)
ON CONFLICT DO NOTHING
RETURNING source_id
""").bindparams(_source_ids)

_INSERT_PRIORITIES = text("""
INSERT INTO oil_gas_field_priorities (resource_id, attribute, source_id, priority)
SELECT :resource_id, field.attribute, source.id,
       (SELECT coalesce(max(stored.priority), 0)
        FROM oil_gas_field_priorities AS stored
        WHERE stored.resource_id = :resource_id
            AND stored.attribute = field.attribute)
       + row_number() OVER (
           PARTITION BY field.attribute ORDER BY dataset.default_priority, source.id
       )
FROM oil_gas_field_sources AS source
JOIN oil_gas_field_source_datasets AS dataset ON dataset.id = source.dataset_id
CROSS JOIN LATERAL jsonb_object_keys(source.attributes) AS field (attribute)
WHERE source.id = ANY(:source_ids)
""").bindparams(_source_ids)


async def create_sources(
    session: AsyncSession, user_id: int, sources: Sequence[OGFieldSource]
) -> list[int]:
    dataset = OilGasFieldSourceDataset
    dataset_ids = {
        row.key: row.id
        for row in await session.execute(select(dataset.key, dataset.id))
    }
    rows = [
        OilGasFieldSource(
            dataset_id=dataset_ids[source.source],
            attributes={
                field: value
                for field, value in source.model_dump(
                    mode="json", include=_ATTRIBUTES
                ).items()
                if value is not None and value != ""
            },
            created_by_id=user_id,
            last_updated_by_id=user_id,
        )
        for source in sources
    ]
    session.add_all(rows)
    await session.flush()
    return [row.id for row in rows]


async def add_sources(
    session: AsyncSession,
    user_id: int,
    source_ids: Collection[int],
    resource_id: int | None = None,
) -> int:
    """Attach sources to a resource, creating it if no id is given.

    A new resource gets the default priorities. On an existing resource, the added
    sources rank last in every field.
    """
    if resource_id is None:
        resource_id = await _create_resource(session, user_id)
    else:
        await _check_current(session, [resource_id])
        await _mark_updated(session, user_id, resource_id)
    await _attach(session, resource_id, source_ids)
    await refresh_state(session, [resource_id])
    return resource_id


async def reorder_field(
    session: AsyncSession,
    user_id: int,
    resource_id: int,
    field: OGFieldName,
    source_ids: Sequence[int],
) -> None:
    await _check_current(session, [resource_id])
    source, membership = OilGasFieldSource, oil_gas_field_source_memberships.c
    with_value = await session.scalars(
        select(source.id)
        .join(oil_gas_field_source_memberships, membership.source_id == source.id)
        .where(membership.resource_id == resource_id, source.attributes.has_key(field))
    )
    if not source_ids or sorted(source_ids) != sorted(with_value):
        # Naming the missing ids would reveal sources the user cannot see.
        raise InvalidActionError(
            f"The new order must list every source with a value for {field!r} "
            "exactly once, and no others."
        )
    await _mark_updated(session, user_id, resource_id)
    priority = OilGasFieldPriority
    await session.execute(
        delete(priority).where(
            priority.resource_id == resource_id, priority.attribute == field
        )
    )
    await session.execute(
        insert(priority),
        [
            {
                "resource_id": resource_id,
                "attribute": field,
                "source_id": source_id,
                "priority": rank,
            }
            for rank, source_id in enumerate(source_ids, start=1)
        ],
    )
    await refresh_state(session, [resource_id])


async def merge_resources(
    session: AsyncSession, user_id: int, resource_ids: Collection[int]
) -> int:
    """Combine resources into a new one, which gets the default priorities."""
    old_ids = set(resource_ids)
    if len(old_ids) < 2:
        raise InvalidActionError("Choose at least two different resources to merge.")
    await _check_current(session, old_ids)

    merged_id = await _create_resource(session, user_id)
    membership = oil_gas_field_source_memberships.c
    source_ids = await session.scalars(
        select(membership.source_id)
        .where(membership.resource_id.in_(old_ids))
        .distinct()
    )
    await _attach(session, merged_id, source_ids.all())

    resource = OilGasFieldResource
    await session.execute(
        update(resource)
        .where(or_(resource.id.in_(old_ids), resource.merged_into_id.in_(old_ids)))
        .values(merged_into_id=merged_id, last_updated_by_id=user_id)
    )
    await refresh_state(session, [*old_ids, merged_id])
    return merged_id


async def _create_resource(session: AsyncSession, user_id: int) -> int:
    resource = OilGasFieldResource(created_by_id=user_id, last_updated_by_id=user_id)
    session.add(resource)
    await session.flush()
    return resource.id


async def _check_current(session: AsyncSession, resource_ids: Collection[int]) -> None:
    resource = OilGasFieldResource
    rows = await session.execute(
        select(resource.id, resource.merged_into_id).where(
            resource.id.in_(resource_ids)
        )
    )
    merged_into = {row.id: row.merged_into_id for row in rows}
    if missing := sorted(set(resource_ids) - merged_into.keys()):
        raise ResourceNotFoundError(f"Resources not found: {missing}.")
    if merged := {old: new for old, new in merged_into.items() if new is not None}:
        moved = ", ".join(f"{old} is now {new}" for old, new in sorted(merged.items()))
        raise ResourceIntegrityError(f"Resources already merged: {moved}.")


async def _mark_updated(session: AsyncSession, user_id: int, resource_id: int) -> None:
    resource = OilGasFieldResource
    await session.execute(
        update(resource)
        .where(resource.id == resource_id)
        .values(last_updated_by_id=user_id)
    )


async def _attach(
    session: AsyncSession, resource_id: int, source_ids: Collection[int]
) -> None:
    attached = await session.scalars(
        _INSERT_MEMBERSHIPS,
        {"resource_id": resource_id, "source_ids": list(source_ids)},
    )
    await session.execute(
        _INSERT_PRIORITIES,
        {"resource_id": resource_id, "source_ids": attached.all()},
    )
