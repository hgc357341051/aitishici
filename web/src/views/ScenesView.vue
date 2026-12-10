<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import {
  AlertCircle, CheckCircle2, Info, Layers, LoaderCircle, Pencil,
  Plus, RefreshCw, RotateCcw, Trash2,
} from 'lucide-vue-next'
import { api } from '../api/client'
import { BUILTIN_SCENES } from '../api/builtin-scenes'
import { MAX_RULES_CHARS } from '../api/types'
import type { Scene } from '../api/types'
import { useAppStore } from '../stores/app'
import SceneForm from '../components/SceneForm.vue'
import GenerateRulesPanel from '../components/GenerateRulesPanel.vue'
import RestoreDefaultsDialog from '../components/RestoreDefaultsDialog.vue'

const store = useAppStore()
const selectedId = ref('')
const rules = ref('')
const saving = ref(false)
const saveError = ref('')
const savedMark = ref(false)
const genBusy = ref(false)
const formOpen = ref(false)
const editing = ref<Scene | null>(null)
const deleteTarget = ref<Scene | null>(null)
const restoreOpen = ref(false)
const restoring = ref(false)
const restoreError = ref('')
const actionError = ref('')
const removedIds = ref<Set<string>>(new Set())
let undoTimer = 0, pendingDelete: string | null = null

const visible = computed(() => store.scenes.filter((s) => !removedIds.value.has(s.id)))
const groups = computed(() => {
  const out: Array<{ key: string; label: string; items: Scene[] }> = []
  for (const s of visible.value) {
    let group = out.find((g) => g.key === s.scene_key)
    if (!group) { group = { key: s.scene_key, label: s.scene_label, items: [] }; out.push(group) }
    group.items.push(s)
  }
  return out
})
const selected = computed(() => visible.value.find((s) => s.id === selectedId.value) ?? null)
const charCount = computed(() => rules.value.length)
const overLimit = computed(() => charCount.value > MAX_RULES_CHARS)
const nearLimit = computed(() => charCount.value >= MAX_RULES_CHARS * 0.9)
const dirty = computed(() => selected.value !== null && rules.value !== selected.value.rules)
const canSave = computed(() => dirty.value && !saving.value && !genBusy.value && !overLimit.value)
const missingCount = computed(() => BUILTIN_SCENES.filter((b) =>
  !visible.value.some((s) => s.scene_key === b.scene_key && s.task_type === b.task_type)).length)
const customCount = computed(() => visible.value.filter((s) => !s.is_builtin).length)

function select(s: Scene) {
  selectedId.value = s.id
  rules.value = s.rules
  savedMark.value = false
  saveError.value = ''
}
function restoreLocal(id: string) {
  const next = new Set(removedIds.value); next.delete(id)
  removedIds.value = next
}

// 删除先本地生效 + 5 秒可撤销，窗口关闭才真正发 DELETE；撤销不重建 id / is_builtin。
async function flushDelete() {
  const id = pendingDelete
  pendingDelete = null
  window.clearTimeout(undoTimer)
  if (!id) return
  try {
    await api.deleteScene(id)
    await store.loadScenes(true)
  } catch (e) {
    restoreLocal(id)
    actionError.value = e instanceof Error ? e.message : '删除失败，已保留原数据'
  }
}
function confirmRemove() {
  const target = deleteTarget.value
  if (!target) return
  deleteTarget.value = null
  const id = target.id
  removedIds.value = new Set([...removedIds.value, id])
  if (selectedId.value === id) { selectedId.value = ''; rules.value = '' }
  pendingDelete = id
  undoTimer = window.setTimeout(() => { void flushDelete() }, 5000)
  store.showToast('success', `已删除「${target.task_label}」`, '撤销', () => {
    window.clearTimeout(undoTimer)
    pendingDelete = null
    restoreLocal(id)
    store.showToast('info', '已撤销删除')
  })
}

