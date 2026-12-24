<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { AlertCircle, CheckCircle2, ListChecks, LoaderCircle, RefreshCw, Trash2, X } from 'lucide-vue-next'
import { api, ApiError } from '../api/client'
import { DEFAULT_TIMEOUT_MS, type ImportResult, type Model, type ModelWrite, type Protocol, type TestResult } from '../api/types'
import { useModelCatalog } from '../composables/useModelCatalog'
import { useAppStore } from '../stores/app'
import ModelAdvancedSection from './ModelAdvancedSection.vue'
import ModelGroupField from './ModelGroupField.vue'
import ModelCatalogPanel from './ModelCatalogPanel.vue'
import ModelDeleteConfirm from './ModelDeleteConfirm.vue'
const props = defineProps<{ model: Model | null }>()
const emit = defineEmits<{ close: []; saved: []; imported: [result: ImportResult] }>()
const DRAFT_KEY = 'prompt-enhancer:model-draft'
const store = useAppStore()
const freshCapabilities = () => ({ tools: false, images: false, multimodal: false, thinking: false, custom_protocol: false, responses_api: false })
const form = reactive({
  name: '', group_id: '', protocol: 'openai_compatible' as Protocol, base_url: '', api_key: '',
  model_name: '', timeout_ms: DEFAULT_TIMEOUT_MS,
  capabilities: freshCapabilities(),
  custom_headers: [] as Array<{ key: string; value: string }>,
  max_input_tokens: 0, max_output_tokens: 0,
})
const touched = reactive({ name: false, base_url: false, api_key: false, model_name: false })
const testState = ref<'idle' | 'running' | 'success' | 'error'>('idle'); const testResult = ref<TestResult | null>(null)
const saving = ref(false); const saveError = ref(''); const confirmDelete = ref(false)
const protocolRef = ref<HTMLSelectElement | null>(null); const modalRef = ref<HTMLElement | null>(null)
let previousFocus: HTMLElement | null = null
const fieldErrors = reactive({ name: '', base_url: '', api_key: '', model_name: '', timeout_ms: '' })
// 上游模型目录按需拉取，非常驻 UI：新增态 import（内联配置→多选→批量创建）；编辑态 pick（单选回填）。
const catalog = useModelCatalog(); const catalogOpen = ref(false)
// catalogMode 拉取后确定：新增态走内联接口 import；编辑态走已存配置 pick。
const catalogMode = ref<'import' | 'pick' | null>(null)
const checked = ref<Set<string>>(new Set())
const importResult = ref<ImportResult | null>(null)
const catalogOptions = computed(() => catalog.status.value !== 'ready' ? []
  : catalog.models.value.map((m) => ({
    value: m.id, label: m.display_name ? `${m.display_name}（${m.id}）` : m.id,
  })))
const checkedCount = computed(() => checked.value.size)
/** 勾选是纯本地选择态；只有新增态的勾选才把「保存」变成「保存并导入」。 */
const importMode = computed(() => !props.model && checkedCount.value > 0)
const setChecked = (ids: string[]) => { checked.value = new Set(ids) }
function toggleChecked(id: string) {
  const next = new Set(checked.value)
  if (next.has(id)) next.delete(id); else next.add(id)
  checked.value = next
}
// 内联拉取：用表单当前值（含刚录入的新 Key），不依赖已落盘密文。
async function loadInline() {
  try {
    catalog.imported(await api.listInlineModels({
      protocol: form.protocol, base_url: form.base_url.trim(), api_key: form.api_key,
      custom_headers: headerObj(),
    }))
  } catch (e) {
    catalog.fail(e instanceof Error ? e.message : '获取模型列表失败')
  }
}

async function fetchCatalog() {
  Object.assign(touched, { base_url: true, api_key: true }); validate()
  if (fieldErrors.base_url || (!props.model && fieldErrors.api_key)) return
  saveError.value = ''; importResult.value = null; checked.value = new Set(); catalogOpen.value = true
  catalogMode.value = props.model ? 'pick' : 'import'
  // 编辑态填了新 Key 就走内联：绕开「密钥需重新录入 / 上游鉴权失败」的旧密文，改完即可重试。
  if (props.model && !form.api_key.trim()) { await catalog.load(props.model, true); return }
  await loadInline()
}

function onCatalogPick(value: string) {
  form.model_name = value; catalogOpen.value = false; touched.model_name = true; validate()
}

function onCatalogLocate(id: string) {
  store.closeModelForm()
  store.gotoModel(id)
}

