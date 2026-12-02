"""Local workbench API and static frontend."""
import json
from contextlib import asynccontextmanager
from io import BytesIO
from pathlib import Path
from uuid import UUID, uuid4
from zipfile import ZIP_DEFLATED, ZipFile

import psycopg
from dotenv import dotenv_values
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from geoworkflow.contracts.problem import DataRequirement
from geoworkflow.intent import IntentService
from geoworkflow.intent.llm import DeepSeekGenerator, LLMConfig, LLMError
from geoworkflow.storage.boundary import read_vector
from geoworkflow.storage.resource_repository import InvalidBoundary, ResourceRepository
from geoworkflow.storage.spatial_schema import migrate

ROOT = Path(__file__).resolve().parents[1]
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


@asynccontextmanager
async def lifespan(_app):
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(hashtext('geoworkflow.workbench.schema'))")
        db.execute(DDL)
        migrate(db)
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
    db.execute('INSERT INTO workbench.requirement VALUES (%s, %s, %s)',
               (task_id, version, Jsonb(document.model_dump(mode='json'))))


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
        return {**task_row(db, task_id), 'resources': ResourceRepository(db).list_for_task(task_id),
                'requirement': latest(db, task_id), 'workflow': None, 'code': None, 'run': None}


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
        task_row(db, task_id)
        result = ResourceRepository(db).find_candidates(task_id, boundary_id)
    if result is None:
        raise HTTPException(404, 'Study area not found in this task')
    return result


@app.post('/api/tasks/{task_id}/boundary', status_code=201)
def save_boundary(task_id: UUID, geometry: dict):
    try:
        with connect() as db:
            task_row(db, task_id, lock=True)
            return ResourceRepository(db).add_boundary(task_id, 'Drawn study area', geometry)
    except InvalidBoundary as exc:
        raise HTTPException(422, str(exc)) from None


@app.post('/api/tasks/{task_id}/resources', status_code=201)
def upload(task_id: UUID, file: UploadFile = File(...), boundary: bool = False):
    name = (file.filename or 'upload').replace('\\', '/').rsplit('/', 1)[-1]
    content = file.file.read(MAX_UPLOAD + 1)
    if not content or len(content) > MAX_UPLOAD:
        raise HTTPException(422, 'Upload a non-empty file of at most 32 MiB')
    try:
        is_vector = name.lower().endswith(('.geojson', '.json', '.zip'))
        geometry = read_vector(name, content, boundary=boundary) if boundary or is_vector else None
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
                return repository.add_boundary(task_id, name, geometry, path.name)
            return repository.add_dataset(task_id, resource_id, name, path.name, geometry)
    except Exception as exc:
        if created:
            path.unlink(missing_ok=True)
        if isinstance(exc, InvalidBoundary):
            raise HTTPException(422, str(exc)) from None
        raise


@app.post('/api/tasks/{task_id}/understand')
def understand(task_id: UUID, selection: UnderstandInput | None = None):
    with connect() as db:
        question = task_row(db, task_id)['question']
        before = latest(db, task_id)
        repository = ResourceRepository(db)
        inputs = repository.list_for_task(task_id)
        area = None
        if selection is None or selection.boundary_id is not None:
            area = repository.study_area(task_id, selection.boundary_id if selection else None)
            if selection is not None and area is None:
                raise HTTPException(404, 'Study area not found in this task')
    try:
        config = LLMConfig.load(ROOT / 'config' / 'llm.local.toml')
        document = IntentService(DeepSeekGenerator(config)).understand(
            question, selected_study_area=area['name'] if area else None)
    except (OSError, ValueError, LLMError):
        raise HTTPException(502, 'Intent extraction failed. Check the local LLM configuration and try again.') from None
    with connect() as db:
        task_row(db, task_id, lock=True)
        if latest(db, task_id) != before or ResourceRepository(db).list_for_task(task_id) != inputs:
            raise HTTPException(409, 'Task changed during extraction. Reload and try again.')
        document.spatial_extent.boundary_resource_id = str(area['id']) if area else None
        if area:
            document.spatial_extent.name = area['name']
        document.available_resources.dataset_ids = [str(row['id']) for row in inputs if row['kind'] == 'dataset']
        document.available_resources.model_ids = []
        store_requirement(db, task_id, before['version'] + 1 if before else 1, document)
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
        edit.document.available_resources = saved.available_resources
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
                'properties': {'name': area['name']},
            }, ensure_ascii=False, indent=2) + '\n')
    return Response(buffer.getvalue(), media_type='application/zip', headers={
        'Content-Disposition': f'attachment; filename="requirement-v{version}.zip"',
    })


FRONTEND_DIST = ROOT / 'frontend' / 'dist'


@app.get('/', include_in_schema=False)
def frontend():
    index = FRONTEND_DIST / 'index.html'
    if index.is_file():
        return FileResponse(index)
    return PlainTextResponse('Build the frontend with npm --prefix frontend run build.', status_code=503)


app.mount('/assets', StaticFiles(directory=FRONTEND_DIST / 'assets', check_dir=False), name='frontend-assets')
