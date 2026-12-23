"""PostgreSQL functions and triggers that keep the resource state table current.

Each trigger works out which resources a statement affected and recomputes only
their rows. A full rebuild happens only through the fill function.

Overlapping transactions must not leave stale rows behind, because a stale row
can show a value to users who may no longer see it. So a change locks the sources
involved before it looks up the affected resources, and locks those resources
before it recomputes them. The later transaction waits, then reads what the
earlier one committed.
"""

from sqlalchemy import Table


def state_sync_statements(state: Table) -> list[str]:
    columns = ", ".join(column.name for column in state.columns)
    values = [c.name for c in state.columns if not c.primary_key]
    assignments = ", ".join(f"{name} = excluded.{name}" for name in values)
    current = ", ".join(f"state.{name}" for name in values)
    incoming = ", ".join(f"excluded.{name}" for name in values)

    # Attribute names match the state table's column names, so the winning values
    # can be collected by name and turned into a row of that table.
    def upsert(condition: str) -> str:
        return f"""
    INSERT INTO oil_gas_field_resource_state AS state ({columns})
    SELECT state_row.*
    FROM oil_gas_field_resources AS resource
    CROSS JOIN visibility_sets AS visibility_set
    CROSS JOIN LATERAL (
        SELECT
            coalesce(jsonb_object_agg(attribute_name, value), '{{}}') AS attributes,
            coalesce(jsonb_object_agg(attribute_name, origin), '{{}}') AS provenance
        FROM (
            SELECT DISTINCT ON (prio.attribute_id)
                attribute.attribute_name,
                source.origin,
                coalesce(
                    to_jsonb(source_value.value_text),
                    to_jsonb(source_value.value_num),
                    source_value.value_json
                ) AS value
            FROM oil_gas_field_resource_attr_priorities AS prio
            JOIN oil_gas_field_sources AS source ON source.id = prio.source_id
            JOIN visibility_set_members AS member
                ON member.visibility_id = source.visibility_id
                AND member.visibility_set_id = visibility_set.id
            JOIN oil_gas_field_source_values AS source_value
                ON source_value.source_id = prio.source_id
                AND source_value.attribute_id = prio.attribute_id
            JOIN oil_gas_field_attributes AS attribute
                ON attribute.id = prio.attribute_id
            WHERE prio.resource_id = resource.id
            ORDER BY prio.attribute_id, prio.priority
        ) AS winner
    ) AS resolved
    CROSS JOIN LATERAL jsonb_populate_record(
        NULL::oil_gas_field_resource_state,
        resolved.attributes || jsonb_build_object(
            'visibility_set_id', visibility_set.id,
            'resource_id', resource.id,
            'provenance', resolved.provenance
        )
    ) AS state_row
    WHERE {condition}
    ON CONFLICT (visibility_set_id, resource_id) DO UPDATE SET {assignments}
    WHERE ({current}) IS DISTINCT FROM ({incoming});"""

    refresh = f"""
CREATE OR REPLACE FUNCTION refresh_oil_gas_field_resource_state(resource_ids uuid[])
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM oil_gas_field_resources
    WHERE id = ANY(resource_ids) ORDER BY id FOR NO KEY UPDATE;
{upsert("resource.id = ANY(resource_ids)")}
END $$"""

    # The table lock makes other writers wait, so none can add a row that is
    # based on the old definition of a visibility set.
    fill = f"""
CREATE OR REPLACE FUNCTION fill_oil_gas_field_resource_state(
    set_ids integer[] DEFAULT NULL
)
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    LOCK TABLE oil_gas_field_resource_state IN SHARE ROW EXCLUSIVE MODE;
{upsert("set_ids IS NULL OR visibility_set.id = ANY(set_ids)")}
END $$"""

    return [refresh, fill, *_TRIGGER_FUNCTIONS, *_TRIGGERS]