const headerObj = () => {
  const obj: Record<string, string> = {}
  for (const h of form.custom_headers) if (h.key.trim()) obj[h.key.trim()] = h.value
  return obj
}
// 内联请求公共体：测试连接与批量导入共用（capabilities 会切换 /responses 分支）。
const inlinePayload = () => ({
  protocol: form.protocol, base_url: form.base_url.trim(), api_key: form.api_key,
  model_name: form.model_name.trim(), custom_headers: headerObj(), timeout_ms: form.timeout_ms,
  capabilities: { ...form.capabilities },
})

function validate() {
  fieldErrors.name = !form.name.trim() ? '请填写显示名称' : form.name.trim().length > 50 ? '显示名称不超过 50 字' : ''
  fieldErrors.base_url = !form.base_url.trim() ? '请填写接口地址' : !/^https?:\/\//i.test(form.base_url.trim()) ? '接口地址须以 http:// 或 https:// 开头' : ''
  // 导入模式下模型名来自勾选清单，不要求手输；其余高级项照常全量校验。
  fieldErrors.model_name = importMode.value ? '' : !form.model_name.trim() ? '请填写模型名称' : form.model_name.trim().length > 128 ? '模型名称不超过 128 字' : ''
  fieldErrors.api_key = !props.model && !form.api_key.trim() ? '请填写 API Key' : ''
  fieldErrors.timeout_ms = form.timeout_ms < 1000 || form.timeout_ms > 120000 ? '超时须在 1000–120000 毫秒之间' : ''
  return !Object.values(fieldErrors).some(Boolean)
}

// 首次失焦才报错；一旦有字段被触碰，改为输入即校验（错误紧贴字段）。
watch(form, () => { if (Object.values(touched).some(Boolean)) validate() }, { deep: true })

async function testConnection() {
  Object.assign(touched, { base_url: true, model_name: true, api_key: true })
  validate()
  if (fieldErrors.base_url || fieldErrors.model_name || (!props.model && fieldErrors.api_key)) return
  testState.value = 'running'
  testResult.value = null
  // capabilities 会切换 /responses 分支，内联测试必须带上才准。
  const payload = props.model && !form.api_key.trim() ? { model_id: props.model.id } : inlinePayload()
  try {
    const result = await api.testModel(payload)
    testResult.value = result
    testState.value = result.ok ? 'success' : 'error'
  } catch (e) {
    testState.value = 'error'
    testResult.value = { ok: false, message: e instanceof Error ? e.message : '连接失败' }
  }
}
async function save() {
  Object.assign(touched, { name: true, base_url: true, api_key: true, model_name: true })
  if (!validate()) return
  saving.value = true
  saveError.value = ''
  // 两档 token 仅作存储，服务端不会写进 Provider 请求参数（D3）。
  const body: ModelWrite = { ...inlinePayload(), name: form.name.trim(), group_id: form.group_id,
    max_input_tokens: form.max_input_tokens, max_output_tokens: form.max_output_tokens }
  if (form.api_key.trim()) body.api_key = form.api_key.trim()
  try {
    if (importMode.value) {
      // 一次保存只发一次导入请求；部分成功保留弹窗展示明细，勾选收敛到未成功项。
      const result = await api.importModels({ base: { ...body, model_name: '' }, model_names: [...checked.value] })
      importResult.value = result
      const ok = new Set(result.created.map((m) => m.model_name))
      checked.value = new Set([...checked.value].filter((id) => !ok.has(id)))
      localStorage.removeItem(DRAFT_KEY)
      emit('imported', result)
      return
    }
    if (props.model) await api.updateModel(props.model.id, body)
    else await api.createModel(body)
    localStorage.removeItem(DRAFT_KEY)
    emit('saved')
  } catch (e) {
    saveError.value = e instanceof Error ? e.message : '保存失败'
    // 断网本地暂存；联网后由用户手动重试，避免重复创建同名模型。
    if (e instanceof ApiError && e.status === 0) { localStorage.setItem(DRAFT_KEY, JSON.stringify(form)); saveError.value += '，已保存草稿，联网后可手动重试' }
  } finally { saving.value = false }
}

async function remove() {
  if (!props.model) return
  saving.value = true
  try {
    await api.deleteModel(props.model.id); confirmDelete.value = false; emit('saved')
  } catch (e) {
    saveError.value = e instanceof Error ? e.message : '删除失败'
  } finally { saving.value = false }
}
function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') { if (confirmDelete.value) confirmDelete.value = false; else emit('close'); return }
  if (e.key !== 'Tab' || !modalRef.value) return
  const nodes = modalRef.value.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), summary')
  if (!nodes.length) return
  const first = nodes[0], last = nodes[nodes.length - 1]
  if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus() }
  else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus() }
}

