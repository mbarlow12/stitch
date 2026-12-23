from collections.abc import Collection

from sqlalchemy import BigInteger, bindparam, delete, func, literal, select, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession

from .tables import OilGasFieldResource, OilGasFieldResourceState

_INSERT_STATE = text("""
INSERT INTO oil_gas_field_resource_state
SELECT state.*
FROM (
    SELECT resource.id AS resource_id, visibility_set.id AS visibility_set_id,
           jsonb_object_agg(winner.attribute, winner.value)
               FILTER (WHERE winner.attribute IS NOT NULL) AS attributes,
           jsonb_object_agg(winner.attribute, winner.key)
               FILTER (WHERE winner.attribute IS NOT NULL) AS provenance
    FROM oil_gas_field_resources AS resource
    CROSS JOIN visibility_sets AS visibility_set
    LEFT JOIN (
        SELECT DISTINCT ON (
                   member.visibility_set_id, priority.resource_id, priority.attribute
               )
               member.visibility_set_id, priority.resource_id, priority.attribute,
               source.attributes -> priority.attribute AS value, dataset.key
        FROM oil_gas_field_priorities AS priority
        JOIN oil_gas_field_sources AS source ON source.id = priority.source_id
        JOIN oil_gas_field_source_datasets AS dataset
            ON dataset.id = source.dataset_id
        JOIN visibility_set_members AS member
            ON member.visibility_id = dataset.visibility_id
        WHERE priority.resource_id = ANY(:resource_ids)
            AND source.attributes ? priority.attribute
        ORDER BY member.visibility_set_id, priority.resource_id, priority.attribute,
                 priority.priority
    ) AS winner
        ON winner.resource_id = resource.id
        AND winner.visibility_set_id = visibility_set.id
    WHERE resource.id = ANY(:resource_ids) AND resource.merged_into_id IS NULL
    GROUP BY resource.id, visibility_set.id
) AS resolved
CROSS JOIN LATERAL jsonb_populate_record(
    NULL::oil_gas_field_resource_state,
    coalesce(attributes, '{}') || jsonb_build_object(
        'resource_id', resource_id,
        'visibility_set_id', visibility_set_id,
        'provenance', coalesce(provenance, '{}')
    )
) AS state
""").bindparams(bindparam("resource_ids", type_=ARRAY(BigInteger)))


async def refresh_state(session: AsyncSession, resource_ids: Collection[int]) -> None:
    ids = list(resource_ids)
    state = OilGasFieldResourceState
    await session.execute(
        delete(state).where(
            state.resource_id == func.any(literal(ids, ARRAY(BigInteger)))
        )
    )
    await session.execute(_INSERT_STATE, {"resource_ids": ids})


async def rebuild_state(session: AsyncSession) -> None:
    """Recompute every resource's state.

    Writes keep state current. Run this only after changing visibility sets or
    dataset visibility, or to repair data.
    """
    ids = await session.scalars(select(OilGasFieldResource.id))
    await refresh_state(session, ids.all())
