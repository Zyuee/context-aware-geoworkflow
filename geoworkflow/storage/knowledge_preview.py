"""Project the editable knowledge sample into a read-only graph view."""
from collections import defaultdict
from pathlib import Path

import yaml

from geoworkflow.contracts.files import UniqueKeyLoader


def label(key: str) -> str:
    return key.replace('_', ' ').capitalize()


def load_graph(*paths: Path) -> dict:
    sections = ('data_concepts', 'model_tools', 'algorithms', 'sources', 'evidence')
    document = {section: {} for section in sections}
    document['conditions'] = []
    for path in paths:
        with path.open(encoding='utf-8') as stream:
            source = yaml.load(stream, Loader=UniqueKeyLoader)
        for section in sections:
            records = source.get(section, {})
            if document[section].keys() & records.keys():
                raise ValueError(f'Duplicate records in {section}')
            document[section].update(records)
        document['conditions'].extend(source.get('conditions', []))
        if source.get('status') == 'draft_for_review':
            document['status'] = 'draft_for_review'

    nodes, edges, details = [], [], {}

    def register(identifier, name, kind, **detail):
        if identifier in details:
            raise ValueError(f'Duplicate knowledge graph ID: {identifier}')
        details[identifier] = {'label': name, 'kind': kind, 'conditions': [], **detail}

    for concept, record in document['data_concepts'].items():
        name = record.get('name', label(concept))
        register(concept, name, 'Data concept', record=record)
        nodes.append({'id': concept, 'label': name, 'kind': 'data'})

    concept_ids = set(details)
    for algorithm_id, record in document['algorithms'].items():
        register(algorithm_id, record['name'], 'Algorithm', record=record)

    for model, record in document['model_tools'].items():
        name = record['documented_command']
        register(model, name, 'Model', record={key: value for key, value in record.items()
                                             if key not in {'inputs', 'outputs'}})
        nodes.append({'id': model, 'label': name, 'kind': 'model'})
        for use in record.get('algorithm_uses', []):
            if use['algorithm_id'] not in document['algorithms']:
                raise ValueError(f'Unknown algorithm for {model}: {use["algorithm_id"]}')
            if not set(use['output_ports']) <= record.get('outputs', {}).keys():
                raise ValueError(f'Unknown output port in algorithm use for {model}')
            if 'input_port' in use and use['input_port'] not in record.get('inputs', {}):
                raise ValueError(f'Unknown input port in algorithm use for {model}')
        for direction in ('inputs', 'outputs'):
            for port, spec in record.get(direction, {}).items():
                concept = spec['concept']
                if concept not in concept_ids:
                    raise ValueError(f'Unknown concept: {concept}')
                identifier = f'{model}.{port}'
                is_input = direction == 'inputs'
                kind = 'Input' if is_input else 'Output'
                port_label = spec.get('port', port)
                register(identifier, port_label, kind, record=spec)
                source, target = (concept, model) if is_input else (model, concept)
                edges.append({'id': identifier, 'source': source, 'target': target,
                              'label': port_label, 'kind': kind.lower(),
                              'optional': is_input and spec.get('required') is False})

    for rule in document.get('conditions', []):
        content = {key: value for key, value in rule.items() if key != 'subjects'}
        for subject in rule['subjects']:
            if subject not in details:
                raise ValueError(f'Unknown knowledge subject: {subject}')
            details[subject]['conditions'].append(content)

    evidence = {reference: {**document['sources'][record['source']], **record}
                for reference, record in document['evidence'].items()}
    return {'nodes': nodes, 'edges': edges, 'details': details, 'evidence': evidence,
            'status': document.get('status')}


def find_algorithm_uses(catalog: dict, algorithm_id: str | None = None,
                        output_concept_id: str | None = None) -> list[dict]:
    """Join catalog models and outputs to their documented algorithm uses."""
    details = catalog['details']
    outputs = defaultdict(list)
    inputs = defaultdict(list)
    for edge in catalog['edges']:
        if edge['kind'] == 'output':
            outputs[edge['source']].append(edge)
        else:
            inputs[edge['target']].append(edge)

    uses = []
    for node in sorted(catalog['nodes'], key=lambda item: item['id']):
        if node['kind'] != 'model':
            continue
        model_id = node['id']
        model = details[model_id]
        for use in model['record'].get('algorithm_uses', []):
            if algorithm_id and use['algorithm_id'] != algorithm_id:
                continue
            products = [
                {'port': edge['label'], 'concept_id': edge['target']}
                for edge in outputs[model_id]
                if edge['id'].removeprefix(model_id + '.') in use['output_ports']
                and (not output_concept_id or output_concept_id == edge['target'])
            ]
            if not products:
                continue
            checks = [{'port': edge['label'], 'conditions': details[edge['id']]['conditions']}
                      for edge in inputs[model_id] if details[edge['id']]['conditions']]
            uses.append({
                **use,
                'algorithm': details[use['algorithm_id']]['record'],
                'model_id': model_id,
                'tool': node['label'],
                'execution_entries': model['record'].get('execution_entries', []),
                'outputs': products,
                'input_conditions': checks,
                'evidence': use.get('evidence') or model['record'].get('evidence'),
            })
    return uses
