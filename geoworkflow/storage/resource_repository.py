"""PostGIS persistence and spatial discovery for task resources."""
import json
from uuid import uuid4

from psycopg import InternalError
from psycopg.types.json import Jsonb


class InvalidBoundary(ValueError):
    pass


class ResourceRepository:
    def __init__(self, db):
        self.db = db

    def list_for_task(self, task_id):
        return self.db.execute('''
            SELECT id, name, kind, ST_AsGeoJSON(boundary)::json AS boundary, vector,
                   boundary IS NOT NULL OR COALESCE(GeometryType(footprint) IN ('POLYGON', 'MULTIPOLYGON'), false)
                       AS can_use_as_boundary
            FROM workbench.resource WHERE task_id = %s ORDER BY created_at, id
        ''', (task_id,)).fetchall()

    def add_boundary(self, task_id, name, geometry, file_name=None, original_filename=None):
        try:
            row = self.db.execute('''
                WITH candidate AS (SELECT ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326) AS geom)
                INSERT INTO workbench.resource (id, task_id, name, kind, file_name, original_filename, boundary)
                SELECT %s, %s, %s, 'boundary', %s, %s, geom FROM candidate
                WHERE GeometryType(geom) IN ('POLYGON', 'MULTIPOLYGON')
                  AND ST_IsValid(geom) AND NOT ST_IsEmpty(geom)
                  AND ST_CoveredBy(geom, ST_MakeEnvelope(-180, -90, 180, 90, 4326))
                RETURNING id
            ''', (json.dumps(geometry), uuid4(), task_id, name, file_name, original_filename)).fetchone()
        except InternalError as exc:
            raise InvalidBoundary('Invalid GeoJSON geometry') from exc
        if row is None:
            raise InvalidBoundary('Provide a valid polygon boundary in longitude/latitude')
        return row

    def add_dataset(self, task_id, resource_id, name, file_name, vector, original_filename=None):
        return self.db.execute('''
            INSERT INTO workbench.resource (id, task_id, name, kind, file_name, original_filename, vector)
            VALUES (%s, %s, %s, 'dataset', %s, %s, %s) RETURNING id
        ''', (resource_id, task_id, name, file_name, original_filename,
              Jsonb(vector) if vector is not None else None)).fetchone()

    def study_area(self, task_id, boundary_id=None):
        """Find an explicit polygon resource, or the latest dedicated boundary."""
        return self.db.execute('''
            SELECT id, name, ST_AsGeoJSON(COALESCE(boundary, footprint), 15)::json AS geometry
            FROM workbench.resource WHERE task_id = %s
              AND ((%s::uuid IS NULL AND kind = 'boundary' AND boundary IS NOT NULL)
                   OR (id = %s AND (boundary IS NOT NULL OR
                       GeometryType(footprint) IN ('POLYGON', 'MULTIPOLYGON'))))
            ORDER BY created_at DESC, id DESC LIMIT 1
        ''', (task_id, boundary_id, boundary_id)).fetchone()

    def find_candidates(self, task_id, boundary_id=None):
        """Return intersecting task datasets and their relation to a selected boundary."""
        boundary = self.study_area(task_id, boundary_id)
        if boundary is None:
            return None

        rows = self.db.execute('''
            SELECT dataset.id, dataset.name,
                   CASE WHEN ST_Dimension(dataset.footprint) < 2 THEN 'intersects'
                        WHEN ST_Covers(dataset.footprint, COALESCE(area.boundary, area.footprint)) THEN 'full'
                        ELSE 'partial' END AS coverage
            FROM workbench.resource AS area
            JOIN workbench.resource AS dataset
              ON dataset.task_id = area.task_id AND dataset.kind = 'dataset'
             AND dataset.footprint IS NOT NULL
             AND dataset.id <> area.id
             AND ST_Intersects(dataset.footprint, COALESCE(area.boundary, area.footprint))
            WHERE area.id = %s
            ORDER BY coverage, dataset.name, dataset.id
        ''', (boundary['id'],)).fetchall()
        return {'boundary_id': boundary['id'], 'candidates': rows}
