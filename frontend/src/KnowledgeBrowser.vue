<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue';
import cytoscape from 'cytoscape';

const canvas = ref(null);
const graph = ref(null);
const selection = ref('');
const search = ref('');
const error = ref('');
let diagram, observer, request;

const active = computed(() => graph.value?.details[selection.value]);
const matches = computed(() => {
  const query = search.value.trim().toLowerCase();
  return (graph.value?.nodes || []).filter(node => {
    const record = graph.value.details[node.id].record;
    const algorithms = (record.algorithm_uses || []).flatMap(use =>
      [use.algorithm_id, graph.value.details[use.algorithm_id]?.label]);
    return [node.label, record.name, record.provider, ...algorithms]
      .some(value => value?.toLowerCase().includes(query));
  });
});
const connections = computed(() => (graph.value?.edges || []).filter(edge =>
  edge.source === selection.value || edge.target === selection.value));
const selectedEdge = computed(() => graph.value?.edges.find(edge => edge.id === selection.value));
const nodeNames = computed(() => new Map((graph.value?.nodes || []).map(node => [node.id, node.label])));
const fields = computed(() => Object.entries(active.value?.record || {}).filter(([key, value]) =>
  value != null && !['evidence', 'variants', 'execution_entries', 'name', 'algorithm_uses'].includes(key) &&
  (typeof value !== 'object' || Array.isArray(value))));
const sources = computed(() => {
  if (!active.value) return [];
  const references = new Set();
  function collect(value) {
    if (value && typeof value === 'object') {
      for (const [key, item] of Object.entries(value)) {
        if (key === 'evidence') for (const id of [item].flat()) references.add(id);
        else collect(item);
      }
    }
  }
  collect(active.value);
  for (const use of active.value.record.algorithm_uses || []) {
    collect(graph.value.details[use.algorithm_id]?.record);
  }
  return [...references].flatMap(id => graph.value.evidence[id] ? [{ id, ...graph.value.evidence[id] }] : []);
});

const display = value => Array.isArray(value) ? value.map(heading).join(', ') :
  typeof value === 'boolean' ? (value ? 'Yes' : 'No') : value;
const heading = key => key.replaceAll('_', ' ');

function select(id, center = false) {
  selection.value = id;
  if (!diagram) return;
  diagram.$(':selected').unselect();
  diagram.elements().removeClass('outside-selection');
  if (id) {
    const element = diagram.getElementById(id);
    element.select();
    const related = element.isNode() ? element.closedNeighborhood() : element.union(element.connectedNodes());
    diagram.elements().difference(related).addClass('outside-selection');
    if (center) {
      diagram.zoom(Math.max(diagram.zoom(), .75));
      diagram.center(element.isNode() ? element : element.connectedNodes());
    }
  }
}

function fit() {
  select('');
  diagram?.fit(undefined, 38);
}

