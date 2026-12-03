"""Local workbench API and static frontend."""
import json
import os
from contextlib import asynccontextmanager
from io import BytesIO
from pathlib import Path
from uuid import UUID, uuid4
from zipfile import ZIP_DEFLATED, ZipFile

import psycopg
import yaml
from dotenv import dotenv_values
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from geoworkflow.contracts.problem import DataRequirement
from geoworkflow.intent import IntentService
from geoworkflow.intent.llm import DeepSeekGenerator, LLMConfig, LLMError
from geoworkflow.intent.revision import revise_requirement
from geoworkflow.storage.boundary import read_vector
from geoworkflow.storage.knowledge_preview import find_algorithm_uses, load_graph
from geoworkflow.storage.knowledge_repository import connect_knowledge, read_catalog, synchronize_catalog
from geoworkflow.storage.resource_repository import InvalidBoundary, ResourceRepository
from geoworkflow.storage.spatial_schema import migrate

ROOT = Path(__file__).resolve().parents[1]
KNOWLEDGE_FILES = (
    ROOT / 'examples' / 'reasoning' / 'river-network' / 'knowledge.yaml',
    ROOT / 'config' / 'structures' / 'terrain_knowledge.yaml',
)
UPLOAD_DIR = ROOT / 'outputs' / 'web-uploads'
MAX_UPLOAD = 32 * 1024 * 1024

DDL = '''
CREATE SCHEMA IF NOT EXISTS workbench;
CREATE TABLE IF NOT EXISTS workbench.task (
  id uuid PRIMARY KEY, question text NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS workbench.resource (
  id uuid PRIMARY KEY, task_id uuid NOT NULL REFERENCES workbench.task(id),
  name text NOT NULL, kind text NOT NULL, file_name text, boundary geometry(Geometry,4326),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS workbench.requirement (
  task_id uuid REFERENCES workbench.task(id), version integer, document jsonb NOT NULL,
  PRIMARY KEY (task_id, version)
);
ALTER TABLE workbench.resource ADD COLUMN IF NOT EXISTS vector jsonb;
'''


def connect():
    settings = dotenv_values(ROOT / 'docker' / '.env')
    return psycopg.connect(
        host='127.0.0.1', port=settings.get('POSTGRES_PORT') or 5432,
        dbname=settings.get('POSTGRES_DB') or 'geoworkflow',
        user=settings.get('POSTGRES_USER') or 'geoworkflow',
        password=settings.get('POSTGRES_PASSWORD'), connect_timeout=4, row_factory=dict_row,
    )


def knowledge_uses_age():
    return os.environ.get('GEOWORKFLOW_KNOWLEDGE_BACKEND') == 'age'


@asynccontextmanager
async def lifespan(_app):
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(hashtext('geoworkflow.workbench.schema'))")
        db.execute(DDL)
        migrate(db)
    if knowledge_uses_age():
        with connect_knowledge(ROOT / 'docker' / '.env') as db:
            synchronize_catalog(db, load_graph(*KNOWLEDGE_FILES))
    yield


app = FastAPI(title='Geospatial Workflow Workbench', lifespan=lifespan)


class TaskInput(BaseModel):
    question: str = Field(min_length=1, max_length=12000)
    name: str | None = Field(default=None, max_length=80)