async function saveRules() {
  if (!canSave.value || !selected.value) return
  saving.value = true
  saveError.value = ''
  savedMark.value = false
  try {
    await api.updateScene(selected.value.id, { rules: rules.value })
    await store.loadScenes(true)
    savedMark.value = true
    store.showToast('success', '组合已保存')
  } catch (e) {
    saveError.value = e instanceof Error ? e.message : '保存失败'
  } finally { saving.value = false }
}

// 生成的规则正文原样写入（不 trim / 不加标题 / 不套模板），dirty 自动置真，由用户检查后保存。
function onRulesGenerated(text: string) {
  rules.value = text
  savedMark.value = false
  saveError.value = ''
  store.showToast('success', '规则已生成，检查后保存')
}

function openCreate() { editing.value = null; formOpen.value = true }
function openEdit(s: Scene) { editing.value = s; formOpen.value = true }
async function onFormSaved() {
  formOpen.value = false
  editing.value = null
  await store.loadScenes(true)
  store.showToast('success', '组合已保存')
}

async function onRestore(mode: 'missing' | 'all') {
  restoring.value = true
  restoreError.value = ''
  try {
    // 契约只有 5 个 /scenes 端点、没有 restore，只能用 DELETE + POST 组合。
    if (mode === 'all') for (const s of visible.value) await api.deleteScene(s.id)
    const present = mode === 'all' ? [] : visible.value
    for (const b of BUILTIN_SCENES) {
      if (present.some((s) => s.scene_key === b.scene_key && s.task_type === b.task_type)) continue
      await api.createScene({ ...b })
    }
    await store.loadScenes(true)
    restoreOpen.value = false
    store.showToast('success', mode === 'all' ? '已重置为内置默认' : '已补回缺失的内置项')
  } catch (e) {
    restoreError.value = e instanceof Error ? e.message : '恢复失败，已保留现有组合'
    await store.loadScenes(true)
  } finally { restoring.value = false }
}

onMounted(() => store.loadScenes())
onUnmounted(() => { if (pendingDelete) void flushDelete() })
</script>

