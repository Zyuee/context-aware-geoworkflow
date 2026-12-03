"""Store the knowledge graph in AGE, with descriptive records in PostgreSQL."""
import hashlib
import json

import psycopg
from dotenv import dotenv_values
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


GRAPH_NAME = 'geoworkflow_knowledge'
LOCK_KEY = 'geoworkflow.knowledge.catalog'


def connect_knowledge(env_file):
    settings = dotenv_values(env_file)
    return psycopg.connect(
        host='127.0.0.1', port=settings.get('AGE_POSTGRES_PORT') or 5433,
        dbname=settings.get('AGE_POSTGRES_DB') or 'geoworkflow_knowledge',
        user=settings.get('POSTGRES_USER') or 'geoworkflow',
        password=settings.get('POSTGRES_PASSWORD'), connect_timeout=4, row_factory=dict_row,
    )


def _cypher(query, columns):
    delimiter = '$knowledge_cypher$'
    if delimiter in query:
        raise ValueError('Unexpected Cypher delimiter in knowledge catalog')
    fields = sql.SQL(', ').join(
        sql.SQL('{} ag_catalog.agtype').format(sql.Identifier(column)) for column in columns
    )
    return sql.SQL('SELECT * FROM ag_catalog.cypher({}, {}) AS result({})').format(
        sql.Literal(GRAPH_NAME), sql.SQL(delimiter + query + delimiter), fields,
    )


def _age_string(value):
    return json.dumps(value, ensure_ascii=False)


def _prepare_session(db):
    db.execute("LOAD 'age'")
    db.execute('SET LOCAL search_path = ag_catalog, public')


def synchronize_catalog(db, graph):
    """Replace the catalog atomically when the editable source changes."""
    db.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (LOCK_KEY,))
    db.execute('CREATE EXTENSION IF NOT EXISTS age')
    _prepare_session(db)
    db.execute('CREATE SCHEMA IF NOT EXISTS knowledge')
    db.execute('''
        CREATE TABLE IF NOT EXISTS knowledge.catalog (
            id boolean PRIMARY KEY DEFAULT true CHECK (id),
            revision text NOT NULL,
            status text,
            evidence jsonb NOT NULL
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS knowledge.detail (
            key text PRIMARY KEY,
            content jsonb NOT NULL
        )
    ''')
    revision = hashlib.sha256(json.dumps(graph, sort_keys=True).encode('utf-8')).hexdigest()
    current = db.execute('SELECT revision FROM knowledge.catalog').fetchone()
    existing = db.execute(
        'SELECT name FROM ag_catalog.ag_graph WHERE name = %s', (GRAPH_NAME,),
    ).fetchone()
    if existing and current and current['revision'] == revision:
        return

    if existing:
        db.execute('SELECT ag_catalog.drop_graph(%s, true)', (GRAPH_NAME,))
    db.execute('SELECT ag_catalog.create_graph(%s)', (GRAPH_NAME,))
    node_vars = {}
    patterns = []
    for i, node in enumerate(graph['nodes']):
        variable = f'n{i}'
        node_vars[node['id']] = variable
        label = 'DataConcept' if node['kind'] == 'data' else 'Model'
        patterns.append(f'({variable}:{label} {{key:{_age_string(node["id"])}}})')
    for edge in graph['edges']:
        source, target = node_vars[edge['source']], node_vars[edge['target']]
        kind = 'INPUT' if edge['kind'] == 'input' else 'OUTPUT'
        optional = 'true' if edge['optional'] else 'false'
        patterns.append(
            f'({source})-[:{kind} {{key:{_age_string(edge["id"])}, '
            f'port:{_age_string(edge["label"])}, optional:{optional}}}]->({target})'
        )
    if patterns:
        db.execute(_cypher('CREATE ' + ', '.join(patterns), ('ignored',)))
    db.execute('DELETE FROM knowledge.detail')
    with db.cursor() as cursor:
        cursor.executemany(
            'INSERT INTO knowledge.detail (key, content) VALUES (%s, %s)',
            ((key, Jsonb(value)) for key, value in graph['details'].items()),
        )
    db.execute('''
        INSERT INTO knowledge.catalog (revision, status, evidence)
        VALUES (%s, %s, %s)
        ON CONFLICT (id) DO UPDATE SET
            revision = EXCLUDED.revision, status = EXCLUDED.status, evidence = EXCLUDED.evidence
    ''', (revision, graph['status'], Jsonb(graph['evidence'])))


def read_catalog(db):
    db.execute('SELECT pg_advisory_xact_lock_shared(hashtext(%s))', (LOCK_KEY,))
    _prepare_session(db)
    metadata = db.execute('SELECT status, evidence FROM knowledge.catalog').fetchone()
    details = {row['key']: row['content']
               for row in db.execute('SELECT key, content FROM knowledge.detail')}

    nodes = []
    for label, kind in (('DataConcept', 'data'), ('Model', 'model')):
        query = _cypher(f'MATCH (n:{label}) RETURN n.key', ('key',))
        for row in db.execute(sql.SQL('SELECT key::text AS id FROM ({}) AS nodes ORDER BY id').format(query)):
            identifier = row['id']
            nodes.append({'id': identifier, 'label': details[identifier]['label'], 'kind': kind})

    edges = []
    for relationship in ('INPUT', 'OUTPUT'):
        query = _cypher(
            f'MATCH (a)-[r:{relationship}]->(b) RETURN r.key, a.key, b.key, r.port, r["optional"]',
            ('id', 'source', 'target', 'label', 'optional'),
        )
        edges.extend(
            {**row, 'kind': relationship.lower()}
            for row in db.execute(sql.SQL('''
                SELECT id::text AS id, source::text AS source,
                    target::text AS target, label::text AS label,
                    optional::text::boolean AS optional
                FROM ({}) AS edges
                ORDER BY id
            ''').format(query))
        )
    return {'nodes': nodes, 'edges': edges, 'details': details, **metadata}
