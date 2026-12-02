<script setup>
import { computed, onMounted, ref, watch } from 'vue';
import MapPanel from './MapPanel.vue';
import RequirementCard from './RequirementCard.vue';

const tasks = ref([]);
const task = ref(null);
const question = ref('');
const taskName = ref('');
const renaming = ref(false);
const areaId = ref('');
const focused = ref('');
const sidebar = ref(true);
const busy = ref(false);
const status = ref('');
const failure = ref('');
const candidates = ref([]);
const candidateState = ref('');
const endpoint = computed(() => task.value ? '/api/tasks/' + task.value.id : '/api/tasks');
const resources = computed(() => task.value?.resources || []);
const selected = computed(() => resources.value.find(item => item.id === areaId.value));
const requirement = computed(() => task.value?.requirement);
const savedAreaId = computed(() => requirement.value?.document.spatial_extent.boundary_resource_id || '');
const versionArea = computed(() => resources.value.find(item => item.id === savedAreaId.value)?.name);
const selectionChanged = computed(() => Boolean(requirement.value) && areaId.value !== savedAreaId.value);
const mapPanel = ref(null);
const studyAreaPicker = ref(null);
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
  areaId.value = value?.requirement?.document.spatial_extent.boundary_resource_id || '';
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
      ? await api(target + '/resources', { method: 'POST', body: upload.file })
      : await api(target + '/boundary', json('POST', upload.geometry));
    task.value = await api(target);
    if (upload.geometry) areaId.value = created.id;
    focused.value = created.id;
    mapPanel.value?.clearDraft();
    status.value = upload.file ? 'Vector uploaded.' : 'Study area saved and selected.';
  }, upload.file ? 'Uploading vector…' : 'Saving study area…');
}
function selectArea(id) {
  areaId.value = id;
  focused.value = id;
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
    <span class="topbar-caption">Geospatial modelling workbench</span>
  </header>
  <main class="workbench" :class="{collapsed: !sidebar}">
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
          <div class="area-summary">
            <span>Study area</span><strong>{{ selected?.name || 'Not selected' }}</strong>
            <a class="area-link" href="#area" @click.prevent="studyAreaPicker?.focus()">{{ selected ? 'Change on map' : 'Select on map' }}</a>
          </div>
          <button class="button" :disabled="busy" @click="analyze">Structure question</button>
        </template>
      </section>
      <p v-if="status || failure" class="notice" :class="{error: failure}" role="status">{{ failure || status }}</p>
      <p v-if="selectionChanged" class="notice">The saved requirement uses {{ versionArea || 'no selected study area' }}. Structure the question again to use the current selection.</p>
      <RequirementCard v-if="requirement" :key="task.id + ':' + requirement.version"
        :requirement="requirement" :area-name="versionArea" :resources="resources"
        :busy="busy" @save="save" />
      </div>
    </section>

    <section class="gis" id="gis" aria-labelledby="map-title">
      <MapPanel ref="mapPanel" :resources="resources" :selection="areaId" :focused="focused"
        :task-id="task?.id" :busy="busy" @resource="addResource" />
      <div class="map-details">
        <label for="area">Study area</label>
        <select id="area" ref="studyAreaPicker" :value="areaId" :disabled="!task || busy" @change="selectArea($event.target.value)">
          <option value="">No study area selected</option>
          <option v-for="item in resources.filter(r => r.can_use_as_boundary)" :key="item.id" :value="item.id">{{ item.name }}</option>
        </select>

        <h2>Data resources</h2>
        <h3>Task layers</h3>
        <ul v-if="resources.length" class="resource-list">
          <li v-for="item in resources" :key="item.id">
            <button class="resource-link" :class="{selected: item.id === areaId}" type="button"
              @click="focused = item.id; mapPanel?.focusResource(item.id)">{{ item.name }}</button>
            <span v-if="item.id === areaId" class="chip">Study area</span>
          </li>
        </ul>
        <p v-else class="muted">No task layers yet.</p>
        <h3>Spatial candidates</h3>
        <p v-if="!areaId || candidateState" class="muted">{{ areaId ? candidateState : 'Select a study area to search task data.' }}</p>
        <ul v-if="candidates.length" class="resource-list">
          <li v-for="item in candidates" :key="item.id">
            <button class="resource-link" type="button" @click="focused = item.id; mapPanel?.focusResource(item.id)">{{ item.name }}</button>
            <span class="chip">{{ item.coverage === 'full' ? 'Full coverage' : 'Partial coverage' }}</span>
          </li>
        </ul>
      </div>
    </section>
  </main>
</template>
