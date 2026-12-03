\set ON_ERROR_STOP on

BEGIN;
CREATE EXTENSION IF NOT EXISTS age;
LOAD 'age';
SET LOCAL search_path = ag_catalog, public;
SELECT create_graph('terrain_knowledge_spike');

SELECT * FROM cypher('terrain_knowledge_spike', $$
    CREATE (elevation:DataConcept {key:'terrain_elevation'}),
           (slope:DataConcept {key:'terrain_slope'}),
           (aspect:DataConcept {key:'terrain_aspect'}),
           (ns:Model {key:'qgis_native_slope', algorithm:'native:slope'}),
           (gs:Model {key:'qgis_gdal_slope', algorithm:'gdal:slope'}),
           (na:Model {key:'qgis_native_aspect', algorithm:'native:aspect'}),
           (ga:Model {key:'qgis_gdal_aspect', algorithm:'gdal:aspect'}),
           (elevation)-[:INPUT {port:'INPUT', original_label:'Elevation layer'}]->(ns),
           (elevation)-[:INPUT {port:'INPUT', original_label:'Input layer'}]->(gs),
           (elevation)-[:INPUT {port:'INPUT', original_label:'Elevation layer'}]->(na),
           (elevation)-[:INPUT {port:'INPUT', original_label:'Input layer'}]->(ga),
           (ns)-[:OUTPUT {key:'qgis_native_slope.OUTPUT', port:'OUTPUT'}]->(slope),
           (gs)-[:OUTPUT {key:'qgis_gdal_slope.OUTPUT', port:'OUTPUT'}]->(slope),
           (na)-[:OUTPUT {key:'qgis_native_aspect.OUTPUT', port:'OUTPUT'}]->(aspect),
           (ga)-[:OUTPUT {key:'qgis_gdal_aspect.OUTPUT', port:'OUTPUT'}]->(aspect)
$$) AS (ignored agtype);

CREATE TEMP TABLE output_variant (output_key text, conditions jsonb NOT NULL, attributes jsonb NOT NULL);
INSERT INTO output_variant VALUES
    ('qgis_native_slope.OUTPUT', '{}', '{"unit":"degree"}'),
    ('qgis_gdal_slope.OUTPUT', '{"AS_PERCENT":false}', '{"unit":"degree"}'),
    ('qgis_gdal_slope.OUTPUT', '{"AS_PERCENT":true}', '{"unit":"percent"}'),
    ('qgis_native_aspect.OUTPUT', '{}', '{"angle_origin":"north","rotation_direction":"clockwise"}'),
    ('qgis_gdal_aspect.OUTPUT', '{"TRIG_ANGLE":false}', '{"angle_origin":"north","rotation_direction":"clockwise"}'),
    ('qgis_gdal_aspect.OUTPUT', '{"TRIG_ANGLE":true}', '{"angle_origin":"east","rotation_direction":"counterclockwise"}');

CREATE TEMP VIEW candidates AS
SELECT concept::text, algorithm::text, source::text, original_label::text, output_key::text
FROM cypher('terrain_knowledge_spike', $$
    MATCH (data:DataConcept)-[input:INPUT]->(model:Model)-[output:OUTPUT]->(target:DataConcept)
    RETURN target.key, model.algorithm, data.key, input.original_label, output.key
$$) AS (concept agtype, algorithm agtype, source agtype, original_label agtype, output_key agtype);

SELECT concept, algorithm, source, original_label FROM candidates ORDER BY concept, algorithm;
SELECT algorithm, conditions, attributes FROM candidates
JOIN output_variant USING (output_key)
WHERE attributes @> '{"unit":"percent"}' OR attributes @> '{"angle_origin":"east"}';

DO $$
BEGIN
    IF (SELECT count(*) FROM candidates WHERE concept = 'terrain_slope') <> 2
       OR (SELECT count(*) FROM candidates WHERE concept = 'terrain_aspect') <> 2
       OR (SELECT count(DISTINCT source) FROM candidates) <> 1
       OR (SELECT count(DISTINCT original_label) FROM candidates) <> 2
       OR (SELECT array_agg(algorithm) FROM candidates JOIN output_variant USING (output_key)
           WHERE attributes @> '{"unit":"percent"}') IS DISTINCT FROM ARRAY['gdal:slope']
       OR (SELECT array_agg(algorithm) FROM candidates JOIN output_variant USING (output_key)
           WHERE attributes @> '{"angle_origin":"east"}') IS DISTINCT FROM ARRAY['gdal:aspect'] THEN
        RAISE EXCEPTION 'Terrain concept alignment or output variant filtering failed';
    END IF;
END;
$$;
SELECT 'PASS: shared concepts, native and GDAL candidates, parameter-specific output filtering';
ROLLBACK;
