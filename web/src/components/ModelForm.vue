<script setup lang="ts">
import { nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { AlertCircle, CheckCircle2, LoaderCircle, Trash2, X } from 'lucide-vue-next'
import { api, ApiError } from '../api/client'
import { DEFAULT_TIMEOUT_MS, INPUT_TOKEN_TIERS, OUTPUT_TOKEN_TIERS, SERVER_MAX_TOKENS } from '../api/types'
import type { Model, ModelWrite, Protocol, TestResult } from '../api/types'
import TierSegmentedControl from './TierSegmentedControl.vue'
import InfoTooltip from './InfoTooltip.vue'
import CustomHeaders from './CustomHeaders.vue'

const props = defineProps<{ model: Model | null }>()
const emit = defineEmits<{ close: []; saved: [] }>()
const DRAFT_KEY = 'prompt-enhancer:model-draft'
// 逐字取自 SPEC §15.2 / 派单；DESIGN §22.4 的短文案未采用，见交付说明。
const RESPONSES_TIP = '启用后使用 OpenAI Responses API 请求格式（instructions / input / max_output_tokens）。各兼容实现差异未公开，需实测；本项沿用 v1 语义，会切换请求分支。'

const freshCapabilities = () => ({ tools: false, images: false, multimodal: false, thinking: false, custom_protocol: false, responses_api: false })
const form = reactive({
  name: '', protocol: 'openai_compatible' as Protocol, base_url: '', api_key: '',
  model_name: '', timeout_ms: DEFAULT_TIMEOUT_MS,
  capabilities: freshCapabilities(),
  custom_headers: [] as Array<{ key: string; value: string }>,
  max_input_tokens: 0, max_output_tokens: 0,
})
const touched = reactive({ name: false, base_url: false, api_key: false, model_name: false })
const testState = ref<'idle' | 'running' | 'success' | 'error'>('idle')
const testResult = ref<TestResult | null>(null)
const saving = ref(false)
const saveError = ref('')
const confirmDelete = ref(false)
const protocolRef = ref<HTMLSelectElement | null>(null)
const modalRef = ref<HTMLElement | null>(null)
let previousFocus: HTMLElement | null = null

const fieldErrors = reactive({ name: '', base_url: '', api_key: '', model_name: '', timeout_ms: '' })
const headerObj = () => {
  const obj: Record<string, string> = {}
  for (const h of form.custom_headers) if (h.key.trim()) obj[h.key.trim()] = h.value
  return obj
}

function validate() {
  fieldErrors.name = !form.name.trim() ? '请填写显示名称' : form.name.trim().length > 50 ? '显示名称不超过 50 字' : ''
  fieldErrors.base_url = !form.base_url.trim() ? '请填写接口地址' : !/^https?:\/\//i.test(form.base_url.trim()) ? '接口地址须以 http:// 或 https:// 开头' : ''
  fieldErrors.model_name = !form.model_name.trim() ? '请填写模型名称' : form.model_name.trim().length > 128 ? '模型名称不超过 128 字' : ''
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
  const payload = props.model && !form.api_key.trim() ? { model_id: props.model.id } : {
    protocol: form.protocol, base_url: form.base_url.trim(), api_key: form.api_key,
    model_name: form.model_name.trim(), custom_headers: headerObj(), timeout_ms: form.timeout_ms,
    capabilities: { ...form.capabilities },
  }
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
  const body: ModelWrite = {
    name: form.name.trim(), protocol: form.protocol, base_url: form.base_url.trim(),
    model_name: form.model_name.trim(), capabilities: { ...form.capabilities },
    custom_headers: headerObj(), timeout_ms: form.timeout_ms,
    max_input_tokens: form.max_input_tokens, max_output_tokens: form.max_output_tokens,
  }
  if (form.api_key.trim()) body.api_key = form.api_key.trim()
  try {
    if (props.model) await api.updateModel(props.model.id, body)
    else await api.createModel(body)
    localStorage.removeItem(DRAFT_KEY)
    emit('saved')
  } catch (e) {
    saveError.value = e instanceof Error ? e.message : '保存失败'
    // 断网本地暂存；联网后由用户手动重试，避免重复创建同名模型。
    if (e instanceof ApiError && e.status === 0) {
      localStorage.setItem(DRAFT_KEY, JSON.stringify(form))
      saveError.value += '，已保存草稿，联网后可手动重试'
    }
  } finally { saving.value = false }
}

async function remove() {
  if (!props.model) return
  saving.value = true
  try {
    await api.deleteModel(props.model.id)
    confirmDelete.value = false
    emit('saved')
  } catch (e) {
    saveError.value = e instanceof Error ? e.message : '删除失败'
  } finally { saving.value = false }
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') {
    if (confirmDelete.value) confirmDelete.value = false
    else emit('close')
    return
  }
  if (e.key !== 'Tab' || !modalRef.value) return
  const nodes = modalRef.value.querySelectorAll<HTMLElement>(
    'button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), summary',
  )
  if (!nodes.length) return
  const first = nodes[0], last = nodes[nodes.length - 1]
  if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus() }
  else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus() }
}

