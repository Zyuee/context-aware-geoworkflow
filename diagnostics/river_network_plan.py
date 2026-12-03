"""Generate an AGE-backed river network workflow draft without running GIS."""
import argparse
import json
from pathlib import Path

import psycopg

from geoworkflow.contracts.files import load_requirement
from geoworkflow.reasoning.derivation import DerivationPlanner
from geoworkflow.storage.knowledge_repository import connect_knowledge, read_catalog


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / 'examples' / 'reasoning' / 'river-network'


def generate(catalog, dem_binding=None):
    requirement = load_requirement(EXAMPLE / 'requirement.json')
    boundary = json.loads((EXAMPLE / 'boundary.geojson').read_text(encoding='utf-8'))
    if boundary['id'] != requirement.spatial_extent.boundary_resource_id:
        raise ValueError('The study area identifier differs from the sample boundary')
    planner = DerivationPlanner(catalog, {'terrain_elevation'},
                                {'terrain_elevation': dem_binding} if dem_binding else None)
    result = planner.solve(requirement, {'representation': 'vector', 'geometry': 'line'})
    result['knowledge_backend'] = 'age'
    result['target']['boundary'] = boundary
    for plan in result['plans']:
        result_id = 'clip_to_study_area'
        boundary_id = f'boundary/{boundary["id"]}'
        plan['nodes'].extend([
            {'id': boundary_id, 'kind': 'boundary', 'resource_id': boundary['id'], 'status': 'binding_supplied'},
            {'id': result_id, 'kind': 'operation', 'operation': 'clip_to_study_area'},
        ])
        plan['links'].extend([
            {'source': plan['output_node'], 'target': result_id, 'input_port': 'lines'},
            {'source': boundary_id, 'target': result_id, 'input_port': 'study_area'},
        ])
        plan['output_node'] = result_id
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    try:
        with connect_knowledge(ROOT / 'docker' / '.env') as db:
            result = generate(read_catalog(db))
        text = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(text, encoding='utf-8')
        else:
            print(text, end='')
    except (OSError, ValueError, psycopg.Error) as exc:
        parser.exit(1, f'{exc}\n')


if __name__ == '__main__':
    main()
