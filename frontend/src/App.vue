<script setup>
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import MapPanel from './MapPanel.vue';
import RequirementCard from './RequirementCard.vue';

const KnowledgeBrowser = defineAsyncComponent(() => import('./KnowledgeBrowser.vue'));
const viewingKnowledge = ref(window.location.hash === '#knowledge');
function updateView() {
  viewingKnowledge.value = window.location.hash === '#knowledge';
}
onMounted(() => window.addEventListener('hashchange', updateView));
onBeforeUnmount(() => window.removeEventListener('hashchange', updateView));

const tasks = ref([]);
const task = ref(null);
const question = ref('');
const taskName = ref('');
const renaming = ref(false);
const pendingArea = ref(null);
const clarification = ref('');
const focused = ref('');
const sidebar = ref(true);
const busy = ref(false);
const status = ref('');
const failure = ref('');
const candidates = ref([]);
const candidateState = ref('');
const endpoint = computed(() => task.value ? '/api/tasks/' + task.value.id : '/api/tasks');
const resources = computed(() => task.value?.resources || []);
const areaId = computed(() => task.value?.active_boundary_id || '');
const selectedName = computed(() => task.value?.active_boundary_name || '');
const mapResources = computed(() => resources.value.filter(resource =>
  [areaId.value, pendingArea.value?.id, focused.value].includes(resource.id)));
const requirement = computed(() => task.value?.requirement);
const confirmed = computed(() => task.value?.stage === 'awaiting_reasoning');
const mapPanel = ref(null);
const studyAreaPanel = ref(null);
let candidateRequest = 0;

async function api(url, options) {
  const response = await fetch(url, options);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail :
    body.detail?.[0]?.msg || 'Request failed (' + response.status + ')');
  return body;
}
const json = (method, value) => ({
  method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(value),
});

async function run(action, message = '') {
  if (busy.value) return;
  busy.value = true;
  failure.value = '';
  status.value = message;
  try { await action(); }
  catch (error) { failure.value = error.message; status.value = ''; }
  finally { busy.value = false; }
}

function showTask(value) {
  task.value = value;
  question.value = value?.question || '';
  taskName.value = value?.name || '';
  renaming.value = false;
  pendingArea.value = null;
  clarification.value = '';
  focused.value = '';
}
function openTask(id) {
  if (id === task.value?.id) return;
  run(async () => showTask(await api('/api/tasks/' + id)), 'Opening task…').then(() => {
    if (!failure.value) status.value = '';
  });
}
function newTask() {
  if (busy.value) return;
  status.value = failure.value = '';
  showTask(null);
}
function create() {
  if (!question.value.trim()) return;
  run(async () => {
    const created = await api('/api/tasks', json('POST', { question: question.value, name: taskName.value }));
    showTask({ ...created, resources: [], requirement: null });
    tasks.value = [created, ...tasks.value];
    status.value = 'Task created. Select a study area or structure the question.';
  }, 'Creating task…');
}
function beginRename() {
  taskName.value = task.value.name;
  renaming.value = true;
}
function rename() {
  if (!taskName.value.trim()) return;
  run(async () => {
    const updated = await api(endpoint.value, json('PATCH', { name: taskName.value }));
    task.value = { ...task.value, name: updated.name };
    tasks.value = tasks.value.map(item => item.id === updated.id ? updated : item);
    renaming.value = false;
    status.value = 'Task renamed.';
  }, 'Renaming task…');
}
function analyze() {
  run(async () => {
    task.value = await api(endpoint.value + '/understand',
      json('POST', { boundary_id: areaId.value || null }));
    status.value = '';
  }, 'Structuring the question…');
}
function submitClarification() {
  if (!clarification.value.trim()) return;
  run(async () => {
    const version = requirement.value.version;
    task.value = await api(endpoint.value + '/clarifications', json('POST', {
      base_version: version, message: clarification.value,
    }));
    clarification.value = '';
    status.value = task.value.requirement.version === version ? 'Clarification recorded. The draft did not change.' : 'Draft updated.';
  }, 'Updating draft…');
}
function confirmRequirement() {
  run(async () => {
    task.value = await api(endpoint.value + '/confirm', json('POST', {base_version:requirement.value.version}));
    status.value = '';
  }, 'Confirming requirement…');
}
function save(document) {
  run(async () => {
    task.value = await api(endpoint.value + '/requirement',
      json('PUT', { base_version: requirement.value.version, document }));
    status.value = 'Requirement saved.';
  }, 'Saving requirement…');
}
function addResource(upload) {
  run(async () => {
    const target = endpoint.value;
    const created = upload.file
      ? await api(target + '/resources' + (upload.boundary ? '?boundary=true' : ''), { method: 'POST', body: upload.file })
      : await api(target + '/boundary', json('POST', upload.geometry));
    task.value = await api(target);
    if (upload.geometry || upload.boundary) proposeArea(created.id);
    mapPanel.value?.clearDraft();
    status.value = upload.geometry || upload.boundary ? 'Review the new boundary on the map and apply it.' : 'Data uploaded. Spatial candidates were refreshed.';
  }, upload.file ? 'Uploading vector…' : 'Saving study area…');
}
function proposeArea(id) {
  const item = resources.value.find(resource => resource.id === id);
  if (item) pendingArea.value = {id, name:id === areaId.value ? selectedName.value : item.name};
}
function openStudyArea() {
  studyAreaPanel.value?.focus();
}
function applyArea() {
  run(async () => {
    const area = pendingArea.value;
    task.value = await api(endpoint.value + '/study-area', json('PUT', {
      boundary_id:area.id, name:area.name.trim() || null, base_version:requirement.value?.version ?? null,
    }));
    pendingArea.value = null;
    focused.value = '';
    status.value = 'Study area updated.';
  }, 'Applying study area…');
}
function cancelArea() {
  pendingArea.value = null;
  status.value = '';
}