_TRIGGER_FUNCTIONS = [
    """
CREATE OR REPLACE FUNCTION sync_state_from_resources()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM refresh_oil_gas_field_resource_state(ARRAY(SELECT id FROM new_rows));
    RETURN NULL;
END $$""",
    """
CREATE OR REPLACE FUNCTION sync_state_from_priorities()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    affected uuid[];
BEGIN
    IF TG_OP = 'DELETE' THEN
        affected := ARRAY(SELECT DISTINCT resource_id FROM old_rows);
    ELSE
        PERFORM 1 FROM oil_gas_field_sources
        WHERE id IN (SELECT source_id FROM new_rows) ORDER BY id FOR SHARE;
        IF TG_OP = 'INSERT' THEN
            affected := ARRAY(SELECT DISTINCT resource_id FROM new_rows);
        ELSE
            affected := ARRAY(
                SELECT resource_id FROM old_rows
                UNION SELECT resource_id FROM new_rows
            );
        END IF;
    END IF;
    PERFORM refresh_oil_gas_field_resource_state(affected);
    RETURN NULL;
END $$""",
    # Inserted and deleted values need no trigger: a value counts only while a
    # priority refers to it, and the foreign key orders those changes.
    """
CREATE OR REPLACE FUNCTION sync_state_from_source_values()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM oil_gas_field_sources
    WHERE id IN (SELECT source_id FROM new_rows) ORDER BY id FOR NO KEY UPDATE;
    PERFORM refresh_oil_gas_field_resource_state(ARRAY(
        SELECT DISTINCT prio.resource_id
        FROM new_rows
        JOIN old_rows USING (source_id, attribute_id)
        JOIN oil_gas_field_resource_attr_priorities AS prio
            USING (source_id, attribute_id)
        WHERE (new_rows.value_text, new_rows.value_num, new_rows.value_json)
            IS DISTINCT FROM
            (old_rows.value_text, old_rows.value_num, old_rows.value_json)
    ));
    RETURN NULL;
END $$""",
    """
CREATE OR REPLACE FUNCTION sync_state_from_sources()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM refresh_oil_gas_field_resource_state(ARRAY(
        SELECT DISTINCT prio.resource_id
        FROM new_rows
        JOIN old_rows USING (id)
        JOIN oil_gas_field_resource_attr_priorities AS prio
            ON prio.source_id = new_rows.id
        WHERE (new_rows.visibility_id, new_rows.origin)
            IS DISTINCT FROM (old_rows.visibility_id, old_rows.origin)
    ));
    RETURN NULL;
END $$""",
    """
CREATE OR REPLACE FUNCTION sync_state_from_visibility_sets()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    affected integer[];
BEGIN
    IF TG_OP = 'INSERT' THEN
        affected := ARRAY(SELECT DISTINCT visibility_set_id FROM new_rows);
    ELSIF TG_OP = 'DELETE' THEN
        affected := ARRAY(SELECT DISTINCT visibility_set_id FROM old_rows);
    ELSE
        affected := ARRAY(
            SELECT visibility_set_id FROM old_rows
            UNION SELECT visibility_set_id FROM new_rows
        );
    END IF;
    PERFORM fill_oil_gas_field_resource_state(affected);
    RETURN NULL;
END $$""",
]


def _trigger(table: str, event: str, function: str) -> str:
    transition_tables = {
        "INSERT": "NEW TABLE AS new_rows",
        "UPDATE": "OLD TABLE AS old_rows NEW TABLE AS new_rows",
        "DELETE": "OLD TABLE AS old_rows",
    }
    return (
        f"CREATE OR REPLACE TRIGGER {function}_{event.lower()}"
        f" AFTER {event} ON {table} REFERENCING {transition_tables[event]}"
        f" FOR EACH STATEMENT EXECUTE FUNCTION {function}()"
    )


_PRIORITIES = "oil_gas_field_resource_attr_priorities"
_TRIGGERS = [
    _trigger("oil_gas_field_resources", "INSERT", "sync_state_from_resources"),
    _trigger(_PRIORITIES, "INSERT", "sync_state_from_priorities"),
    _trigger(_PRIORITIES, "UPDATE", "sync_state_from_priorities"),
    _trigger(_PRIORITIES, "DELETE", "sync_state_from_priorities"),
    _trigger("oil_gas_field_source_values", "UPDATE", "sync_state_from_source_values"),
    _trigger("oil_gas_field_sources", "UPDATE", "sync_state_from_sources"),
    _trigger("visibility_set_members", "INSERT", "sync_state_from_visibility_sets"),
    _trigger("visibility_set_members", "UPDATE", "sync_state_from_visibility_sets"),
    _trigger("visibility_set_members", "DELETE", "sync_state_from_visibility_sets"),
]
