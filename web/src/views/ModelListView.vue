<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { AlertCircle, CheckCircle2, Plus, RefreshCw, Server, X } from 'lucide-vue-next'
import { api } from '../api/client'
import { ALL_GROUPS, MAX_MODELS } from '../api/types'
import type { BatchResult, Model, TestResult } from '../api/types'
import { useAppStore } from '../stores/app'
import ModelGroupBar from '../components/ModelGroupBar.vue'
import ModelGroupManager from '../components/ModelGroupManager.vue'
import ModelBulkBar from '../components/ModelBulkBar.vue'
import ModelBatchDialogs from '../components/ModelBatchDialogs.vue'
import ModelRow from '../components/ModelRow.vue'

const store = useAppStore()
const testingId = ref('')
const testResults = ref<Record<string, TestResult>>({})
const deletingId = ref('')
const removing = ref(false)
const deleteError = ref('')
const managerOpen = ref(false)
const highlightId = ref('')
const switchingId = ref('')
const selected = ref<Set<string>>(new Set())
const headCheck = ref<HTMLInputElement | null>(null)
const bulkBusy = ref(false)
const bulkError = ref('')
const dialogMode = ref<'none' | 'delete' | 'group'>('none')
const singleGroup = ref<Model | null>(null)
const bulkNotice = ref<{ kind: 'success' | 'info' | 'error'; text: string } | null>(null)
let focusTimer = 0

const visible = computed(() => store.visibleModels)
const atLimit = computed(() => store.models.length >= MAX_MODELS)
const targetModel = computed(() => store.models.find((m) => m.id === deletingId.value) ?? null)
const busy = computed(() => bulkBusy.value || removing.value || switchingId.value !== '')
const selectedIds = computed(() => [...selected.value].filter((id) => visible.value.some((m) => m.id === id)))
const selectedCount = computed(() => selectedIds.value.length)
const allSelected = computed(() => visible.value.length > 0 && selectedCount.value === visible.value.length)
const someSelected = computed(() => selectedCount.value > 0 && !allSelected.value)
const dialogIds = computed(() => singleGroup.value ? [singleGroup.value.id] : selectedIds.value)
const dialogNames = computed(() => dialogIds.value.map((id) => visible.value.find((m) => m.id === id)?.name ?? id))
const groupLabel = (id: string) => id ? store.groups.find((g) => g.id === id)?.name ?? '已删除分组' : '未分组'

onMounted(() => { store.loadModels(true); store.loadGroups(true) })

// 筛选或刷新后剔除失效勾选，避免「已选 N」指向不可见行。
watch(visible, (rows) => {
  if (!selected.value.size) return
  const alive = new Set(rows.map((m) => m.id))
  const next = new Set([...selected.value].filter((id) => alive.has(id)))
  if (next.size !== selected.value.size) selected.value = next
})
watch([someSelected, allSelected], () => {
  if (headCheck.value) headCheck.value.indeterminate = someSelected.value
})
// 一次性定位：切视图后滚到目标行、聚焦并短暂高亮，随后清空瞬态状态。
watch(() => store.focusModelId, async (id) => {
  if (!id) return
  await nextTick()
  const el = document.querySelector<HTMLElement>(`tr[data-model-id="${id}"]`)
  if (!el) { store.showToast('info', '模型已删除，无法定位'); store.consumeFocus(); return }
  el.scrollIntoView({ block: 'center' }); el.focus()
  highlightId.value = id
  window.clearTimeout(focusTimer)
  focusTimer = window.setTimeout(() => { highlightId.value = ''; store.consumeFocus() }, 2000)
})

function toggleSelect(id: string) {
  if (busy.value) return
  const next = new Set(selected.value)
  if (next.has(id)) next.delete(id); else next.add(id)
  selected.value = next
}
function toggleAll() {
  if (busy.value) return
  selected.value = allSelected.value ? new Set() : new Set(visible.value.map((m) => m.id))
}
function clearSelection() { selected.value = new Set() }

// 批量动作统一走一个入口：确认 → 单次请求 → 刷新 → 结果/失败反馈 → 清选择。
async function runBulk(fn: () => Promise<BatchResult>, verb: string) {
  if (bulkBusy.value) return
  bulkBusy.value = true; bulkError.value = ''; bulkNotice.value = null
  try {
    const r = await fn()
    await store.loadModels(true)
    clearSelection(); dialogMode.value = 'none'; singleGroup.value = null
    if (r.failed.length) {
      const detail = r.failed.slice(0, 3).map((f) => f.reason).join('；')
      bulkNotice.value = { kind: 'info', text: `${verb}成功 ${r.succeeded} 个，失败 ${r.failed.length} 个${detail ? '：' + detail : ''}` }
      store.showToast('info', `${verb}成功 ${r.succeeded} 个，失败 ${r.failed.length} 个`)
    } else {
      bulkNotice.value = { kind: 'success', text: `${verb}成功 ${r.succeeded} 个模型` }
      store.showToast('success', `${verb}成功 ${r.succeeded} 个模型`)
    }
  } catch (e) {
    const msg = e instanceof Error ? e.message : `${verb}失败`
    bulkError.value = msg
    bulkNotice.value = { kind: 'error', text: msg }
    store.showToast('error', msg)
  } finally { bulkBusy.value = false }
}

