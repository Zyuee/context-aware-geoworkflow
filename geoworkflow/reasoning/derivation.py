"""Build inspectable model-derivation plans from the knowledge catalog."""
from collections import defaultdict
from urllib.parse import urlencode

from geoworkflow.contracts.problem import DataRequirement, DataSemantics, ModelSource, RequirementSource


class DerivationPlanner:
    def __init__(self, catalog, external_concepts, input_bindings=None):
        self.details = catalog['details']
        self.evidence = catalog['evidence']
        self.external_concepts = set(external_concepts)
        self.input_bindings = input_bindings or {}
        self.producers = defaultdict(list)
        self.inputs = defaultdict(list)
        for edge in catalog['edges']:
            if edge['kind'] == 'output':
                self.producers[edge['target']].append(edge)
            elif not edge['optional']:
                self.inputs[edge['target']].append(edge)

    def solve(self, problem: DataRequirement, target_attributes: dict):
        concept = problem.semantics.concept_id
        if not problem.ready_for_reasoning or not concept or not problem.spatial_extent.boundary_resource_id:
            raise ValueError('Planning requires a ready requirement, catalog concept and study area ID')
        candidates = self._candidates(concept, target_attributes)
        plans = []
        for output in candidates:
            plan = {'nodes': {}, 'links': [], 'input_requirements': [], 'blockers': {}}
            root_output = self._expand(problem, output, plan, (concept,))
            plans.append({
                'model_id': output['source'],
                'status': 'blocked' if plan['blockers'] else 'planned',
                'output_node': root_output,
                'nodes': list(plan['nodes'].values()),
                'links': plan['links'],
                'input_requirements': plan['input_requirements'],
                'blockers': list(plan['blockers'].values()),
            })
        return {
            'requirement_id': problem.id,
            'strategy': 'model_derivation',
            'target': {'concept_id': concept, 'area_id': problem.spatial_extent.boundary_resource_id,
                       'attributes': target_attributes},
            'status': 'draft' if plans else 'no_known_producer',
            'plans': plans,
        }

    def _candidates(self, concept, required_attributes):
        base = self.details.get(concept, {}).get('record', {})
        return [
            edge for edge in sorted(self.producers[concept], key=lambda edge: edge['id'])
            if all((base | self.details[edge['id']]['record']).get(key) == value
                   for key, value in required_attributes.items())
        ]

    def _expand(self, requirement, output, plan, ancestors):
        model_id = output['source']
        step_id = f'{requirement.id}/{model_id}'
        model = self.details[model_id]['record']
        ports = self.details[output['id']]['record']
        defaults = {key: spec['default'] for key, spec in model.get('parameters', {}).items()
                    if 'default' in spec}
        execution = model.get('execution_entries', [])
        required_ports = {edge['label'] for edge in self.inputs[model_id]}
        input_mode = next((name for name, mode in model.get('modes', {}).items()
                           if set(mode['external_inputs']) == required_ports), None)
        plan['nodes'][step_id] = {
            'id': step_id, 'kind': 'model', 'model_id': model_id,
            'command': model['documented_command'], 'execution_entries': execution,
            'suggested_defaults': defaults, 'output_port': output['label'],
            'input_mode': input_mode, 'applicability': model.get('applicability'),
            'conditions': self.details[model_id]['conditions'],
            'evidence': self._evidence(ports, model),
        }
        missing_parameters = [key for key, spec in model.get('parameters', {}).items()
                              if spec.get('required') and key not in defaults]
        if missing_parameters:
            plan['blockers'][step_id + '/parameters'] = {
                'kind': 'missing_parameters', 'node_id': step_id, 'parameters': missing_parameters,
            }
        if not any(entry['status'] in {'local_help_verified', 'local_list_verified'} for entry in execution):
            plan['blockers'][step_id + '/execution'] = {
                'kind': 'execution_entry_unverified', 'node_id': step_id,
                'qgis_processing': model.get('qgis_processing'),
            }
        for edge in self.inputs[model_id]:
            spec = self.details[edge['id']]['record']
            concept = edge['source']
            data = self.details[concept]['record']
            attributes = {key: spec[key] for key in ('representation', 'geometry', 'encoding') if key in spec}
            child = DataRequirement(
                id=f'{step_id}/{edge["label"]}',
                source=RequirementSource(
                    kind='model_input', parent_requirement_id=requirement.id,
                    model=ModelSource(id=model_id, input_role=edge['label']),
                ),
                semantics=DataSemantics(name=self.details[concept]['label'], concept_id=concept,
                                        description=data['definition'], domain=requirement.semantics.domain),
                spatial_extent={'description': 'Confirm the computation footprint for this input from the study area and model conditions.'},
                requirements='; '.join(f'{key}={value}' for key, value in attributes.items()) or None,
            )
            plan['input_requirements'].append({
                'requirement': child.model_dump(mode='json', exclude_none=True),
                'port_attributes': attributes,
                'evidence': self._evidence(spec),
                'conditions': self.details[edge['id']]['conditions'],
            })
            upstream = self._resolve(child, attributes, plan, ancestors)
            plan['links'].append({'source': upstream, 'target': step_id, 'input_port': edge['label'],
                                  'requirement_id': child.id})
        return step_id

    def _resolve(self, requirement, attributes, plan, ancestors):
        concept = requirement.semantics.concept_id
        if concept not in self.external_concepts and concept not in ancestors:
            candidates = [
                edge for edge in self._candidates(concept, attributes)
                if not any(item['source'] in (*ancestors, concept) for item in self.inputs[edge['source']])
            ]
            if candidates:
                output = min(candidates, key=lambda edge: (len(self.inputs[edge['source']]),
                                                           self.details[edge['id']]['record'].get('required') is False,
                                                           edge['id']))
                return self._expand(requirement, output, plan, (*ancestors, concept))
        # The fixture accepts caller-supplied, prequalified bindings only.
        resource_id = self.input_bindings.get(concept) if concept in self.external_concepts else None
        node_id = f'input/{concept}' if concept in self.external_concepts else requirement.id
        if concept in self.external_concepts and attributes:
            node_id += '?' + urlencode(sorted(attributes.items()))
        plan['nodes'][node_id] = {'id': node_id, 'kind': 'input', 'concept_id': concept,
                                  'attributes': attributes, 'resource_id': resource_id,
                                  'status': 'binding_supplied' if resource_id else 'unresolved'}
        if not resource_id:
            plan['blockers'][node_id] = {'kind': 'missing_input', 'node_id': node_id, 'concept_id': concept}
        return node_id

    def _evidence(self, *records):
        references = set()
        for record in records:
            ids = record.get('evidence', [])
            references.update([ids] if isinstance(ids, str) else ids)
        return {identifier: self.evidence[identifier] for identifier in sorted(references)}