onMounted(async () => {
  previousFocus = document.activeElement as HTMLElement
  if (props.model) {
    Object.assign(form, {
      name: props.model.name, protocol: props.model.protocol, base_url: props.model.base_url,
      model_name: props.model.model_name, timeout_ms: props.model.timeout_ms,
      capabilities: { ...freshCapabilities(), ...props.model.capabilities },
      custom_headers: Object.entries(props.model.custom_headers || {}).map(([key, value]) => ({ key, value })),
      max_input_tokens: props.model.max_input_tokens ?? 0,
      max_output_tokens: props.model.max_output_tokens ?? 0,
    })
  } else {
    const raw = localStorage.getItem(DRAFT_KEY)
    if (raw) {
      try {
        const draft = JSON.parse(raw) as Record<string, unknown>
        for (const key of ['name', 'protocol', 'base_url', 'api_key', 'model_name', 'timeout_ms', 'max_input_tokens', 'max_output_tokens'] as const) {
          const value = draft[key]
          if (typeof value === typeof form[key]) (form as unknown as Record<string, unknown>)[key] = value
        }
        if (Array.isArray(draft.custom_headers)) form.custom_headers = draft.custom_headers as typeof form.custom_headers
        if (draft.capabilities && typeof draft.capabilities === 'object') Object.assign(form.capabilities, draft.capabilities)
      } catch { localStorage.removeItem(DRAFT_KEY) }
    }
  }
  await nextTick()
  protocolRef.value?.focus()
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
            <span v-if="form.protocol === 'openai_compatible'" class="field-hint">OpenAI 兼容地址填到 <code>/v1</code> 为止，例如 <code>http://127.0.0.1:11434/v1</code>（Ollama）。不要填 <code>/chat/completions</code>；跨机访问需把 Ollama 的 <code>OLLAMA_HOST</code> 设为 <code>0.0.0.0</code>。</span>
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
            <div class="field">
              <label class="field-label" for="model-name">④ 模型名称</label>
              <input id="model-name" v-model="form.model_name" class="input" :class="{ invalid: touched.model_name && fieldErrors.model_name }" placeholder="输入模型参数值，例如 gpt-4o 或 openai/gpt-4o" @blur="touched.model_name = true; validate()" />
              <span v-if="touched.model_name && fieldErrors.model_name" class="field-error"><AlertCircle :size="16" />{{ fieldErrors.model_name }}</span>
              <span class="field-hint">填服务商文档里的模型 ID，保存后可在模型管理里改。</span>
            </div>
            <div class="field">
              <label class="field-label" for="display-name">⑤ 显示名称</label>
              <input id="display-name" v-model="form.name" class="input" :class="{ invalid: touched.name && fieldErrors.name }" placeholder="我的 DeepSeek" @blur="touched.name = true; validate()" />
              <span v-if="touched.name && fieldErrors.name" class="field-error"><AlertCircle :size="16" />{{ fieldErrors.name }}</span>
            </div>
          </div>

          <details class="advanced">
            <summary>高级配置</summary>
            <div class="advanced-body">
              <div class="field">
                <label class="field-label" for="timeout">请求超时（毫秒）</label>
                <input id="timeout" v-model.number="form.timeout_ms" type="number" min="1000" max="120000" class="input" />
                <span v-if="fieldErrors.timeout_ms" class="field-error"><AlertCircle :size="16" />{{ fieldErrors.timeout_ms }}</span>
              </div>

              <!-- 分组依据：会不会改变实际调用（DESIGN §22.1）。 -->
              <fieldset class="group">
                <legend class="group-title">能力标记</legend>
                <p class="group-helper">以下选项仅作能力标记，不影响实际请求</p>
                <div class="cap-row">
                  <label><input v-model="form.capabilities.tools" type="checkbox" />工具调用</label>
                  <label><input v-model="form.capabilities.images" type="checkbox" />图片输入</label>
                  <label><input v-model="form.capabilities.thinking" type="checkbox" />思考模式</label>
                  <label><input v-model="form.capabilities.custom_protocol" type="checkbox" />自定义协议</label>
                </div>
                <TierSegmentedControl label="输入档位" :tiers="INPUT_TOKEN_TIERS" v-model="form.max_input_tokens" />
                <TierSegmentedControl label="输出档位" :tiers="OUTPUT_TOKEN_TIERS" v-model="form.max_output_tokens" />
                <p class="field-hint">最大输出 {{ SERVER_MAX_TOKENS }} tokens 由增强模板固定；两档位仅存储，不参与 Provider 请求。</p>
              </fieldset>

              <fieldset class="group">
                <legend class="group-title">请求协议</legend>
                <div class="protocol-row">
                  <label class="check"><input v-model="form.capabilities.responses_api" type="checkbox" />OpenAI Responses API</label>
                  <InfoTooltip :text="RESPONSES_TIP" label="关于 OpenAI Responses API 的说明" />
                </div>
                <p class="field-hint">开启后会改变请求方式</p>
                <CustomHeaders v-model="form.custom_headers" />
              </fieldset>
            </div>
          </details>

          <div class="modal-foot">
            <button v-if="props.model" type="button" class="btn btn-danger" @click="confirmDelete = true"><Trash2 :size="16" />删除模型</button>
            <button type="button" class="btn" @click="emit('close')">取消</button>
            <button type="submit" class="btn btn-primary" :disabled="saving"><LoaderCircle v-if="saving" :size="16" class="spin" />{{ saving ? '保存中…' : '保存模型' }}</button>
          </div>
        </form>
      </div>
    </div>

    <div v-if="confirmDelete" class="modal-backdrop" @click.self="confirmDelete = false" @keydown.esc="confirmDelete = false">
      <div class="modal modal-sm" role="alertdialog" aria-modal="true" aria-labelledby="delete-title">
        <div class="modal-head"><h2 id="delete-title" class="modal-title">删除模型</h2></div>
        <div class="modal-body"><p class="field-hint">将删除模型「{{ props.model?.name }}」，使用它的历史记录仍保留，且删除不可恢复。</p></div>
        <div class="modal-foot"><button class="btn" @click="confirmDelete = false">取消</button><button class="btn btn-danger" :disabled="saving" @click="remove">确认删除</button></div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.key-row { display: flex; align-items: center; gap: var(--space-md); }
.key-row .btn { flex: 0 0 auto; }
.field-hint code { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 0.92em; }
.test-ok { display: flex; align-items: center; gap: var(--space-xs); font-size: var(--fs-small); color: var(--success-ink); }
.advanced { border-top: 1px solid var(--border); padding-top: var(--space-lg); }
.advanced summary { cursor: pointer; font-size: var(--fs-body); font-weight: var(--fw-medium); }
.advanced-body { display: flex; flex-direction: column; gap: var(--space-lg); padding-top: var(--space-lg); }
.group { margin: 0; padding: var(--space-lg); border: 1px solid var(--border); border-radius: var(--rounded-sm); display: flex; flex-direction: column; gap: var(--space-md); }
.group-title { padding: 0 var(--space-xs); font-size: var(--fs-body); font-weight: var(--fw-medium); }
.group-helper { margin: 0; font-size: var(--fs-small); color: var(--muted); }
.cap-row { display: grid; grid-template-columns: 1fr 1fr; gap: var(--space-sm); font-size: var(--fs-body); }
.cap-row label, .check { display: inline-flex; align-items: center; gap: var(--space-sm); min-height: 44px; }
.protocol-row { display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-sm); }
.spin { animation: spin 300ms linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@media (max-width: 640px) { .key-row { flex-wrap: wrap; } .cap-row { grid-template-columns: 1fr; } }
</style>