function bulkStatus(on: boolean) { runBulk(() => api.batchSetModelEnabled(selectedIds.value, on), on ? '启用' : '停用') }
function openDialog(mode: 'delete' | 'group', model: Model | null = null) {
  if (bulkBusy.value) return
  bulkError.value = ''
  singleGroup.value = mode === 'group' ? model : null
  dialogMode.value = mode
}
function confirmDialog(groupId: string) {
  const ids = dialogIds.value
  if (dialogMode.value === 'delete') runBulk(() => api.batchDeleteModels(ids), '删除')
  else if (dialogMode.value === 'group') runBulk(() => api.batchSetModelGroup(ids, groupId), '归类')
}

async function toggleEnabled(m: Model) {
  if (busy.value) return
  switchingId.value = m.id
  try {
    await api.updateModel(m.id, { enabled: !m.enabled })
    await store.loadModels(true)
    store.showToast('success', `已${m.enabled ? '停用' : '启用'}「${m.name}」`)
  } catch (e) { store.showToast('error', e instanceof Error ? e.message : '状态切换失败') }
  finally { switchingId.value = '' }
}
async function testRow(m: Model) {
  testingId.value = m.id
  testResults.value = { ...testResults.value, [m.id]: { ok: false, message: '正在测试…' } }
  try { testResults.value = { ...testResults.value, [m.id]: await api.testModel({ model_id: m.id }) } }
  catch (e) {
    testResults.value = { ...testResults.value, [m.id]: { ok: false, message: e instanceof Error ? e.message : '测试失败' } }
  } finally { testingId.value = '' }
}
async function remove() {
  if (!deletingId.value) return
  removing.value = true; deleteError.value = ''
  try {
    await api.deleteModel(deletingId.value)
    const next = new Set(selected.value); next.delete(deletingId.value); selected.value = next
    deletingId.value = ''
    await store.loadModels(true)
    store.showToast('success', '模型已删除')
  } catch (e) { deleteError.value = e instanceof Error ? e.message : '删除失败，已保留原数据' }
  finally { removing.value = false }
}
</script>

