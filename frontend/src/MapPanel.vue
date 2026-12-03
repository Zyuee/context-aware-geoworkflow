<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import L from 'leaflet';

const props = defineProps({resources: Array, selection: String, preview: String, focused: String, taskId: String, busy: Boolean});
const emit = defineEmits(['resource']);
const canvas = ref(null);
const picker = ref(null);
const boundaryPicker = ref(null);
const drawing = ref(false);
const points = ref([]);
let map, layers, draft, resize;
const featureLayers = new Map();

function clearDraft() {
  drawing.value = false;
  points.value = [];
  draft?.setLatLngs([]);
}
function focusResource(id) {
  const layer = featureLayers.get(id);
  if (layer?.getBounds().isValid()) map.fitBounds(layer.getBounds(), {padding:[24,24], maxZoom:15});
}
function paint(locate = '') {
  if (!layers) return;
  layers.clearLayers();
  featureLayers.clear();
  const sorted = [...props.resources].sort((a,b) => Number(a.id === props.selection) - Number(b.id === props.selection));
  for (const item of sorted) {
    const geometry = item.boundary || item.vector;
    if (!geometry) continue;
    const style = item.id === props.preview && item.id !== props.selection ? {color:'#bf741f',weight:3,dashArray:'6 4',fillOpacity:.12} :
      item.id === props.selection ? {color:'#087b64',weight:3,fillOpacity:.17} :
      item.id === props.focused ? {color:'#bf741f',weight:3,fillOpacity:.2} : {color:'#527a9a',weight:2,fillOpacity:.1};
    const layer = L.geoJSON(geometry, {
      style, pointToLayer: (_feature, point) => L.circleMarker(point, {...style, radius:5}),
    }).addTo(layers);
    featureLayers.set(item.id, layer);
  }
  if (locate) focusResource(locate);
}
onMounted(() => {
  map = L.map(canvas.value, {zoomControl:false}).setView([30.62,119.87],9);
  L.control.zoom({position:'bottomright'}).addTo(map);
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom:19, attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  }).addTo(map);
  layers = L.featureGroup().addTo(map);
  draft = L.polygon([], {color:'#bf741f'}).addTo(map);
  map.on('click', ({latlng}) => {
    if (!drawing.value || props.busy) return;
    points.value.push(latlng);
    draft.setLatLngs(points.value);
  });
  resize = new ResizeObserver(() => map?.invalidateSize({pan:false}));
  resize.observe(canvas.value);
  paint();
});
onBeforeUnmount(() => { resize?.disconnect(); map?.remove(); });
watch(() => [props.resources, props.selection, props.focused, props.preview], (now, old) => {
  paint(now[3] && now[3] !== old[3] ? now[3] : now[1] && now[1] !== old[1] ? now[1] : now[2] !== old[2] ? now[2] : '');
});
watch(() => props.taskId, async () => {
  clearDraft();
  await nextTick();
  if (props.selection) focusResource(props.selection);
  else if (layers?.getBounds().isValid()) map.fitBounds(layers.getBounds(), {padding:[24,24],maxZoom:15});
  else map?.setView([30.62,119.87],9);
});
function saveDraw() {
  const ring = points.value.map(p => [p.lng,p.lat]);
  emit('resource', {geometry:{type:'Polygon',coordinates:[[...ring,ring[0]]]}});
}
function upload(event, boundary = false) {
  const file = event.target.files[0];
  if (!file) return;
  const data = new FormData();
  data.append('file', file);
  emit('resource', {file:data,boundary});
  event.target.value = '';
}
defineExpose({clearDraft, focusResource});
</script>

<template>
  <div class="map-header">
    <h2 id="map-title">Map</h2>
    <div class="map-tools">
      <input ref="picker" type="file" accept=".geojson,.json,.zip" hidden @change="upload">
      <input ref="boundaryPicker" type="file" accept=".geojson,.json,.zip" hidden @change="upload($event, true)">
      <button class="button secondary compact" :disabled="!taskId || busy" @click="picker.click()">Upload data</button>
      <button class="button secondary compact" :disabled="!taskId || busy" @click="boundaryPicker.click()">Upload boundary</button>
      <button class="button secondary compact" :disabled="!taskId || busy || drawing" @click="drawing = true">Draw area</button>
    </div>
  </div>
  <div class="map-canvas" :class="{drawing}" ref="canvas" aria-label="Study area map"></div>
  <div v-if="drawing" class="draw-bar">
    <span>{{ points.length }} vertices. Click the map to add points.</span>
    <button class="button compact" :disabled="busy || points.length < 3" @click="saveDraw">Preview area</button>
    <button class="button secondary compact" :disabled="busy" @click="clearDraft">Cancel</button>
  </div>
</template>
