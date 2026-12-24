<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import {
  AlertCircle, ArrowRight, Info, LoaderCircle, Plus, Sparkles,
} from 'lucide-vue-next'
import { ApiError, enhanceStream } from '../api/client'
import { MAX_INPUT_CHARS, PLAIN_OUTPUT_TASK_TYPES, sortScenesDesc } from '../api/types'
import type { EnhanceResult, Scene } from '../api/types'
import { useAppStore } from '../stores/app'
import EnhanceResultPanel from '../components/EnhanceResult.vue'

const store = useAppStore()
const input = ref('')
// v2.0：scene / task_type 是动态字符串，取值只来自 GET /api/v1/scenes。
const scene = ref('')
const taskType = ref('')
const modelId = ref('')
const status = ref<'idle' | 'running' | 'success' | 'error'>('idle')
const errorText = ref('')
const result = ref<EnhanceResult | null>(null)
const streamText = ref('')
const fallbackUsed = ref(false)
const exampleIndex = ref(0)
const needScene = ref(false)

// 示例只提供文本，不写死任何场景/任务标识。
const EXAMPLES = [
  '帮我审查这段 Python 代码，重点看异常处理和边界条件',
  '把这段重复的表单校验逻辑重构成可复用的函数',
  '整理一份内部周报模板，包含本周进展、风险和下周计划',
]

// 工作台只展示「显示开关」开启的组合；按排序值降序，默认选中排序最高项
// （内置种子据此呈现「开发 / 通用」，前端不写死任何 scene_key / task_type）。
const workbenchScenes = computed(() => sortScenesDesc(
  store.scenes.filter((s) => s.show_in_workbench !== false),
))
const sceneGroups = computed(() => {
  const groups: Array<{ key: string; label: string; items: Scene[] }> = []
  for (const s of workbenchScenes.value) {
    let group = groups.find((g) => g.key === s.scene_key)
    if (!group) {
      group = { key: s.scene_key, label: s.scene_label, items: [] }
      groups.push(group)
    }
    group.items.push(s)
  }
  return groups
})
const taskOptions = computed(() => sceneGroups.value.find((g) => g.key === scene.value)?.items ?? [])
const charCount = computed(() => input.value.length)
const overLimit = computed(() => charCount.value > MAX_INPUT_CHARS)
const noModel = computed(() => store.modelsLoaded && store.usableModels.length === 0)
const noScenes = computed(() => store.scenesLoaded && store.scenes.length === 0)
const allHidden = computed(() => store.scenesLoaded && store.scenes.length > 0 && sceneGroups.value.length === 0)
const canSubmit = computed(() => input.value.trim().length > 0
  && Boolean(modelId.value) && Boolean(scene.value) && Boolean(taskType.value)
  && !overLimit.value && status.value !== 'running')

/** 幂等：场景列表/排序/开关变化后把选中项收敛到当前最高排序的可见组合。 */
function syncSelection() {
  if (!sceneGroups.value.some((g) => g.key === scene.value)) {
    scene.value = sceneGroups.value[0]?.key ?? ''
  }
  if (!taskOptions.value.some((o) => o.task_type === taskType.value)) {
    taskType.value = taskOptions.value[0]?.task_type ?? ''
  }
}
watch(() => store.scenes, syncSelection)
// 选中模型被停用后收敛到第一个可用模型，避免拿停用 ID 去提交。
watch(() => store.usableModels, (rows) => {
  if (!rows.some((m) => m.id === modelId.value)) modelId.value = rows[0]?.id ?? ''
})

function onSceneChange() {
  if (!taskOptions.value.some((o) => o.task_type === taskType.value)) {
    taskType.value = taskOptions.value[0]?.task_type ?? ''
  }
}

function fillExample() {
  input.value = EXAMPLES[exampleIndex.value % EXAMPLES.length]
  exampleIndex.value += 1
  status.value = 'idle'
  result.value = null
  streamText.value = ''
  errorText.value = ''
  needScene.value = false
}

onMounted(async () => {
  await Promise.all([store.loadModels(), store.loadScenes()])
  if (!modelId.value && store.usableModels.length > 0) modelId.value = store.usableModels[0].id
  syncSelection()
})

async function runEnhance() {
  if (!canSubmit.value) return
  status.value = 'running'
  errorText.value = ''
  needScene.value = false
  result.value = null
  streamText.value = ''
  fallbackUsed.value = false
  try {
    await enhanceStream({
      input: input.value,
      scene: scene.value,
      task_type: taskType.value,
      model_id: modelId.value,
      stream: true,
    }, {
      onDelta: (full) => { streamText.value = full },
      onDone: (r) => { result.value = r; status.value = 'success' },
      onFallback: () => { fallbackUsed.value = true },
    })
  } catch (e) {
    // 付费调用：失败不自动重试，只保留输入并提示用户手动点。
    errorText.value = e instanceof Error ? e.message : '增强失败，请手动重试'
    if (e instanceof ApiError && e.code === 42207) needScene.value = true
    status.value = 'error'
  }
}
</script>