<template>
  <section class="panel" aria-label="模型管理">
    <div class="panel-head">
      <div class="head-text">
        <div class="panel-title">模型管理 <span class="muted">· {{ store.models.length }} / {{ MAX_MODELS }}</span></div>
        <p class="head-desc">配置、分组与启停模型；停用的模型不会出现在工作台与生成面板的选择列表。</p>
      </div>
      <button class="btn btn-primary" :disabled="atLimit" @click="store.openModelForm()"><Plus :size="20" aria-hidden="true" />添加模型</button>
    </div>

    <div class="panel-body">
      <ModelGroupBar :groups="store.groups" :active="store.activeGroupId" :counts="store.groupCounts" @change="store.setActiveGroup" @manage="managerOpen = true" />
      <ModelBulkBar :count="selectedCount" :total="visible.length" :all-selected="allSelected" :busy="bulkBusy"
        @select-all="toggleAll" @clear="clearSelection" @enable="bulkStatus(true)" @disable="bulkStatus(false)"
        @group="openDialog('group')" @delete="openDialog('delete')" />

      <div v-if="bulkNotice" class="banner bulk-notice" :class="`notice-${bulkNotice.kind}`" role="status">
        <CheckCircle2 v-if="bulkNotice.kind === 'success'" :size="16" aria-hidden="true" />
        <AlertCircle v-else :size="16" aria-hidden="true" />
        <span>{{ bulkNotice.text }}</span>
        <button class="icon-btn icon-btn-sm notice-close" aria-label="关闭反馈" @click="bulkNotice = null"><X :size="16" /></button>
      </div>
      <div v-if="store.groupsError" class="banner banner-error" role="alert"><AlertCircle :size="16" /><span>分组加载失败：{{ store.groupsError }}</span><button class="btn btn-sm" @click="store.loadGroups(true)"><RefreshCw :size="16" />刷新</button></div>
      <div v-if="atLimit" class="banner banner-warn"><AlertCircle :size="16" />已达到 {{ MAX_MODELS }} 个模型上限，删除一个后可继续添加</div>
      <div v-if="store.modelsError" class="banner banner-error" role="alert"><AlertCircle :size="16" /><span>更新失败，显示上次内容：{{ store.modelsError }}</span><button class="btn btn-sm" @click="store.loadModels(true)"><RefreshCw :size="16" />刷新</button></div>
      <div v-if="store.modelsLoading" class="skeleton-wrap" aria-live="polite"><div v-for="i in 5" :key="i" class="skeleton skeleton-line" /></div>

      <div v-else-if="store.models.length === 0" class="empty-state">
        <div class="empty-icon"><Server :size="28" aria-hidden="true" /></div>
        <div class="empty-title">还没有配置模型</div>
        <p class="empty-desc">填接口地址与 API Key，测试连接通过即可在增强工作台使用；也可一次勾选多个上游模型批量导入。</p>
        <button class="btn btn-primary" :disabled="atLimit" @click="store.openModelForm()"><Plus :size="20" />添加模型</button>
      </div>
      <div v-else-if="visible.length === 0" class="empty-state">
        <div class="empty-icon"><Server :size="28" aria-hidden="true" /></div>
        <div class="empty-title">该分组暂无模型</div>
        <p class="empty-desc">切换筛选，或把其他分组的模型批量归入这里。</p>
        <button class="btn" @click="store.setActiveGroup(ALL_GROUPS)">查看全部模型</button>
      </div>

      <div v-else class="table-wrap">
        <table class="table model-table">
          <thead><tr>
            <th class="check-cell"><input ref="headCheck" type="checkbox" class="row-check" :checked="allSelected" :disabled="bulkBusy || visible.length === 0" aria-label="全选当前列表" @change="toggleAll" /></th>
            <th>模型</th><th>状态</th><th>分组</th><th>接口与密钥</th><th>超时</th><th>连接</th><th>操作</th>
          </tr></thead>
          <tbody>
            <ModelRow v-for="m in visible" :key="m.id" :model="m" :group-label="groupLabel(m.group_id)"
              :selected="selected.has(m.id)" :focused="highlightId === m.id" :busy="busy"
              :testing="testingId === m.id" :switching="switchingId === m.id" :test-result="testResults[m.id]"
              @select="toggleSelect(m.id)" @toggle-enabled="toggleEnabled(m)" @test="testRow(m)"
              @edit="store.openModelForm(m)" @group="openDialog('group', m)" @delete="deletingId = m.id" />
          </tbody>
        </table>
      </div>
    </div>
  </section>

  <Teleport to="body">
    <div v-if="deletingId" class="modal-backdrop" @click.self="deletingId = ''" @keydown.esc="deletingId = ''">
      <div class="modal modal-sm" role="alertdialog" aria-modal="true" aria-labelledby="delete-model-title">
        <div class="modal-head"><h2 id="delete-model-title" class="modal-title">删除模型</h2></div>
        <div class="modal-body">
          <p class="field-hint">将删除模型「{{ targetModel?.name }}」，使用它的历史记录仍保留，且删除不可恢复。</p>
          <div v-if="deleteError" class="banner banner-error" role="alert"><AlertCircle :size="16" />{{ deleteError }}</div>
        </div>
        <div class="modal-foot"><button class="btn" @click="deletingId = ''">取消</button><button class="btn btn-danger" :disabled="removing" @click="remove">确认删除</button></div>
      </div>
    </div>
  </Teleport>

  <ModelBatchDialogs :mode="dialogMode" :count="dialogIds.length" :names="dialogNames" :groups="store.groups"
    :busy="bulkBusy" :error="bulkError" @close="dialogMode = 'none'; singleGroup = null" @confirm="confirmDialog" />
  <ModelGroupManager v-if="managerOpen" :groups="store.groups" :counts="store.groupCounts" @close="managerOpen = false" />
</template>

<style scoped>
.head-text { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.head-desc { font-size: var(--fs-small); color: var(--muted); }
.banner { margin-bottom: var(--space-md); }
.bulk-notice { align-items: center; }
.notice-success { background: var(--success-bg); color: var(--success-ink); }
.notice-info { background: var(--info-bg); color: var(--info-ink); }
.notice-error { background: var(--danger-bg); color: var(--danger-ink); }
.notice-close { margin-left: auto; color: inherit; }
.skeleton-wrap { padding: var(--space-md) 0; }
.empty-icon { display: grid; place-items: center; width: 56px; height: 56px; border-radius: var(--rounded-md); background: var(--info-bg); color: var(--info-ink); }
.empty-state .empty-title { font-size: var(--fs-lead); line-height: var(--lh-title); }
.empty-state .empty-desc { line-height: var(--lh-caption); }
.model-table th, .model-table :deep(td) { padding: var(--space-md) var(--space-lg); }
.model-table :deep(td) { vertical-align: middle; }
.check-cell { width: 36px; }
.row-check { width: 16px; height: 16px; accent-color: var(--accent); cursor: pointer; }
.table tbody tr.selected { background: var(--info-bg); }
.table tbody tr.selected:hover { background: var(--info-bg); }
.table tbody tr.focused { outline: 2px solid var(--accent); outline-offset: -2px; }
@media (max-width: 640px) {
  .table thead { display: none; }
  .table, .table tbody, .table :deep(tr), .table :deep(td) { display: block; width: 100%; }
  .table :deep(tr) { border-bottom: 1px solid var(--border); padding: var(--space-md); }
  .table :deep(td) { border: 0; padding: var(--space-xs) 0; display: flex; align-items: center; justify-content: space-between; gap: var(--space-md); }
  .table :deep(td)::before { content: attr(data-label); color: var(--muted); flex: 0 0 auto; }
  .table :deep(.row-actions) { justify-content: flex-end; }
  .table :deep(.endpoint), .table :deep(.model-sub), .table :deep(.group-tag) { max-width: 55%; }
}
</style>
