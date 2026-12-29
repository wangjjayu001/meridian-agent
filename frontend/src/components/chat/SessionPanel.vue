<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RefreshCw } from 'lucide-vue-next'
import { http } from '@/api/http'
import Modal from '@/components/ui/Modal.vue'

interface Option { id: string; label: string }
interface Field {
  key: string
  label: string
  choices?: string[]
  initial?: string
  required?: boolean
  when?: { key: string; equals: string }
}
interface Action extends Option { fields: Field[]; primary?: boolean }
interface Panel {
  title: string
  description: string
  item: string
  items: Option[]
  revision: number
  blocks: { title: string; text?: string; columns?: string[]; rows?: string[][] }[]
  status: string
  actions: Action[]
}
const props = defineProps<{ sessionId: string; refreshKey: number }>()
const panel = ref<Panel>()
const busy = ref(false)
const error = ref('')
const selected = ref('')
const editing = ref<Action>()
const values = ref<Record<string, string>>({})
const fields = computed(() => (editing.value?.fields || []).filter(f =>
  !f.when || values.value[f.when.key] === f.when.equals))
const missing = computed(() => fields.value.some(f => f.required && !values.value[f.key]?.trim()))

async function load(action = 'get', item = selected.value) {
  if (busy.value || (action !== 'get' && missing.value)) return
  busy.value = true
  error.value = ''
  const payload = action === 'get' ? {} : Object.fromEntries(fields.value.map(f => [f.key, values.value[f.key] || '']))
  try {
    const result = await http.post<Panel>('/sessions/' + props.sessionId + '/panel',
      { action, item, revision: panel.value?.revision ?? 0, values: payload }, { silent: true })
    selected.value = result.item
    panel.value = result
  } catch (err) {
    panel.value = undefined
    error.value = err instanceof Error ? err.message : '暂时无法获取数据'
  } finally {
    editing.value = undefined
    busy.value = false
  }
}
function choose(action: Action) {
  values.value = Object.fromEntries(action.fields.map(f => [f.key, f.initial || '']))
  editing.value = action
}
watch(() => props.refreshKey, () => load(), { immediate: true })
</script>

<template>
  <div class="panel" :aria-busy="busy">
    <div class="toolbar">
      <div><h2>{{ panel?.title || '交互' }}</h2><p>{{ panel?.description }}</p></div>
      <select v-if="panel?.items.length" aria-label="选择记录" :disabled="busy" :value="selected"
        @change="load('get', ($event.target as HTMLSelectElement).value)">
        <option v-for="opt in panel.items" :key="opt.id" :value="opt.id">{{ opt.label }}</option>
      </select>
      <button class="btn" :disabled="busy" @click="load()"><RefreshCw :size="14" /> 刷新</button>
    </div>
    <p v-if="error" role="alert">{{ error }}，请刷新后重试。</p>
    <p v-if="!panel && busy">正在读取最新记录…</p>
    <template v-if="panel">
      <section v-for="(block,i) in panel.blocks" :key="i">
        <h3>{{ block.title }}</h3>
        <p v-if="block.text">{{ block.text }}</p>
        <div v-if="block.columns" class="table-wrap">
          <table>
            <thead><tr><th v-for="(col,j) in block.columns" :key="j">{{ col }}</th></tr></thead>
            <tbody><tr v-for="(row,j) in block.rows" :key="j"><td v-for="(cell,k) in row" :key="k">{{ cell }}</td></tr></tbody>
          </table>
        </div>
      </section>
      <footer aria-live="polite">
        <strong>{{ panel.status }}</strong>
        <div v-if="panel.actions.length" class="buttons">
          <button v-for="a in panel.actions" :key="a.id" class="btn" :class="{ 'btn-primary': a.primary }"
            :data-action="a.id" :disabled="busy" @click="choose(a)">{{ a.label }}</button>
        </div>
      </footer>
      <Modal :open="!!editing" :title="editing?.label" @close="editing = undefined">
        <p>{{ panel.items.find(opt => opt.id === panel?.item)?.label }}　{{ panel.status }}</p>
        <label v-for="f in fields" :key="f.key">{{ f.label }}
          <select v-if="f.choices" v-model="values[f.key]"><option disabled value="">请选择</option>
            <option v-for="choice in f.choices" :key="choice">{{ choice }}</option></select>
          <textarea v-else v-model="values[f.key]" maxlength="240" placeholder="请勿填写个人信息" />
        </label>
        <template #footer>
          <button class="btn" @click="editing = undefined">取消</button>
          <button class="btn btn-primary" :disabled="busy || missing" @click="editing && load(editing.id)">确认提交</button>
        </template>
      </Modal>
    </template>
  </div>
</template>

<style scoped>
.panel { flex: 1; overflow: auto; padding: 22px clamp(14px, 4%, 52px) 0; font-size: 13px; line-height: 1.6; }
.toolbar, .buttons { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.toolbar { margin-bottom: 16px; }
.toolbar div { flex: 1; min-width: 180px; }
h2, h3, p { margin: 0; }
h2 { font-size: 18px; } h3 { font-size: 14px; }
p { color: var(--text-2); margin-top: 5px; white-space: pre-wrap; overflow-wrap: anywhere; }
.toolbar p { color: var(--text-3); }
section { border-top: 1px solid var(--border); padding: 16px 0; }
.table-wrap { overflow-x: auto; margin-top: 10px; }
table { border-collapse: collapse; width: 100%; font-variant-numeric: tabular-nums; }
th, td { text-align: left; padding: 8px 12px; white-space: nowrap; border-bottom: 1px solid var(--border); }
td:last-child { white-space: normal; min-width: 80px; overflow-wrap: anywhere; }
th { color: var(--text-2); background: var(--bg-muted); font-weight: 500; }
footer { position: sticky; bottom: 0; background: var(--bg-elev); border-top: 2px solid var(--primary); padding: 14px; }
.buttons { margin-top: 10px; }
select, textarea { padding: 8px 10px; color: var(--text); background: var(--bg-input); border: 1px solid var(--border-strong); border-radius: 6px; max-width: 100%; }
label { display: block; margin: 14px 0; }
label select, textarea { display: block; width: 100%; margin-top: 6px; }
</style>