<template>
  <div class="work-grid">
    <section class="panel input-panel" aria-label="原始需求输入">
      <div class="panel-head">
        <div class="panel-title">原始需求</div>
        <button class="btn btn-sm" @click="fillExample()">
          <Sparkles :size="16" aria-hidden="true" />试试示例
        </button>
      </div>

      <div class="panel-body input-body">
        <div v-if="store.scenesError" class="banner banner-error" role="alert">
          <AlertCircle :size="16" aria-hidden="true" />
          <span>场景列表更新失败，选择器显示的可能是上次内容：{{ store.scenesError }}</span>
          <button class="btn btn-sm" :disabled="store.scenesLoading" @click="store.loadScenes(true)">重试</button>
        </div>
        <div v-if="noScenes" class="banner banner-info">
          <Info :size="16" aria-hidden="true" />
          <span>还没有场景组合，先到「场景与模板」新增或恢复内置默认。</span>
          <button class="btn btn-sm" @click="store.navigate('scenes')">去场景与模板</button>
        </div>
        <div v-else-if="allHidden" class="banner banner-warn">
          <AlertCircle :size="16" aria-hidden="true" />
          <span>所有场景组合都已在工作台隐藏，打开显示开关后即可使用。</span>
          <button class="btn btn-sm" @click="store.navigate('scenes')">去场景与模板</button>
        </div>

        <div class="field">
          <label class="field-label" for="enhance-input">一句模糊需求</label>
          <textarea
            id="enhance-input"
            v-model="input"
            class="textarea"
            :class="{ invalid: overLimit }"
            :aria-invalid="overLimit"
            aria-describedby="input-counter"
            placeholder="例如：帮我审查这段 Python 代码，重点看异常处理和边界条件"
          />
          <div id="input-counter" class="counter-row">
            <span class="field-hint">只做结构化改写，不替你完成任务本身</span>
            <span class="counter" :class="{ over: overLimit }">{{ charCount }} / {{ MAX_INPUT_CHARS }}</span>
          </div>
          <div v-if="overLimit" class="field-error" role="alert">
            <AlertCircle :size="16" aria-hidden="true" />需求超过 {{ MAX_INPUT_CHARS }} 字，请精简后再增强
          </div>
        </div>

        <div class="field-row">
          <div class="field">
            <label class="field-label" for="scene-select">场景</label>
            <select id="scene-select" v-model="scene" class="select" :disabled="sceneGroups.length === 0" @change="onSceneChange">
              <option value="" disabled>{{ store.scenesLoading ? '场景加载中…' : '请选择场景' }}</option>
              <option v-for="g in sceneGroups" :key="g.key" :value="g.key">{{ g.label }}</option>
            </select>
          </div>
          <div class="field">
            <label class="field-label" for="task-select">任务类型</label>
            <select id="task-select" v-model="taskType" class="select" :disabled="taskOptions.length === 0">
              <option value="" disabled>{{ taskOptions.length ? '请选择任务' : '暂无任务' }}</option>
              <option v-for="o in taskOptions" :key="o.task_type" :value="o.task_type">{{ o.task_label }}</option>
            </select>
          </div>
        </div>

        <div class="field">
          <label class="field-label" for="model-select">使用模型</label>
          <select id="model-select" v-model="modelId" class="select">
            <option value="" disabled>{{ store.modelsLoading ? '模型加载中…' : '请选择模型' }}</option>
            <option v-for="m in store.usableModels" :key="m.id" :value="m.id">{{ m.name }} · {{ m.model_name }}</option>
          </select>
          <div class="model-hint-row">
            <span class="field-hint">API Key 由服务端保管，前端不可见</span>
            <button v-if="modelId" type="button" class="link-btn" @click="store.gotoModel(modelId)">定位此模型</button>
          </div>
        </div>

        <div v-if="noModel" class="banner banner-info">
          <Info :size="16" aria-hidden="true" />
          <span>还没有配置模型，增强功能暂不可用。</span>
          <button class="btn btn-sm" @click="store.openModelForm()">
            <Plus :size="16" aria-hidden="true" />添加模型
          </button>
        </div>

        <div v-if="needScene" class="banner banner-warn" role="status">
          <AlertCircle :size="16" aria-hidden="true" />
          <span>这个组合已被删除或不存在，请重新选择。</span>
          <button class="btn btn-sm" @click="store.navigate('scenes')">去场景与模板</button>
        </div>

        <div class="submit-row">
          <button class="btn btn-primary" :disabled="!canSubmit" @click="runEnhance">
            <LoaderCircle v-if="status === 'running'" :size="20" class="spin" aria-hidden="true" />
            <ArrowRight v-else :size="20" aria-hidden="true" />
            {{ status === 'running' ? '增强中…' : '开始增强' }}
          </button>
        </div>
      </div>
    </section>

    <EnhanceResultPanel
      :status="status"
      :stream-text="streamText"
      :result="result"
      :error-text="errorText"
      :fallback-used="fallbackUsed"
      :plain-text="(PLAIN_OUTPUT_TASK_TYPES as readonly string[]).includes(taskType)"
      @retry="runEnhance"
    />
  </div>
</template>

<style scoped>
.work-grid { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 3fr); gap: var(--space-xl); align-items: start; }
.input-panel { position: sticky; top: var(--space-block); }
.input-body { display: flex; flex-direction: column; gap: var(--space-lg); }
.textarea { min-height: 260px; }
.counter-row { display: flex; align-items: center; justify-content: space-between; gap: var(--space-md); }
.model-hint-row { display: flex; align-items: center; justify-content: space-between; gap: var(--space-md); }
.submit-row .btn { width: 100%; }
.spin { animation: spin 300ms linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@media (max-width: 1023px) { .work-grid { grid-template-columns: minmax(0, 45fr) minmax(0, 55fr); } }
@media (max-width: 640px) {
  .work-grid { grid-template-columns: 1fr; }
  .input-panel { position: static; }
  .textarea { min-height: 180px; }
}
</style>