watch([endpoint, areaId, resources], async ([url, id]) => {
  const request = ++candidateRequest;
  candidates.value = [];
  candidateState.value = '';
  if (!id) return;
  candidateState.value = 'Finding candidates…';
  try {
    const result = await api(url + '/resources/candidates?boundary_id=' + encodeURIComponent(id));
    if (request === candidateRequest) {
      candidates.value = result.candidates;
      candidateState.value = result.candidates.length ? '' : 'No uploaded datasets intersect this area.';
    }
  } catch (error) {
    if (request === candidateRequest) candidateState.value = error.message;
  }
});
onMounted(() => run(async () => { tasks.value = await api('/api/tasks'); }));
</script>

<template>
  <header class="topbar">
    <div class="brand"><span class="mark" aria-hidden="true">◈</span><span>GeoWorkflow</span></div>
    <nav class="topbar-nav" aria-label="Workbench views">
      <a href="#workbench" :aria-current="!viewingKnowledge ? 'page' : undefined">Workbench</a>
      <a href="#knowledge" :aria-current="viewingKnowledge ? 'page' : undefined">Knowledge library</a>
    </nav>
  </header>
  <KnowledgeBrowser v-if="viewingKnowledge" />
  <main v-show="!viewingKnowledge" class="workbench" :class="{collapsed: !sidebar}">
    <aside class="task-rail" aria-label="Modelling tasks">
      <div class="rail-head">
        <h2 v-if="sidebar">Tasks</h2>
        <button class="icon-btn" type="button" :aria-expanded="sidebar" aria-controls="task-navigation"
          :aria-label="sidebar ? 'Collapse tasks' : 'Expand tasks'" @click="sidebar = !sidebar">☰</button>
      </div>
      <nav v-show="sidebar" id="task-navigation">
        <button class="button secondary new-task" :disabled="busy" @click="newTask">+ New task</button>
        <ul class="task-list">
          <li v-for="item in tasks" :key="item.id">
            <button class="task-link" :aria-current="task?.id === item.id ? 'true' : undefined"
              :disabled="busy" :title="item.name" @click="openTask(item.id)">{{ item.name }}</button>
          </li>
        </ul>
      </nav>
    </aside>

    <section class="modelling" aria-labelledby="modelling-title">
      <div class="section-title"><h1 id="modelling-title">Modelling</h1><a class="map-jump" href="#gis">Go to map</a></div>
      <div class="modelling-content">
      <section class="surface question-card">
        <form v-if="!task" @submit.prevent="create">
          <label for="task-name">Task name (optional)</label>
          <input id="task-name" v-model="taskName" maxlength="80" placeholder="e.g. Slope analysis">
          <label for="question">Describe your modelling task</label>
          <textarea id="question" v-model="question" required maxlength="12000" rows="4"
            placeholder="Prepare a slope raster for the study area, in degrees."></textarea>
          <button class="button" :disabled="busy || !question.trim()">Create task</button>
        </form>
        <template v-else>
          <form v-if="renaming" @submit.prevent="rename">
            <label for="rename-task">Task name</label>
            <input id="rename-task" v-model="taskName" maxlength="80" required>
            <div class="task-heading">
              <button class="button compact" :disabled="busy || !taskName.trim()">Save name</button>
              <button class="button secondary compact" type="button" :disabled="busy" @click="renaming = false">Cancel</button>
            </div>
          </form>
          <div v-else class="task-heading">
            <h2>{{ task.name }}</h2>
            <button class="button secondary compact" :disabled="busy" @click="beginRename">Rename</button>
          </div>
          <p class="question">{{ task.question }}</p>
          <p v-if="!requirement" class="muted">Problem initialization</p>
          <div class="area-summary">
            <span>Study area</span><strong>{{ selectedName || 'Not selected' }}</strong>
            <a class="area-link" href="#study-area" @click.prevent="openStudyArea">{{ selectedName ? 'View on map' : 'Select on map' }}</a>
          </div>
          <button v-if="!requirement" class="button" :disabled="busy || !!pendingArea" @click="analyze">Structure question</button>
        </template>
      </section>
      <p v-if="status || failure" class="notice" :class="{error: failure}" role="status">{{ failure || status }}</p>
      <p v-if="pendingArea" class="notice">A new study area is being previewed. Apply it on the right or cancel the preview.</p>
      <RequirementCard v-if="requirement" :key="task.id + ':' + requirement.version"
        :requirement="requirement" :area-name="selectedName" :resources="resources"
        :busy="busy" :initially-open="!confirmed && !task.can_confirm" @save="save" />
      <section v-if="requirement" class="surface draft-status" aria-labelledby="stage-title">
        <h2 id="stage-title">{{ confirmed ? 'Confirmed · Awaiting reasoning' : 'Problem initialization' }}</h2>
        <template v-if="!confirmed">
          <ul v-if="task.missing_fields?.length" class="draft-issues">
            <li v-if="task.missing_fields.includes('target_data')">Which target data do you want to produce?</li>
            <li v-if="task.missing_fields.includes('study_area')">Select and apply a study area on the map.</li>
          </ul>
          <p v-else-if="!task.can_confirm" class="notice">Resolve the blocking questions in the draft before confirming.</p>
          <p v-else class="muted">Review the draft before confirming.</p>
          <form class="editor" @submit.prevent="submitClarification">
            <label for="clarification">Add clarification or correct the draft</label>
            <textarea id="clarification" v-model="clarification" rows="2" maxlength="6000" placeholder="e.g. Produce a slope raster in degrees."></textarea>
            <button class="button secondary" :disabled="busy || !!pendingArea || !clarification.trim()">Update draft</button>
          </form>
          <button v-if="task.can_confirm" class="button" :disabled="busy || !!pendingArea || !!clarification.trim()" @click="confirmRequirement">Confirm requirement</button>
        </template>
        <p v-else class="muted">Version {{ task.confirmed_version }} is ready for the workflow stage.</p>
        <details v-if="task.clarifications?.length">
          <summary>Clarification history</summary>
          <ol><li v-for="(entry,i) in task.clarifications" :key="i">{{ entry.message }} <span class="muted">· v{{ entry.requirement_version }}</span></li></ol>
        </details>
      </section>
      </div>
    </section>

    <section class="gis" id="gis" aria-labelledby="map-title">
      <MapPanel ref="mapPanel" :resources="mapResources" :selection="areaId" :preview="pendingArea?.id" :focused="focused"
        :task-id="task?.id" :busy="busy" @resource="addResource" />
      <div class="map-details">
        <section id="study-area" ref="studyAreaPanel" tabindex="-1" aria-labelledby="study-area-title">
          <div class="task-heading">
            <h2 id="study-area-title">Study area</h2>
            <button v-if="areaId && !pendingArea" type="button" class="button secondary compact" :disabled="busy" @click="proposeArea(areaId)">Rename area</button>
          </div>
          <p>{{ selectedName || 'Draw or upload a boundary to define the study area.' }}</p>
          <form v-if="pendingArea" class="editor area-preview" @submit.prevent="applyArea">
            <label for="area-name">Study area name</label>
            <input id="area-name" v-model="pendingArea.name" maxlength="160">
            <div class="map-tools">
              <button class="button compact" :disabled="busy">Update study area</button>
              <button type="button" class="button secondary compact" :disabled="busy" @click="cancelArea">Cancel</button>
            </div>
          </form>
        </section>
        <h2>Data in the study area</h2>
        <p v-if="!areaId || candidateState" class="muted">{{ areaId ? candidateState : 'Apply a study area to find spatial candidates.' }}</p>
        <ul v-if="candidates.length" class="resource-list">
          <li v-for="item in candidates" :key="item.id">
            <button class="resource-link" type="button" @click="focused = item.id; mapPanel?.focusResource(item.id)">{{ item.name }}</button>
            <span class="chip">{{ {full:'Full coverage', partial:'Partial coverage', intersects:'Intersects'}[item.coverage] }}</span>
            <button v-if="resources.some(r => r.id === item.id && r.can_use_as_boundary)" type="button"
              class="button secondary compact" :disabled="busy" @click="proposeArea(item.id)">Use as area</button>
          </li>
        </ul>
      </div>
    </section>
  </main>
</template>
