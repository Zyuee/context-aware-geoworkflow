"""Add indexed coverage geometry to the prototype resource schema."""

# Compute from the features themselves so gaps between polygons and polygon holes
# are preserved. Calculating this on write keeps candidate queries indexable.
ADD_RESOURCE_FOOTPRINT = '''
CREATE OR REPLACE FUNCTION workbench.vector_footprint(document jsonb)
RETURNS geometry LANGUAGE sql IMMUTABLE STRICT AS $$
    SELECT ST_UnaryUnion(ST_Collect(ST_SetSRID(ST_GeomFromGeoJSON(feature->'geometry'), 4326)))
    FROM jsonb_array_elements(document->'features') AS features(feature);
$$;

ALTER TABLE workbench.resource ADD COLUMN IF NOT EXISTS footprint geometry(Geometry, 4326)
    GENERATED ALWAYS AS (workbench.vector_footprint(vector)) STORED;

CREATE INDEX IF NOT EXISTS resource_footprint_gist
    ON workbench.resource USING gist (footprint)
    WHERE kind = 'dataset' AND footprint IS NOT NULL;
'''


ADD_TASK_NAME = '''
ALTER TABLE workbench.task ADD COLUMN name text;
UPDATE workbench.task SET name = 'Task ' || left(id::text, 8);
ALTER TABLE workbench.task ALTER COLUMN name SET NOT NULL;
'''


def migrate(db):
    """Apply each workbench migration once."""
    db.execute('''CREATE TABLE IF NOT EXISTS workbench.schema_migration (
        version integer PRIMARY KEY
    )''')
    applied = {row['version'] for row in db.execute('SELECT version FROM workbench.schema_migration')}
    for version, migration in ((1, ADD_RESOURCE_FOOTPRINT), (2, ADD_TASK_NAME)):
        if version not in applied:
            db.execute(migration)
            db.execute('INSERT INTO workbench.schema_migration (version) VALUES (%s)', (version,))