async function load() {
  request?.abort();
  request = new AbortController();
  error.value = '';
  try {
    const reply = await fetch('/api/knowledge/graph', { signal: request.signal });
    if (!reply.ok) throw new Error('The knowledge graph could not be loaded.');
    graph.value = await reply.json();
    await nextTick();
    if (!canvas.value) return;
    diagram = cytoscape({
      container: canvas.value,
      elements: [
        ...graph.value.nodes.map(data => ({ data })),
        ...graph.value.edges.map(edge => ({ data: { ...edge, relationship: edge.kind === 'input' ? 'Input' : 'Output' } })),
      ],
      layout: { name: 'cose', animate: false, padding: 38, idealEdgeLength: 165, nodeRepulsion: 14000 },
      minZoom: .1, maxZoom: 3, boxSelectionEnabled: false,
      style: [
        { selector: 'node', style: { shape: 'ellipse', width: 96, height: 96, label: 'data(label)',
          'text-valign': 'center', 'text-halign': 'center', 'text-wrap': 'wrap',
          'text-overflow-wrap': 'anywhere', 'text-max-width': 76,
          'font-size': 12, color: '#173b43', 'background-color': '#d6ebe4', 'border-width': 1, 'border-color': '#81b3a6' } },
        { selector: 'node[kind = "model"]', style: { 'background-color': '#e2ebfb', 'border-color': '#87a2c7' } },
        { selector: 'edge', style: { width: 2, label: 'data(relationship)', 'curve-style': 'bezier',
          'target-arrow-shape': 'triangle', 'target-arrow-color': '#65808a', 'line-color': '#65808a',
          'font-size': 10, 'min-zoomed-font-size': 7, color: '#365a64', 'text-background-color': '#fafcfc', 'text-background-opacity': 1,
          'text-background-padding': 2 } },
        { selector: 'edge[?optional]', style: { 'line-style': 'dashed' } },
        { selector: 'node:selected', style: { 'border-width': 3, 'border-color': '#076655' } },
        { selector: 'edge:selected', style: { width: 4, 'line-color': '#076655', 'target-arrow-color': '#076655' } },
        { selector: '.outside-selection', style: { opacity: .18 } },
      ],
    });
    diagram.on('tap', 'node, edge', event => select(event.target.id()));
    diagram.on('tap', event => { if (event.target === diagram) select(''); });
    observer = new ResizeObserver(() => diagram?.resize());
    observer.observe(canvas.value);
  } catch (failure) {
    if (failure.name !== 'AbortError') error.value = failure.message;
  }
}

onMounted(load);
onBeforeUnmount(() => { request?.abort(); observer?.disconnect(); diagram?.destroy(); });
</script>

