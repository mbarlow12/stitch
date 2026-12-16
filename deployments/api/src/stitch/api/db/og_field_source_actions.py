from collections.abc import Collection, Sequence
from typing import Any

from sqlalchemy import Select, func, select

from stitch.api.db.config import AsyncSession
from stitch.api.db.errors import (
    ResourceIntegrityError,
    ResourceNotFoundError,
    SourceIntegrityError,
    SourceNotFoundError,
)
from stitch.api.entities import FILTER_OPTION_FIELDS, OGFieldQueryParams, User
from stitch.api.observability.context import named_query
from stitch.ogsi.model import OGFieldSource, OGFieldResource
from stitch.ogsi.model.types import OGSISrcKey

from .model import (
    OilGasFieldSourceModel,
    ResourceModel,
    MembershipModel,
)
from .queries import base_source_query, source_search_query
from .read_model.state import lock_resources, refresh_resource_state
from .utils import (
    collect_filter_options,
    partition_by_id_none,
    resource_model_to_entity,
)


async def create_source(
    session: AsyncSession,
    user: User,
    source: OGFieldSource,
) -> OGFieldSource:

    model = OilGasFieldSourceModel.create_from_entity(source, created_by=user)

    session.add(model)
    with named_query("sources.create"):
        await session.flush()
    return model.as_entity()


async def _get_attachable_resource(
    session: AsyncSession, resource_id: int
) -> ResourceModel:
    await lock_resources(session, [resource_id])
    resource = await session.get(ResourceModel, resource_id, populate_existing=True)
    if resource is None:
        raise ResourceNotFoundError(f"No resource found for id: {resource_id}")
    if resource.repointed_id is not None:
        raise ResourceIntegrityError(
            f"Cannot attach sources to a resource that has been merged "
            f"(id: `{resource_id}`, repointed to: `{resource.repointed_id}`)."
        )
    return resource


async def add_sources(
    session: AsyncSession,
    user: User,
    source_data: Sequence[int | OGFieldSource],
    licensed_sources: Collection[OGSISrcKey],
    resource_id: int | None = None,
) -> int:
    if resource_id is None:
        resource = ResourceModel.create(created_by=user)
        session.add(resource)
        await session.flush()
    else:
        resource = await _get_attachable_resource(session, resource_id)

    ids = [entry for entry in source_data if isinstance(entry, int)]
    new = [entry for entry in source_data if not isinstance(entry, int)]
    models: list[OilGasFieldSourceModel] = []
    if ids:
        if len(ids) != len(set(ids)):
            raise SourceIntegrityError("source_data contains duplicate source IDs.")
        # Serialize attachments even when the target resources are different.
        source = OilGasFieldSourceModel
        locked = await session.scalars(
            select(source)
            .where(source.id.in_(ids), source.source.in_(licensed_sources))
            .order_by(source.id)
            .with_for_update()
        )
        models.extend(locked)
        if len(models) != len(ids):
            raise SourceNotFoundError("One or more sources were not found.")
        attached = await session.scalar(
            select(MembershipModel.source_pk)
            .where(MembershipModel.source_pk.in_(ids))
            .limit(1)
        )
        if attached is not None:
            raise SourceIntegrityError(f"Source {attached} already has a membership.")

    models.extend(await _create_source_models(session, user, new))
    await _attach_source_models(session, resource, models, user)
    return resource.id


async def create_and_attach_sources(
    session: AsyncSession,
    user: User,
    sources: Sequence[OGFieldSource],
    resource_id: int,
) -> Sequence[OGFieldSource]:
    supplied_ids = [src.id for src in sources if src.id is not None]
    if supplied_ids:
        raise SourceIntegrityError(
            f"Cannot create sources with client-supplied ids: {supplied_ids}"
        )
    with named_query("sources.create_and_attach"):
        resource = await _get_attachable_resource(session, resource_id)
        models = await _create_source_models(session, user, sources)
        await _attach_source_models(session, resource, models, user)
    return [model.as_entity() for model in models]


async def create_and_attach_source(
    session: AsyncSession,
    user: User,
    source: OGFieldSource,
    resource_id: int,
) -> OGFieldSource:
    [created] = await create_and_attach_sources(session, user, [source], resource_id)
    return created


async def get_or_create_sources(
    session: AsyncSession,
    user: User,
    data: Sequence[OGFieldSource],
) -> Sequence[OGFieldSource]:

    with named_query("sources.get_or_create"):
        models = await _get_or_create_source_models(session, user, data)
    return [src.as_entity() for src in models]


async def _get_or_create_source_models(
    session: AsyncSession,
    user: User,
    data: Sequence[OGFieldSource],
) -> Sequence[OilGasFieldSourceModel]:
    new_, ex_ = partition_by_id_none(data)
    src_models: list[OilGasFieldSourceModel] = [
        *(await _create_source_models(session, user, new_)),
        *(await _get_source_models(session, ex_)),
    ]
    await session.flush()

    return src_models


