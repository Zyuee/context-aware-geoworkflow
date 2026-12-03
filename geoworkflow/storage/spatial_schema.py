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

ADD_TASK_DRAFT = '''
ALTER TABLE workbench.task ADD COLUMN active_boundary_id uuid REFERENCES workbench.resource(id);
ALTER TABLE workbench.task ADD COLUMN active_boundary_name text;
ALTER TABLE workbench.task ADD COLUMN confirmed_version integer;
ALTER TABLE workbench.requirement ADD COLUMN confirmed_at timestamptz;
ALTER TABLE workbench.resource ADD COLUMN original_filename text;
UPDATE workbench.resource SET original_filename = name,
    name = COALESCE(NULLIF(regexp_replace(name, '\\.[^.]+$', ''), ''), name)
    WHERE file_name IS NOT NULL;
UPDATE workbench.task AS t SET active_boundary_id = r.id, active_boundary_name = r.name
FROM (
    SELECT DISTINCT ON (task_id) task_id, document#>>'{spatial_extent,boundary_resource_id}' AS boundary_id
    FROM workbench.requirement ORDER BY task_id, version DESC
) AS d JOIN workbench.resource AS r ON r.task_id = d.task_id AND r.id::text = d.boundary_id
WHERE t.id = d.task_id;
CREATE TABLE workbench.clarification (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    task_id uuid NOT NULL REFERENCES workbench.task(id),
    message text NOT NULL,
    requirement_version integer NOT NULL,
    FOREIGN KEY (task_id, requirement_version) REFERENCES workbench.requirement(task_id, version)
);
'''


def migrate(db):
    """Apply each workbench migration once."""
    db.execute('''CREATE TABLE IF NOT EXISTS workbench.schema_migration (
        version integer PRIMARY KEY
    )''')
    applied = {row['version'] for row in db.execute('SELECT version FROM workbench.schema_migration')}
    for version, migration in ((1, ADD_RESOURCE_FOOTPRINT), (2, ADD_TASK_NAME), (3, ADD_TASK_DRAFT)):
        if version not in applied:
            db.execute(migration)
            db.execute('INSERT INTO workbench.schema_migration (version) VALUES (%s)', (version,))