<template>
  <main class="knowledge-library" aria-labelledby="knowledge-title">
    <header class="knowledge-header">
      <div>
        <h1 id="knowledge-title">Knowledge library</h1>
        <p class="muted">Browse data concepts, models and their relationships.</p>
      </div>
      <span v-if="graph" class="muted">{{ graph.backend === 'age' ? 'Apache AGE' : 'YAML preview' }} · {{ graph.nodes.length }} entities</span>
    </header>
    <div v-if="error" class="notice error" role="alert">{{ error }} <button class="button secondary" @click="load">Retry</button></div>
    <p v-else-if="!graph" class="muted" role="status">Loading knowledge graph…</p>
    <div v-if="graph" class="knowledge-grid">
      <aside class="knowledge-index" aria-label="Knowledge entities">
        <label for="knowledge-search">Find an entity</label>
        <input id="knowledge-search" v-model="search" type="search" placeholder="Search name or algorithm">
        <ul class="task-list">
          <li v-for="node in matches" :key="node.id">
            <button class="task-link" :aria-pressed="selection === node.id" @click="select(node.id, true)">
              <span class="legend-dot" :class="node.kind"></span>{{ node.label }}
            </button>
          </li>
        </ul>
        <p v-if="!matches.length" class="muted">No matching entities.</p>
      </aside>

      <section class="knowledge-canvas" aria-label="Knowledge graph">
        <div class="knowledge-tools">
          <span><i class="legend-dot data" aria-hidden="true"></i> Data</span>
          <span><i class="legend-dot model" aria-hidden="true"></i> Model</span>
          <span>Data → Model: input · Model → Data: output</span>
          <span><i class="legend-dash" aria-hidden="true"></i> Optional input</span>
          <button class="button secondary compact" @click="fit">Fit graph</button>
        </div>
        <div ref="canvas" class="graph-surface"></div>
      </section>

      <aside class="knowledge-detail" aria-label="Knowledge details">
        <template v-if="active">
          <div class="task-heading"><span class="chip">{{ active.kind }}</span><button class="button secondary compact" @click="select('')">Close details</button></div>
          <h2>{{ active.label }}</h2>
          <p v-if="active.record.name" class="muted">{{ active.record.name }}</p>
          <p v-if="selectedEdge" class="muted">{{ nodeNames.get(selectedEdge.source) }} → {{ nodeNames.get(selectedEdge.target) }}</p>
          <dl class="knowledge-fields">
            <template v-for="[key, value] in fields" :key="key">
              <dt>{{ heading(key) }}</dt><dd>{{ display(value) }}</dd>
            </template>
          </dl>
          <section v-if="active.record.execution_entries?.length">
            <h3>Execution</h3>
            <ul class="knowledge-notes"><li v-for="entry in active.record.execution_entries" :key="entry.environment + entry.command">
              <strong>{{ entry.command }}</strong>
              <p class="muted">{{ heading(entry.environment) }} · {{ heading(entry.status) }}<template v-if="entry.minimum_version"> · version ≥ {{ entry.minimum_version }}</template></p>
            </li></ul>
          </section>
          <p v-else-if="active.record.qgis_processing" class="muted">QGIS execution mapping: {{ heading(active.record.qgis_processing.status) }}</p>
          <section v-if="active.record.algorithm_uses?.length">
            <h3>Algorithms</h3>
            <ul class="knowledge-notes">
              <li v-for="(use, index) in active.record.algorithm_uses" :key="index">
                <strong>{{ graph.details[use.algorithm_id]?.label || use.algorithm_id }}</strong>
                <p class="muted">
                  {{ heading(use.stage) }} · {{ heading(use.role) }}
                  <template v-if="use.mode"> · {{ heading(use.mode) }}</template>
                  <template v-if="use.default"> · Default</template>
                </p>
                <p v-if="use.implementation">{{ use.implementation }}</p>
                <p v-if="use.input_port" class="muted">Required input · {{ use.input_port }}</p>
                <p v-if="use.when" class="muted">{{ Object.entries(use.when).map(([key, value]) => key + ' = ' + value).join(', ') }}</p>
                <p class="muted">Output ports · {{ use.output_ports.join(', ') }}</p>
                <div v-for="condition in use.applicability || []" :key="condition.check">
                  <p>{{ condition.check }}</p>
                  <p>{{ condition.effect }}</p>
                  <p v-if="condition.context_dimensions?.length" class="muted">{{ display(condition.context_dimensions) }}</p>
                </div>
              </li>
            </ul>
          </section>
          <section v-if="active.record.variants">
            <h3>Output variants</h3>
            <ul class="knowledge-notes"><li v-for="(variant, index) in active.record.variants" :key="index">
              <strong>{{ Object.entries(variant.when).map(([key, value]) => key + ' = ' + value).join(', ') }}</strong>
              <p>{{ Object.entries(variant).filter(([key]) => key !== 'when').map(([key, value]) => heading(key) + ': ' + value).join(' · ') }}</p>
            </li></ul>
          </section>
          <section v-if="connections.length">
            <h3>Relationships</h3>
            <ul class="resource-list">
              <li v-for="edge in connections" :key="edge.id"><button class="resource-link" @click="select(edge.id, true)">
                {{ nodeNames.get(edge.source === selection ? edge.target : edge.source) }} · {{ edge.kind === 'input' ? 'Input' : 'Output' }} · {{ edge.label }}
              </button></li>
            </ul>
          </section>
          <section v-if="active.record.parameters">
            <h3>Parameters</h3>
            <ul class="knowledge-notes"><li v-for="(parameter, key) in active.record.parameters" :key="key">
              <strong>{{ key }}</strong><p v-if="parameter.effect">{{ parameter.effect }}</p>
              <p v-if="parameter.default !== undefined" class="muted">Default: {{ display(parameter.default) }}</p>
              <p v-if="parameter.values" class="muted">{{ parameter.values.map(value => String(value)).join(', ') }}</p>
            </li></ul>
          </section>
          <section v-if="active.record.modes">
            <h3>Input modes</h3>
            <ul class="knowledge-notes"><li v-for="(mode, key) in active.record.modes" :key="key">
              <strong>{{ heading(key) }}</strong><p>{{ mode.external_inputs.join(', ') }}</p>
            </li></ul>
          </section>
          <section v-if="active.conditions.length">
            <h3>Conditions and guidance</h3>
            <ul class="knowledge-notes"><li v-for="item in active.conditions" :key="item.id">
              <strong>{{ heading(item.when) }}</strong><p>{{ item.check }}</p>
              <p v-if="item.context_dimensions?.length" class="muted">{{ display(item.context_dimensions) }}</p>
              <p v-if="item.on_unknown" class="muted">{{ item.on_unknown }}</p>
            </li></ul>
          </section>
          <section v-if="sources.length">
            <h3>Sources</h3>
            <ul class="knowledge-notes"><li v-for="source in sources" :key="source.id">
              <a v-if="source.url?.startsWith('https://')" :href="source.url" target="_blank" rel="noopener noreferrer">{{ source.title }}</a>
              <span v-else>{{ source.title }}</span>
              <p class="muted">{{ source.section }}<template v-if="source.item"> · {{ source.item }}</template></p>
            </li></ul>
          </section>
        </template>
        <p v-else class="muted">Select a node or relationship to inspect its knowledge and sources.</p>
      </aside>
    </div>
  </main>