<template>
  <section class="scenes" aria-label="场景与模板">
    <div class="toolbar">
      <span class="field-hint">工作台 / 场景与模板 · {{ visible.length }} 个组合</span>
      <div class="toolbar-actions">
        <button class="btn btn-text" :disabled="restoring" @click="restoreOpen = true">
          <RotateCcw :size="16" aria-hidden="true" />恢复内置默认
        </button>
        <button class="btn btn-primary" @click="openCreate"><Plus :size="20" aria-hidden="true" />新增组合</button>
      </div>
    </div>

    <div v-if="store.fallback" class="banner banner-info" role="status">
      <Info :size="16" aria-hidden="true" />当前使用内置默认规则集
    </div>
    <div v-if="store.scenesError" class="banner banner-error" role="alert">
      <AlertCircle :size="16" aria-hidden="true" />
      <span>更新失败，显示的是上次内容：{{ store.scenesError }}</span>
      <button class="btn btn-sm" :disabled="store.scenesLoading" @click="store.loadScenes(true)"><RefreshCw :size="16" aria-hidden="true" />重试</button>
    </div>
    <div v-if="actionError" class="banner banner-error" role="alert"><AlertCircle :size="16" />{{ actionError }}</div>

    <div v-if="store.scenesLoading && !store.scenesLoaded" class="skeleton-grid" aria-live="polite">
      <div class="list-col"><div v-for="i in 7" :key="i" class="skeleton skeleton-line" /></div>
      <div class="editor-col"><div v-for="i in 4" :key="i" class="skeleton skeleton-line" /></div>
    </div>

    <div v-else-if="visible.length === 0" class="empty-state">
      <Layers :size="24" aria-hidden="true" />
      <div class="empty-title">{{ store.scenesError ? '组合列表加载失败' : '还没有场景组合' }}</div>
      <p class="empty-desc">{{ store.scenesError ? '暂时读取不到组合，请重试；已有数据不会被清空。' : '组合决定增强器用哪套工作规则。可以恢复内置规则集，也可以从零新建。' }}</p>
      <button v-if="store.scenesError" class="btn btn-primary" :disabled="store.scenesLoading" @click="store.loadScenes(true)"><RefreshCw :size="16" aria-hidden="true" />重试</button>
      <button v-else class="btn btn-primary" @click="restoreOpen = true"><RotateCcw :size="16" aria-hidden="true" />恢复内置默认</button>
    </div>

    <div v-else class="detail-grid">
      <div class="list-col" role="list" aria-label="组合列表">
        <div v-for="g in groups" :key="g.key" class="group-block">
          <div class="group-head"><span>{{ g.label }}</span><span class="field-hint mono">{{ g.key }}</span></div>
          <div v-for="s in g.items" :key="s.id" class="combo-row" :class="{ chosen: selectedId === s.id }" role="listitem">
            <button class="combo-main" :aria-current="selectedId === s.id ? 'true' : undefined" @click="select(s)">
              <span class="combo-name truncate">{{ s.task_label }}</span>
              <span class="combo-meta field-hint">{{ s.is_builtin ? '内置' : '自建' }} · {{ s.task_type }} · {{ s.rules.length }} 字</span>
            </button>
            <div class="row-actions">
              <button class="icon-btn" :aria-label="`编辑组合 ${s.task_label}`" @click="openEdit(s)"><Pencil :size="16" /></button>
              <button class="icon-btn" :aria-label="`删除组合 ${s.task_label}`" @click="deleteTarget = s"><Trash2 :size="16" /></button>
            </div>
          </div>
        </div>
      </div>

      <div class="editor-col">
        <div v-if="!selected" class="empty-state editor-empty">
          <Layers :size="24" aria-hidden="true" />
          <div class="empty-title">还没有选中组合</div>
          <p class="empty-desc">从列表里选一个组合，或点「新增组合」。</p>
        </div>
        <template v-else>
          <div class="editor-head">
            <div>
              <div class="editor-title">{{ selected.task_label }}</div>
              <span class="field-hint mono">{{ selected.scene_key }} / {{ selected.task_type }}</span>
            </div>
            <span v-if="savedMark" class="saved"><CheckCircle2 :size="16" aria-hidden="true" />已保存</span>
          </div>
          <GenerateRulesPanel :context="{ scene_key: selected.scene_key, task_type: selected.task_type, scene_label: selected.scene_label, task_label: selected.task_label }"
            @generated="onRulesGenerated" @generating-change="genBusy = $event" />

          <div class="field">
            <label class="field-label" for="rules-editor">增强器工作规则</label>
            <textarea id="rules-editor" v-model="rules" class="textarea rule-editor" spellcheck="false" :class="{ invalid: overLimit }" />
            <span class="field-hint">内容不做格式限制，可自由编辑；留空即回落内置默认规则集。</span>
            <div class="counter-row">
              <span v-if="overLimit" class="field-error"><AlertCircle :size="16" />已超出 {{ charCount - MAX_RULES_CHARS }} 字，请精简</span>
              <span v-else class="field-hint">修改后点保存规则才会落盘</span>
              <span class="counter num" :class="{ warn: nearLimit, over: overLimit }">已输入 {{ charCount }} 字</span>
            </div>
          </div>
          <div v-if="saveError" class="banner banner-error" role="alert"><AlertCircle :size="16" />{{ saveError }}</div>
          <div class="editor-foot">
            <button class="btn btn-sm" @click="openEdit(selected)"><Pencil :size="16" aria-hidden="true" />改名称</button>
            <button class="btn btn-primary" :disabled="!canSave" @click="saveRules">
              <LoaderCircle v-if="saving" :size="16" class="spin" aria-hidden="true" />
              {{ saving ? '保存中…' : '保存规则' }}
            </button>
          </div>
        </template>
      </div>
    </div>

    <SceneForm v-if="formOpen" :scene="editing" :existing="visible" @close="formOpen = false" @saved="onFormSaved" />
    <RestoreDefaultsDialog v-if="restoreOpen" :missing-count="missingCount" :custom-count="customCount"
      :busy="restoring" :error="restoreError" @close="restoreOpen = false" @confirm="onRestore" />

    <Teleport to="body">
      <div v-if="deleteTarget" class="modal-backdrop" @click.self="deleteTarget = null" @keydown.esc="deleteTarget = null">
        <div class="modal modal-sm" role="alertdialog" aria-modal="true" aria-labelledby="delete-scene-title">
          <div class="modal-head"><h2 id="delete-scene-title" class="modal-title">删除组合</h2></div>
          <div class="modal-body">
            <p v-if="deleteTarget.is_builtin">将删除内置组合「{{ deleteTarget.task_label }}」，之后可用「恢复内置默认」补回。</p>
            <p v-else>将删除组合「{{ deleteTarget.task_label }}」和它的规则正文；5 秒内可撤销，之后无法恢复。</p>
            <p class="field-hint">历史记录里的旧场景与任务标识会原样保留，不会因此报错或消失。</p>
          </div>
          <div class="modal-foot">
            <button class="btn" @click="deleteTarget = null">取消</button>
            <button class="btn btn-danger" @click="confirmRemove">确认删除</button>
          </div>
        </div>
      </div>
    </Teleport>
  </section>
