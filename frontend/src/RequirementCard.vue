<script setup>
import { computed, ref } from 'vue';

const props = defineProps({requirement: Object, areaName: String, resources: Array, busy: Boolean, initiallyOpen: Boolean});
const emit = defineEmits(['save']);
const document = props.requirement.document;
const {semantics, spatial_extent: area, temporal_extent: time} = document;
const {constraints, preferences, unresolved} = document.additional_information;
const title = semantics.name?.trim() || 'Structured requirement';
const needsClarification = unresolved.some(item => item.blocking);
const fields = computed(() => {
  const names = new Map(props.resources.map(item => [item.id,item.name]));
  return [
    ['Target data', [semantics.name,semantics.description].filter(Boolean).join('\n') || 'To be clarified'],
    ['Study area', [props.areaName || area.name,area.description].filter(Boolean).join('\n') || 'Not specified'],
    ['Purpose', semantics.purpose],
    ['Domain', semantics.domain.join(', ')],
    ['Time range', [time.start,time.end,time.description].filter(Boolean).join(' · ')],
    ['Geographic environment', document.geographic_environment],
    ['Data requirements', document.requirements],
    ['Constraints', constraints.join('\n')],
    ['Preferences', preferences.join('\n')],
    ['Provided resource references', document.available_resources.dataset_ids.map(id => names.get(id) || id).join('\n')],
  ].filter(([,value]) => value);
});
const edit = ref({
  name: semantics.name || '', description: semantics.description || '', purpose: semantics.purpose || '',
  area: area.description || '', requirements: document.requirements || '', resolved: [],
});
const raw = ref(JSON.stringify(document,null,2));
const error = ref('');
const nullable = value => value.trim() || null;
function saveFields() {
  const updated = JSON.parse(JSON.stringify(document));
  updated.semantics.name = nullable(edit.value.name);
  updated.semantics.description = nullable(edit.value.description);
  updated.semantics.purpose = nullable(edit.value.purpose);
  updated.spatial_extent.description = nullable(edit.value.area);
  updated.requirements = nullable(edit.value.requirements);
  updated.additional_information.unresolved = unresolved.filter((_item,index) => !edit.value.resolved.includes(index));
  emit('save', updated);
}
function saveRaw() {
  error.value = '';
  try { emit('save', JSON.parse(raw.value)); }
  catch { error.value = 'Enter valid JSON before saving.'; }
}
</script>
<template>
  <details class="surface result-card" :open="initiallyOpen">
    <summary class="result-head">
      <span class="result-chevron" aria-hidden="true"></span>
      <span class="result-title">{{ title }}</span>
      <span v-if="needsClarification" class="result-alert">Needs clarification</span>
      <span class="result-version" :aria-label="'Version ' + requirement.version">v{{ requirement.version }}</span>
    </summary>
    <div class="result-content">
    <dl class="result-fields">
      <div v-for="[label,value] in fields" :key="label"><dt>{{ label }}</dt><dd>{{ value }}</dd></div>
    </dl>
    <div v-if="unresolved.length" class="clarifications">
      <h3>Open questions</h3>
      <ul><li v-for="(item,index) in unresolved" :key="index"><strong v-if="item.blocking">Required: </strong>{{ item.description }}</li></ul>
    </div>
    <details>
      <summary>Edit requirement</summary>
      <form class="editor" @submit.prevent="saveFields">
        <label for="target-name-edit">Target name</label><input id="target-name-edit" v-model="edit.name">
        <label for="target-edit">Target description</label><textarea id="target-edit" v-model="edit.description" rows="2"></textarea>
        <label for="purpose-edit">Purpose</label><input id="purpose-edit" v-model="edit.purpose">
        <label for="area-edit">Study area description</label><textarea id="area-edit" v-model="edit.area" rows="2"></textarea>
        <label for="requirements-edit">Data requirements</label><textarea id="requirements-edit" v-model="edit.requirements" rows="2"></textarea>
        <label v-for="(item,index) in unresolved" :key="index" class="checkbox">
          <input v-model="edit.resolved" type="checkbox" :value="index"> Mark resolved: {{ item.description }}
        </label>
        <button class="button" :disabled="busy">Save new version</button>
      </form>
    </details>
    <details>
      <summary>View or edit JSON</summary>
      <form class="editor" @submit.prevent="saveRaw">
        <label for="requirement-json">Requirement JSON</label>
        <textarea id="requirement-json" class="code" v-model="raw" rows="13" spellcheck="false"></textarea>
        <p v-if="error" class="notice error" role="status">{{ error }}</p>
        <button class="button" :disabled="busy">Save JSON version</button>
      </form>
    </details>
    </div>
  </details>
</template>