function hydrateFromModel() {
  const m = props.model!
  Object.assign(form, {
    name: m.name, group_id: m.group_id || '', protocol: m.protocol, base_url: m.base_url, model_name: m.model_name,
    timeout_ms: m.timeout_ms, capabilities: { ...freshCapabilities(), ...m.capabilities },
    custom_headers: Object.entries(m.custom_headers || {}).map(([key, value]) => ({ key, value })),
    max_input_tokens: m.max_input_tokens ?? 0, max_output_tokens: m.max_output_tokens ?? 0,
  })
}
function hydrateFromDraft() {
  const raw = localStorage.getItem(DRAFT_KEY)
  if (!raw) return
  try {
    const draft = JSON.parse(raw) as Record<string, unknown>
    for (const key of ['name', 'group_id', 'protocol', 'base_url', 'api_key', 'model_name', 'timeout_ms', 'max_input_tokens', 'max_output_tokens'] as const) {
      const value = draft[key]
      if (typeof value === typeof form[key]) (form as unknown as Record<string, unknown>)[key] = value
    }
    if (Array.isArray(draft.custom_headers)) form.custom_headers = draft.custom_headers as typeof form.custom_headers
    if (draft.capabilities && typeof draft.capabilities === 'object') Object.assign(form.capabilities, draft.capabilities)
  } catch { localStorage.removeItem(DRAFT_KEY) }
}

onMounted(async () => {
  previousFocus = document.activeElement as HTMLElement
  if (props.model) hydrateFromModel(); else hydrateFromDraft()
  store.loadGroups()
  await nextTick(); protocolRef.value?.focus()
})
onUnmounted(() => previousFocus?.focus())
</script>