async def _create_source_models(
    session: AsyncSession, user: User, sources: Sequence[OGFieldSource]
) -> Sequence[OilGasFieldSourceModel]:
    if any((src.id is not None for src in sources)):
        existing = [src for src in sources if src.id is not None]
        raise SourceIntegrityError(
            f"Cannot create sources with non-None ids: {existing}"
        )
    models = [OilGasFieldSourceModel.create_from_entity(src, user) for src in sources]
    session.add_all(models)
    await session.flush()
    return models


async def _get_source_models(
    session: AsyncSession, sources: Sequence[OGFieldSource | int]
) -> Sequence[OilGasFieldSourceModel]:
    ids = [
        id_
        for id_ in [s if isinstance(s, int) else s.id for s in sources]
        if id_ is not None
    ]
    stmt = select(OilGasFieldSourceModel).where(OilGasFieldSourceModel.id.in_(ids))
    return (await session.scalars(stmt)).all()


async def _attach_source_models(
    session: AsyncSession,
    resource: ResourceModel,
    src_models: Sequence[OilGasFieldSourceModel],
    user: User,
) -> None:
    already_attached = set(
        (
            await session.scalars(
                select(MembershipModel.source_pk).where(
                    MembershipModel.resource_id == resource.id,
                    MembershipModel.source_pk.in_([src.id for src in src_models]),
                )
            )
        ).all()
    )
    memberships: list[MembershipModel] = []
    for src in src_models:
        if src.id in already_attached:
            continue
        already_attached.add(src.id)
        memberships.append(
            MembershipModel.create(
                created_by=user,
                resource_id=resource.id,
                source=src.source,
                source_pk=src.id,
            )
        )
    session.add_all(memberships)
    await session.flush()
    await refresh_resource_state(session, resource.id)


async def attach_sources_to_resource(
    session: AsyncSession,
    resource_id: int,
    source_rows: Sequence[OGFieldSource],
    user: User,
) -> OGFieldResource:
    with named_query("sources.attach"):
        resource = await _get_attachable_resource(session, resource_id)
        if len(source_rows) < 1:
            raise ResourceIntegrityError(
                f"Must pass at least 1 source row to attach to resource "
                f"(id: `{resource_id}`)."
            )

        src_models = await _get_or_create_source_models(session, user, source_rows)
        await _attach_source_models(session, resource, src_models, user)
        return await resource_model_to_entity(session, resource)


async def get_source(
    session: AsyncSession,
    id: int,
    licensed_sources: Collection[OGSISrcKey] | None = None,
) -> OGFieldSource:
    with named_query("sources.detail"):
        model = await session.get(OilGasFieldSourceModel, id)
    if model is None:
        raise SourceNotFoundError(f"No OG Field Source found for id `{id}`")
    if licensed_sources is not None and model.source not in licensed_sources:
        raise SourceNotFoundError(f"No OG Field Source found for id `{id}`")
    return model.as_entity()


async def get_source_detail(
    session: AsyncSession,
    id: int,
    licensed_sources: Collection[OGSISrcKey] | None = None,
) -> OGFieldSource:
    return await get_source(session=session, id=id, licensed_sources=licensed_sources)


async def get_sources(
    session: AsyncSession, ids: Sequence[int]
) -> Sequence[OGFieldSource]:
    stmt = select(OilGasFieldSourceModel).where(OilGasFieldSourceModel.id.in_(ids))
    with named_query("sources.get_by_ids"):
        models = (await session.scalars(stmt)).all()
    return [model.as_entity() for model in models]


async def query(
    session: AsyncSession,
    params: OGFieldQueryParams,
    licensed_sources: Collection[OGSISrcKey] | None = None,
) -> tuple[Sequence[OGFieldSource], int]:
    stmt = base_source_query(params, licensed_sources)
    return await _source_page(session, params, stmt)


async def search_sources(
    session: AsyncSession,
    params: OGFieldQueryParams,
    licensed_sources: Collection[OGSISrcKey],
) -> tuple[Sequence[OGFieldSource], int, dict[str, list[str]]]:
    stmt = source_search_query(params, licensed_sources)
    items, total = await _source_page(session, params, stmt)
    matches = stmt.order_by(None).subquery()
    with named_query("sources.filter_options"):
        options = select(*(matches.c[key] for key in FILTER_OPTION_FIELDS)).distinct()
        return items, total, collect_filter_options(await session.execute(options))


async def _source_page(
    session: AsyncSession, params: OGFieldQueryParams, stmt: Select[Any]
) -> tuple[Sequence[OGFieldSource], int]:
    count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
    with named_query("sources.count"):
        total = (await session.scalar(count_stmt)) or 0
    stmt = stmt.limit(params.limit).offset(params.offset)
    with named_query("sources.list_ids"):
        ids = list((await session.scalars(stmt)).all())

    if not ids:
        return (), total

    with named_query("sources.list_hydrate"):
        headers = (
            await session.scalars(
                select(OilGasFieldSourceModel).where(OilGasFieldSourceModel.id.in_(ids))
            )
        ).all()
    by_id = {h.id: h for h in headers}
    return tuple(by_id[i].as_entity() for i in ids if i in by_id), total
