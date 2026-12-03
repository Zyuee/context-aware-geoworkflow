\set ON_ERROR_STOP on

-- One river-network example for validating storage and lookup, without permanent writes.
BEGIN;
CREATE EXTENSION IF NOT EXISTS age;
LOAD 'age';
SET LOCAL search_path = ag_catalog, public;
SELECT create_graph('gis_knowledge_spike');

SELECT * FROM cypher('gis_knowledge_spike', $$
  CREATE (:DataConcept {key:'terrain_elevation', name:'Terrain elevation raster'}),
         (:DataConcept {key:'flow_accumulation', name:'Flow accumulation raster'}),
         (:DataConcept {key:'river_network_lines', name:'River network lines'}),
         (:Model {key:'grass_8_5_stream_extract', name:'r.stream.extract'})
$$) AS (ignored agtype);

SELECT * FROM cypher('gis_knowledge_spike', $$
  MATCH (dem:DataConcept {key:'terrain_elevation'}),
        (acc:DataConcept {key:'flow_accumulation'}),
        (river:DataConcept {key:'river_network_lines'}),
        (tool:Model {key:'grass_8_5_stream_extract'})
  CREATE (dem)-[:INPUT {key:'stream_extract.elevation', port:'elevation', required:true}]->(tool),
         (acc)-[:INPUT {key:'stream_extract.accumulation', port:'accumulation', required:false}]->(tool),
         (tool)-[:OUTPUT {key:'stream_extract.stream_vector', port:'stream_vector'}]->(river)
$$) AS (ignored agtype);

CREATE TEMP TABLE evidence (
    key text PRIMARY KEY, url text NOT NULL, version text NOT NULL, location text NOT NULL
);
CREATE TEMP TABLE knowledge_item (
    key text PRIMARY KEY, kind text NOT NULL, body text NOT NULL, conditions jsonb
);
CREATE TEMP TABLE knowledge_evidence (
    item text REFERENCES knowledge_item(key), source text REFERENCES evidence(key),
    PRIMARY KEY (item, source)
);
CREATE TEMP TABLE knowledge_link (
    item text REFERENCES knowledge_item(key), subject_kind text NOT NULL, subject_key text NOT NULL,
    PRIMARY KEY (item, subject_kind, subject_key)
);

INSERT INTO evidence VALUES
    ('grass85_stream_extraction',
     'https://grass.osgeo.org/grass85/manuals/r.stream.extract.html#stream-extraction',
     '8.5', 'Stream extraction');

INSERT INTO knowledge_item VALUES
    ('accumulation_measure', 'data_description',
     'Supplied accumulation may encode a cell count, a contributing area or adjusted values. Check its measure before setting the threshold.', NULL),
    ('external_accumulation_dem_identity', 'input_compatibility',
     'If accumulation is supplied, select the elevation map used to calculate it.',
     '{"mode":"supplied_accumulation","compare":"source_elevation_identity"}');

INSERT INTO knowledge_evidence VALUES
    ('accumulation_measure', 'grass85_stream_extraction'),
    ('external_accumulation_dem_identity', 'grass85_stream_extraction');

INSERT INTO knowledge_link VALUES
    ('accumulation_measure', 'concept', 'flow_accumulation'),
    ('external_accumulation_dem_identity', 'model', 'grass_8_5_stream_extract'),
    ('external_accumulation_dem_identity', 'relationship', 'stream_extract.elevation'),
    ('external_accumulation_dem_identity', 'relationship', 'stream_extract.accumulation');

-- Pattern lookup from target data to a producer and its input roles.
CREATE TEMP VIEW matched_inputs AS
SELECT model::text AS model_key,
       concept::text AS concept_key,
       rel::text AS relation_key,
       port::text AS port_key,
       required::text::boolean AS is_required
FROM cypher('gis_knowledge_spike', $$
  MATCH (concept:DataConcept)-[input:INPUT]->(model:Model)-[:OUTPUT]->
        (:DataConcept {key:'river_network_lines'})
  RETURN model.key, concept.key, input.key, input.port, input.required
$$) AS (model agtype, concept agtype, rel agtype, port agtype, required agtype);

-- Retrieve evidence and conditions by stable IDs returned from the graph.
CREATE TEMP VIEW matched_knowledge AS
SELECT input.port_key, item.key AS item_key, item.kind, item.body, item.conditions,
       source.url, source.version, source.location
FROM matched_inputs AS input
JOIN knowledge_link AS link ON (link.subject_kind, link.subject_key) IN
    (('concept', input.concept_key), ('model', input.model_key), ('relationship', input.relation_key))
JOIN knowledge_item AS item ON item.key = link.item
JOIN knowledge_evidence AS citation ON citation.item = item.key
JOIN evidence AS source ON source.key = citation.source
GROUP BY input.port_key, item.key, item.kind, item.body, item.conditions, source.url, source.version, source.location;

SELECT * FROM matched_inputs ORDER BY port_key;
SELECT * FROM matched_knowledge ORDER BY port_key, item_key;

DO $$
BEGIN
    IF (SELECT count(*) FROM matched_inputs) <> 2
       OR NOT EXISTS (SELECT FROM matched_inputs WHERE port_key = 'elevation' AND is_required)
       OR NOT EXISTS (SELECT FROM matched_inputs WHERE port_key = 'accumulation' AND NOT is_required)
       OR (SELECT count(*) FROM matched_knowledge WHERE item_key = 'external_accumulation_dem_identity') <> 2
       OR NOT EXISTS (SELECT FROM matched_knowledge WHERE port_key = 'accumulation'
                       AND item_key = 'accumulation_measure' AND version = '8.5') THEN
        RAISE EXCEPTION 'River-network graph or linked evidence lookup failed';
    END IF;
END;
$$;
SELECT 'PASS: target -> model -> input roles -> linked knowledge and evidence' AS result;
ROLLBACK;