<template>
  <Teleport to="body">
    <div class="modal-backdrop" @click.self="emit('close')" @keydown="onKeydown">
      <div ref="modalRef" class="modal" role="dialog" aria-modal="true" aria-labelledby="model-form-title" tabindex="-1">
        <div class="modal-head">
          <h2 id="model-form-title" class="modal-title">{{ props.model ? '编辑模型' : '添加模型' }}</h2>
          <button class="icon-btn" aria-label="关闭弹窗" @click="emit('close')"><X :size="20" /></button>
        </div>

        <form class="modal-body" @submit.prevent="save">
          <div v-if="saveError" class="banner banner-error" role="alert"><AlertCircle :size="16" />{{ saveError }}</div>
          <div v-if="importResult" class="banner banner-warn" role="status">
            <AlertCircle :size="16" />已导入 {{ importResult.created.length }} 个，失败 {{ importResult.failed.length }} 个<span v-if="importResult.failed.length">：{{ importResult.failed[0].model_name }} 等</span>
          </div>

          <div class="field">
            <label class="field-label" for="protocol">① 供应商协议</label>
            <select id="protocol" ref="protocolRef" v-model="form.protocol" class="select">
              <option value="openai_compatible">OpenAI 兼容协议</option><option value="anthropic">Anthropic 原生协议</option>
            </select>
          </div>
          <div class="field">
            <label class="field-label" for="base-url">② 接口地址</label>
            <input id="base-url" v-model="form.base_url" class="input" :class="{ invalid: touched.base_url && fieldErrors.base_url }" placeholder="https://api.deepseek.com/v1" :aria-invalid="Boolean(touched.base_url && fieldErrors.base_url)" @blur="touched.base_url = true; validate()" />
            <span v-if="touched.base_url && fieldErrors.base_url" class="field-error"><AlertCircle :size="16" />{{ fieldErrors.base_url }}</span>
            <span v-if="form.protocol === 'openai_compatible'" class="field-hint">OpenAI 兼容地址填到 <code>/v1</code> 为止（如 <code>http://127.0.0.1:11434/v1</code>，Ollama），不要填 <code>/chat/completions</code>；跨机访问需把 Ollama 的 <code>OLLAMA_HOST</code> 设为 <code>0.0.0.0</code>。</span>
          </div>
          <div class="field">
            <label class="field-label" for="api-key">③ API Key</label>
            <div class="key-row">
              <input id="api-key" v-model="form.api_key" type="password" autocomplete="off" class="input" :class="{ invalid: touched.api_key && fieldErrors.api_key }" :placeholder="props.model ? '留空表示保持原密钥' : 'sk-...'" @blur="touched.api_key = true; validate()" />
              <button type="button" class="btn" :disabled="testState === 'running'" @click="testConnection">
                <LoaderCircle v-if="testState === 'running'" :size="16" class="spin" />{{ testState === 'running' ? '连接中…' : '测试连接' }}
              </button>
            </div>
            <span v-if="touched.api_key && fieldErrors.api_key" class="field-error"><AlertCircle :size="16" />{{ fieldErrors.api_key }}</span>
            <div v-if="testState === 'success'" class="test-ok"><CheckCircle2 :size="16" />连接成功{{ testResult?.latency_ms ? ` · ${testResult.latency_ms} ms` : '' }}</div>
            <div v-else-if="testState === 'error'" class="field-error" role="alert"><AlertCircle :size="16" />连接失败：{{ testResult?.message || '请检查地址与 Key' }}</div>
          </div>

          <div class="field-row">
            <div class="field catalog-field">
              <label class="field-label" for="model-name">④ 模型名称</label>
              <!-- 手输为主 + 「获取模型列表」辅助：点按钮才拉目录展开下拉；新增可多选批量导入，编辑单选回填。 -->
              <div class="name-row">
                <div class="name-input-wrap">
                  <input id="model-name" v-model="form.model_name" class="input" :class="{ invalid: touched.model_name && fieldErrors.model_name }" placeholder="输入模型参数值，例如 gpt-4o 或 openai/gpt-4o" :aria-invalid="Boolean(touched.model_name && fieldErrors.model_name)" @blur="touched.model_name = true; validate()" />
                  <ModelCatalogPanel
                    v-if="catalogOpen && catalogMode"
                    :mode="catalogMode" :catalog="catalog" :options="catalogOptions" :base-url="form.base_url"
                    :checked-ids="checked" :checked-count="checkedCount"
                    @pick="onCatalogPick" @toggle="toggleChecked" @set-checked="setChecked" @locate="onCatalogLocate"
                  />
                </div>
                <button type="button" class="btn" :disabled="catalog.status.value === 'loading'" :aria-expanded="catalogOpen" @click="fetchCatalog">
                  <LoaderCircle v-if="catalog.status.value === 'loading'" :size="16" class="spin" />
                  <RefreshCw v-else-if="catalogOpen" :size="16" aria-hidden="true" />
                  <ListChecks v-else :size="16" aria-hidden="true" />
                  {{ catalog.status.value === 'loading' ? '获取中…' : catalogOpen ? '刷新列表' : '获取模型列表' }}
                </button>
              </div>
              <span v-if="touched.model_name && fieldErrors.model_name" class="field-error"><AlertCircle :size="16" />{{ fieldErrors.model_name }}</span>
              <span v-else class="field-hint">手输模型 ID，或点「获取模型列表」勾选待导入 / 单选回填。</span>
            </div>
            <div class="field">
              <label class="field-label" for="display-name">⑤ 显示名称</label>
              <input id="display-name" v-model="form.name" class="input" :class="{ invalid: touched.name && fieldErrors.name }" placeholder="我的 DeepSeek" @blur="touched.name = true; validate()" />
              <span v-if="touched.name && fieldErrors.name" class="field-error"><AlertCircle :size="16" />{{ fieldErrors.name }}</span>
            </div>
          </div>

          <ModelGroupField v-model="form.group_id" :groups="store.groups" :import-count="importMode ? checkedCount : 0" />

          <ModelAdvancedSection v-model:capabilities="form.capabilities" v-model:custom-headers="form.custom_headers"
            v-model:max-input-tokens="form.max_input_tokens" v-model:max-output-tokens="form.max_output_tokens" />

          <div class="modal-foot">
            <button v-if="props.model" type="button" class="btn btn-danger" @click="confirmDelete = true"><Trash2 :size="16" />删除模型</button>
            <button type="button" class="btn" @click="emit('close')">取消</button>
            <button type="submit" class="btn btn-primary" :disabled="saving"><LoaderCircle v-if="saving" :size="16" class="spin" />{{ saving ? '保存中…' : importMode ? `保存并导入 ${checkedCount} 个模型` : '保存模型' }}</button>
          </div>
        </form>
      </div>
    </div>

    <ModelDeleteConfirm v-if="confirmDelete" :name="props.model?.name" :busy="saving" @close="confirmDelete = false" @confirm="remove" />
</Teleport>
</template>

<style scoped>
.key-row { display: flex; align-items: center; gap: var(--space-md); } .key-row .btn { flex: 0 0 auto; }
.name-row { display: flex; align-items: flex-start; gap: var(--space-md); } .name-input-wrap { position: relative; flex: 1 1 auto; min-width: 0; } .name-row .btn { flex: 0 0 auto; white-space: nowrap; }
.field-hint code { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 0.92em; }
.test-ok { display: flex; align-items: center; gap: var(--space-xs); font-size: var(--fs-small); color: var(--success-ink); } .spin { animation: spin 300ms linear infinite; } @keyframes spin { to { transform: rotate(360deg); } }
@media (max-width: 640px) { .key-row { flex-wrap: wrap; } .name-row { flex-wrap: wrap; } .name-row .btn { width: 100%; } }
</style>