</template>

<style scoped>
.toolbar { display: flex; align-items: center; justify-content: space-between; gap: var(--space-md); margin-bottom: var(--space-lg); }
.toolbar-actions { display: flex; align-items: center; gap: var(--space-sm); }
.btn-text { border-color: transparent; background: transparent; color: var(--muted); font-size: var(--fs-small); }
.btn-text:hover { background: var(--raised); color: var(--ink); }
.banner { margin-bottom: var(--space-lg); }
.detail-grid, .skeleton-grid { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 3fr); gap: var(--space-xl); align-items: start; }
.list-col, .editor-col { min-width: 0; }
.editor-col { background: var(--surface); border: 1px solid var(--border); border-radius: var(--rounded-md); padding: var(--space-lg); display: flex; flex-direction: column; gap: var(--space-lg); }
.group-block { border-bottom: 1px solid var(--border); padding-bottom: var(--space-md); margin-bottom: var(--space-md); }
.group-head { display: flex; align-items: baseline; justify-content: space-between; gap: var(--space-sm); padding: var(--space-sm) var(--space-md); font-size: var(--fs-small); font-weight: var(--fw-medium); }
.combo-row { display: flex; align-items: center; gap: var(--space-xs); border-radius: var(--rounded-sm); }
.combo-row.chosen { background: var(--info-bg); color: var(--info-ink); }
.combo-main { flex: 1 1 auto; min-width: 0; min-height: 44px; display: flex; flex-direction: column; align-items: flex-start; justify-content: center; gap: var(--space-xs); padding: var(--space-sm) var(--space-md); border: 0; background: transparent; color: inherit; text-align: left; }
.combo-name { max-width: 100%; font-size: var(--fs-body); }
.combo-meta { font-size: var(--fs-small); }
.row-actions { display: flex; flex: 0 0 auto; }
.editor-head { display: flex; align-items: center; justify-content: space-between; gap: var(--space-md); }
.editor-title { font-size: var(--fs-body); font-weight: var(--fw-medium); }
.saved { display: inline-flex; align-items: center; gap: var(--space-xs); font-size: var(--fs-small); color: var(--success-ink); }
.rule-editor { font-family: var(--font-sans); font-size: var(--fs-body); line-height: var(--lh-body); white-space: pre-wrap; min-height: 280px; }
.counter-row { display: flex; align-items: center; justify-content: space-between; gap: var(--space-md); flex-wrap: wrap; }
.counter { font-size: var(--fs-small); color: var(--muted); }
.counter.warn { color: var(--warning-ink); }
.counter.over { color: var(--danger-ink); }
.editor-foot { display: flex; align-items: center; justify-content: flex-end; gap: var(--space-md); }
.editor-empty { padding: var(--space-section) var(--space-lg); }
.spin { animation: spin 300ms linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@media (max-width: 640px) {
  .detail-grid, .skeleton-grid { grid-template-columns: 1fr; }
  .toolbar { flex-direction: column; align-items: flex-start; }
  .editor-foot { flex-wrap: wrap; }
}
</style>