class TaskRename(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class RequirementEdit(BaseModel):
    base_version: int = Field(ge=1)
    document: DataRequirement


class UnderstandInput(BaseModel):
    boundary_id: UUID | None


class DraftReference(BaseModel):
    base_version: int = Field(ge=1)


class ClarificationInput(DraftReference):
    message: str = Field(min_length=1, max_length=6000)


class StudyAreaInput(BaseModel):
    boundary_id: UUID
    name: str | None = Field(default=None, max_length=160)
    base_version: int | None = Field(default=None, ge=1)


def task_row(db, task_id, lock=False):
    sql = 'SELECT * FROM workbench.task WHERE id = %s'
    row = db.execute(sql + (' FOR UPDATE' if lock else ''), (task_id,)).fetchone()
    if row is None:
        raise HTTPException(404, 'Task not found')
    return row


def latest(db, task_id):
    return db.execute('''SELECT version, document FROM workbench.requirement WHERE task_id = %s
                         ORDER BY version DESC LIMIT 1''', (task_id,)).fetchone()


def store_requirement(db, task_id, version, document):
    db.execute('INSERT INTO workbench.requirement (task_id, version, document) VALUES (%s, %s, %s)',
               (task_id, version, Jsonb(document.model_dump(mode='json'))))


def validate_version(current, expected):
    if (current['version'] if current else None) != expected:
        raise HTTPException(409, 'The requirement changed. Reload the task and try again.')


def draft_state(task, current):
    if current is None:
        return {'stage': 'initializing', 'missing_fields': [], 'can_confirm': False}
    document = DataRequirement.model_validate(current['document'])
    missing = []
    if not (document.semantics.description or '').strip() or any(
        item.blocking and item.field == 'target_data' for item in document.additional_information.unresolved
    ):
        missing.append('target_data')
    if not task['active_boundary_id'] or document.spatial_extent.boundary_resource_id != str(task['active_boundary_id']):
        missing.append('study_area')
    confirmed = task['confirmed_version'] == current['version']
    return {
        'stage': 'awaiting_reasoning' if confirmed else 'initializing',
        'missing_fields': missing,
        'can_confirm': not confirmed and not missing and document.ready_for_reasoning,
    }


def apply_area_to_draft(document, area_id, name):
    resource_id = str(area_id) if area_id else None
    if document.spatial_extent.boundary_resource_id and document.spatial_extent.boundary_resource_id != resource_id:
        document.spatial_extent.description = None
        document.geographic_environment = None
    document.spatial_extent.boundary_resource_id = resource_id
    if resource_id:
        document.spatial_extent.name = name


@app.post('/api/tasks', status_code=201)
def create_task(payload: TaskInput):
    if not payload.question.strip():
        raise HTTPException(422, 'Enter a modelling question')
    task_id = uuid4()
    name = ' '.join((payload.name or '').split()) or f'Task {task_id.hex[:8]}'
    with connect() as db:
        return db.execute('''INSERT INTO workbench.task (id, question, name)
                             VALUES (%s, %s, %s) RETURNING *''',
                          (task_id, payload.question, name)).fetchone()


@app.get('/api/tasks')
def list_tasks():
    with connect() as db:
        return db.execute('SELECT * FROM workbench.task ORDER BY created_at DESC').fetchall()


@app.get('/api/tasks/{task_id}')
def get_task(task_id: UUID):
    with connect() as db:
        task = task_row(db, task_id)
        current = latest(db, task_id)
        clarifications = db.execute('''SELECT message, requirement_version FROM workbench.clarification
                                        WHERE task_id = %s ORDER BY id''', (task_id,)).fetchall()
        return {**task, **draft_state(task, current), 'resources': ResourceRepository(db).list_for_task(task_id),
                'requirement': current, 'clarifications': clarifications, 'workflow': None, 'code': None, 'run': None}


@app.patch('/api/tasks/{task_id}')
def rename_task(task_id: UUID, payload: TaskRename):
    name = ' '.join(payload.name.split())
    if not name:
        raise HTTPException(422, 'Enter a task name')
    with connect() as db:
        row = db.execute('UPDATE workbench.task SET name = %s WHERE id = %s RETURNING *',
                         (name, task_id)).fetchone()
    if row is None:
        raise HTTPException(404, 'Task not found')
    return row


@app.get('/api/tasks/{task_id}/resources/candidates')
def find_candidates(task_id: UUID, boundary_id: UUID | None = None):
    with connect() as db:
        task = task_row(db, task_id)
        selected = boundary_id or task['active_boundary_id']
        result = (ResourceRepository(db).find_candidates(task_id, selected) if selected else
                  {'boundary_id': None, 'candidates': []})
    if result is None:
        raise HTTPException(404, 'Study area not found in this task')
    return result


@app.post('/api/tasks/{task_id}/boundary', status_code=201)
def save_boundary(task_id: UUID, geometry: dict):
    try:
        with connect() as db:
            task_row(db, task_id, lock=True)
            return ResourceRepository(db).add_boundary(task_id, 'Study area', geometry)
    except InvalidBoundary as exc:
        raise HTTPException(422, str(exc)) from None


@app.post('/api/tasks/{task_id}/resources', status_code=201)
def upload(task_id: UUID, file: UploadFile = File(...), boundary: bool = False,
           display_name: str | None = Form(default=None, max_length=160)):
    original_filename = (file.filename or 'upload').replace('\\', '/').rsplit('/', 1)[-1]
    name = ' '.join((display_name or '').split()) or Path(original_filename).stem or 'Upload'
    content = file.file.read(MAX_UPLOAD + 1)
    if not content or len(content) > MAX_UPLOAD:
        raise HTTPException(422, 'Upload a non-empty file of at most 32 MiB')
    try:
        is_vector = original_filename.lower().endswith(('.geojson', '.json', '.zip'))
        geometry = read_vector(original_filename, content, boundary=boundary) if boundary or is_vector else None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    resource_id = uuid4()
    path = UPLOAD_DIR / str(resource_id)
    created = False
    try:
        with connect() as db:
            task_row(db, task_id, lock=True)
            UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
            with path.open('xb') as output:
                created = True
                output.write(content)
            repository = ResourceRepository(db)
            if boundary:
                return repository.add_boundary(task_id, name, geometry, path.name, original_filename)
            return repository.add_dataset(task_id, resource_id, name, path.name, geometry, original_filename)
    except Exception as exc:
        if created:
            path.unlink(missing_ok=True)
        if isinstance(exc, InvalidBoundary):
            raise HTTPException(422, str(exc)) from None
        raise


@app.post('/api/tasks/{task_id}/understand')
def understand(task_id: UUID, selection: UnderstandInput | None = None):
    with connect() as db:
        task = task_row(db, task_id)
        before = latest(db, task_id)
        if before:
            raise HTTPException(409, 'A draft exists. Use clarifications to update it.')
        if selection is not None and selection.boundary_id != task['active_boundary_id']:
            raise HTTPException(409, 'Apply the selected study area first')
    try:
        config = LLMConfig.load(ROOT / 'config' / 'llm.local.toml')
        document = IntentService(DeepSeekGenerator(config)).understand(
            task['question'], selected_study_area=task['active_boundary_name'])
    except (OSError, ValueError, LLMError):
        raise HTTPException(502, 'Intent extraction failed. Check the local LLM configuration and try again.') from None
    with connect() as db:
        current_task = task_row(db, task_id, lock=True)
        if latest(db, task_id) is not None or any(current_task[k] != task[k] for k in ('active_boundary_id', 'active_boundary_name')):
            raise HTTPException(409, 'Task changed during extraction. Reload and try again.')
        apply_area_to_draft(document, task['active_boundary_id'], task['active_boundary_name'])
        document.available_resources.dataset_ids = []
        document.available_resources.model_ids = []
        store_requirement(db, task_id, 1, document)
    return get_task(task_id)


@app.put('/api/tasks/{task_id}/study-area')
def apply_study_area(task_id: UUID, payload: StudyAreaInput):
    with connect() as db:
        task = task_row(db, task_id, lock=True)
        current = latest(db, task_id)
        validate_version(current, payload.base_version)
        area = ResourceRepository(db).study_area(task_id, payload.boundary_id)
        if area is None:
            raise HTTPException(404, 'Study area not found in this task')
        name = ' '.join((payload.name or '').split()) or area['name']
        if (task['active_boundary_id'], task['active_boundary_name']) != (area['id'], name):
            db.execute('''UPDATE workbench.task SET active_boundary_id = %s, active_boundary_name = %s
                          WHERE id = %s''', (area['id'], name, task_id))
            if current:
                document = DataRequirement.model_validate(current['document'])
                apply_area_to_draft(document, area['id'], name)
                store_requirement(db, task_id, current['version'] + 1, document)
    return get_task(task_id)


@app.post('/api/tasks/{task_id}/clarifications')
def clarify(task_id: UUID, payload: ClarificationInput):
    message = payload.message.strip()
    if not message:
        raise HTTPException(422, 'Enter a clarification')
    with connect() as db:
        task_row(db, task_id)
        current = latest(db, task_id)
        validate_version(current, payload.base_version)
    draft = DataRequirement.model_validate(current['document'])
    try:
        config = LLMConfig.load(ROOT / 'config' / 'llm.local.toml')
        updated = revise_requirement(DeepSeekGenerator(config), draft, message)
    except (OSError, ValueError, LLMError):
        raise HTTPException(502, 'Could not apply the clarification. Try again or edit the draft directly.') from None
    with connect() as db:
        task_row(db, task_id, lock=True)
        validate_version(latest(db, task_id), payload.base_version)
        version = payload.base_version
        if updated != draft:
            version += 1
            store_requirement(db, task_id, version, updated)
        db.execute('''INSERT INTO workbench.clarification (task_id, message, requirement_version)
                      VALUES (%s, %s, %s)''', (task_id, message, version))
    return get_task(task_id)


@app.post('/api/tasks/{task_id}/confirm')
def confirm_requirement(task_id: UUID, payload: DraftReference):
    with connect() as db:
        task = task_row(db, task_id, lock=True)
        current = latest(db, task_id)
        validate_version(current, payload.base_version)
        state = draft_state(task, current)
        if not state['can_confirm'] and state['stage'] != 'awaiting_reasoning':
            raise HTTPException(422, 'Complete the target data and study area and resolve blocking questions')
        db.execute('''UPDATE workbench.requirement SET confirmed_at = COALESCE(confirmed_at, now())
                      WHERE task_id = %s AND version = %s''', (task_id, payload.base_version))
        db.execute('UPDATE workbench.task SET confirmed_version = %s WHERE id = %s',
                   (payload.base_version, task_id))
    return get_task(task_id)


@app.put('/api/tasks/{task_id}/requirement')
def save_edit(task_id: UUID, edit: RequirementEdit):
    with connect() as db:
        task = task_row(db, task_id, lock=True)
        previous = latest(db, task_id)
        if not previous or previous['version'] != edit.base_version:
            raise HTTPException(409, 'Requirement changed. Reload the task.')
        if edit.document.source.kind != 'user_goal' or edit.document.source.original_text != task['question']:
            raise HTTPException(422, 'Keep the original question and user_goal source')
        saved = DataRequirement.model_validate(previous['document'])
        edit.document.spatial_extent.boundary_resource_id = saved.spatial_extent.boundary_resource_id
        if saved.spatial_extent.boundary_resource_id:
            edit.document.spatial_extent.name = saved.spatial_extent.name
        edit.document.available_resources = saved.available_resources
        if edit.document != saved:
            store_requirement(db, task_id, edit.base_version + 1, edit.document)
    return get_task(task_id)


@app.get('/api/tasks/{task_id}/requirements/{version}/export')
def export_requirement(task_id: UUID, version: int):
    with connect() as db:
        task_row(db, task_id)
        stored = db.execute('''SELECT document FROM workbench.requirement
                               WHERE task_id = %s AND version = %s''', (task_id, version)).fetchone()
        if stored is None:
            raise HTTPException(404, 'Requirement version not found')
        doc = DataRequirement.model_validate(stored['document'])
        boundary_id = doc.spatial_extent.boundary_resource_id
        area = ResourceRepository(db).study_area(task_id, boundary_id) if boundary_id else None
        if boundary_id and area is None:
            raise HTTPException(409, 'The saved boundary is unavailable')
    buffer = BytesIO()
    with ZipFile(buffer, 'w', compression=ZIP_DEFLATED) as archive:
        archive.writestr('requirement.json', doc.model_dump_json(indent=2) + '\n')
        if area:
            archive.writestr('boundary.geojson', json.dumps({
                'type': 'Feature', 'id': str(area['id']), 'geometry': area['geometry'],
                'properties': {'name': doc.spatial_extent.name or area['name']},
            }, ensure_ascii=False, indent=2) + '\n')
    return Response(buffer.getvalue(), media_type='application/zip', headers={
        'Content-Disposition': f'attachment; filename="requirement-v{version}.zip"',
    })


FRONTEND_DIST = ROOT / 'frontend' / 'dist'


@app.get('/api/knowledge/graph')
def knowledge_graph():
    try:
        if knowledge_uses_age():
            with connect_knowledge(ROOT / 'docker' / '.env') as db:
                return {**read_catalog(db), 'backend': 'age'}
        return {**load_graph(*KNOWLEDGE_FILES), 'backend': 'yaml'}
    except psycopg.Error as error:
        raise HTTPException(503, 'The AGE knowledge database is unavailable') from error
    except (OSError, KeyError, TypeError, ValueError, yaml.YAMLError):
        raise HTTPException(500, 'The local knowledge sample could not be loaded') from None


@app.get('/api/knowledge/algorithm-uses')
def knowledge_algorithm_uses(algorithm_id: str | None = None, output_concept_id: str | None = None):
    catalog = knowledge_graph()
    results = find_algorithm_uses(catalog, algorithm_id, output_concept_id)
    references = set()
    for use in results:
        records = [use, use['algorithm'], *use.get('applicability', ())]
        records.extend(rule for item in use['input_conditions'] for rule in item['conditions'])
        for record in records:
            value = record.get('evidence', [])
            references.update([value] if isinstance(value, str) else value)
    return {'backend': catalog['backend'], 'results': results,
            'evidence': {key: catalog['evidence'][key] for key in sorted(references)}}


@app.get('/', include_in_schema=False)
def frontend():
    index = FRONTEND_DIST / 'index.html'
    if index.is_file():
        return FileResponse(index)
    return PlainTextResponse('Build the frontend with npm --prefix frontend run build.', status_code=503)


app.mount('/assets', StaticFiles(directory=FRONTEND_DIST / 'assets', check_dir=False), name='frontend-assets')