</template>

<style scoped>
.knowledge-library { padding:1rem; max-width:1600px; margin:auto; }
.knowledge-header,.knowledge-tools { display:flex; align-items:center; gap:.65rem; flex-wrap:wrap; }
.knowledge-header { justify-content:space-between; margin-bottom:.8rem; }
.knowledge-grid { display:grid; grid-template-columns:minmax(155px,205px) minmax(0,1fr) minmax(240px,330px);
  min-height:540px; border:1px solid var(--line); border-radius:9px; overflow:hidden; background:white; }
.knowledge-index,.knowledge-detail { padding:.8rem; overflow:auto; max-height:calc(100dvh - 145px); }
.knowledge-index { border-right:1px solid var(--line); }
.knowledge-index input { margin-top:.35rem; }
.knowledge-index button[aria-pressed=true] { background:#d6ebe4; }
.knowledge-canvas { min-width:0; display:flex; flex-direction:column; background:#fafcfc; }
.knowledge-tools { padding:.55rem .7rem; border-bottom:1px solid var(--line); color:var(--muted); font-size:.86rem; }
.knowledge-tools button { margin-left:auto; }
.graph-surface { flex:1; min-height:460px; position:relative; }
.legend-dot { display:inline-block; vertical-align:middle; margin-right:.25rem;
  width:.65rem; height:.65rem; border-radius:50%; background:#b7d9cc; }
.legend-dot.model { background:#c1d0eb; }
.legend-dash { display:inline-block; width:.8rem; margin-right:.25rem;
  vertical-align:middle; border-top:2px dashed #65808a; }
.knowledge-detail { border-left:1px solid var(--line); overflow-wrap:anywhere; }
.knowledge-detail h2 { margin:.6rem 0; }
.knowledge-detail h3 { margin-top:.8rem; }
.knowledge-fields,.knowledge-notes { margin:.4rem 0; }
.knowledge-fields dt { text-transform:capitalize; margin-top:.4rem; }
.knowledge-notes { padding-left:1rem; }
.knowledge-notes li { margin-bottom:.45rem; }
@media(max-width:900px) {
  .knowledge-grid { grid-template-columns:minmax(145px,185px) minmax(0,1fr); }
  .knowledge-detail { grid-column:1/-1; border-left:0; border-top:1px solid var(--line); max-height:none; }
}
@media(max-width:590px) {
  .knowledge-grid { grid-template-columns:minmax(0,1fr); }
  .knowledge-index { border-right:0; border-bottom:1px solid var(--line); max-height:220px; }
  .graph-surface { min-height:340px; }
}
</style>
