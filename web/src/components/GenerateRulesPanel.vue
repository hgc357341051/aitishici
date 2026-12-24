<script setup lang="ts">
// 编辑组合 / 右侧规则编辑器共用：一句描述 → 工作规则正文。
// 正文原样回填：不 trim、不加标题、不套模板；格式不做任何限制。
import { computed, watch } from 'vue'
import { AlertCircle, CheckCircle2, LoaderCircle, Sparkles } from 'lucide-vue-next'
import { MAX_GENERATE_DESC_CHARS } from '../api/types'
import { useAiGenerate, type GenContext } from '../composables/useAiGenerate'

const props = withDefaults(defineProps<{ context?: GenContext }>(), { context: () => ({}) })
const emit = defineEmits<{
  generated: [rules: string]
  'goto-models': []
  'generating-change': [busy: boolean]
}>()

const {
  store, description, modelId, status, errorText,
  descCount, noModel, canGenerate, goModels, runRules,
} = useAiGenerate()

const overLimit = computed(() => descCount.value > MAX_GENERATE_DESC_CHARS)
const busy = computed(() => status.value === 'generating')
const buttonText = computed(() => busy.value ? '正在生成，请勿关闭…'
  : status.value === 'error' ? '重试生成' : 'AI 生成规则')

watch(busy, (v) => emit('generating-change', v))

async function generate() {
  const result = await runRules(props.context)
  if (result) emit('generated', result.rules)
}
function onNoModel() { emit('goto-models'); goModels() }
</script>

<template>
  <section class="gen-panel" aria-label="AI 生成规则">
    <div class="gen-head">
      <Sparkles :size="16" aria-hidden="true" />
      <span>AI 生成规则</span>
      <span class="field-hint">生成内容不做格式限制，可自由编辑</span>
    </div>

    <div class="field">
      <label class="field-label" :for="`gen-rules-desc-${context.scene_key ?? 'new'}`">描述</label>
      <textarea :id="`gen-rules-desc-${context.scene_key ?? 'new'}`" v-model="description"
        class="textarea gen-desc" :class="{ invalid: overLimit }" :aria-invalid="overLimit"
        placeholder="描述你希望增强器按什么思路补全需求，例如：先拆解目标，再列实现步骤与验收标准" />
      <div class="counter-row">
        <span class="field-hint">1–{{ MAX_GENERATE_DESC_CHARS }} 字，生成会消耗模型额度</span>
        <span class="counter num" :class="{ over: overLimit }">{{ descCount }} / {{ MAX_GENERATE_DESC_CHARS }}</span>
      </div>
    </div>

    <div class="field">
      <label class="field-label" :for="`gen-rules-model-${context.scene_key ?? 'new'}`">生成用模型</label>
      <select :id="`gen-rules-model-${context.scene_key ?? 'new'}`" v-model="modelId" class="select"
        :disabled="noModel || busy">
        <option value="" disabled>{{ store.modelsLoading ? '模型加载中…' : '请选择模型' }}</option>
        <option v-for="m in store.usableModels" :key="m.id" :value="m.id">{{ m.name }} · {{ m.model_name }}</option>
      </select>
      <button v-if="noModel" type="button" class="link-btn" @click="onNoModel">请先在模型管理添加模型</button>
      <button v-else-if="modelId" type="button" class="link-btn" @click="goModels">定位此模型</button>
    </div>

    <div v-if="status === 'error'" class="banner banner-error" role="alert">
      <AlertCircle :size="16" aria-hidden="true" />
      <span>{{ errorText }}</span>
    </div>
    <div v-if="status === 'success'" class="banner banner-success" role="status">
      <CheckCircle2 :size="16" aria-hidden="true" />
      <span>规则已生成，可修改后保存</span>
    </div>

    <div class="gen-foot">
      <button type="button" class="btn btn-primary" :disabled="!canGenerate" @click="generate">
        <LoaderCircle v-if="busy" :size="16" class="spin" aria-hidden="true" />
        <Sparkles v-else :size="16" aria-hidden="true" />
        {{ buttonText }}
      </button>
      <span v-if="busy" class="field-hint" role="status">生成中请勿关闭页面或切换窗口</span>
    </div>
  </section>
</template>

<style scoped>
.gen-panel { display: flex; flex-direction: column; gap: var(--space-md); padding: var(--space-lg); border: 1px solid var(--border); border-radius: var(--rounded-md); }
.gen-head { display: flex; align-items: center; gap: var(--space-sm); flex-wrap: wrap; }
.gen-head > span:first-of-type { font-size: var(--fs-body); font-weight: var(--fw-medium); }
.gen-head .field-hint { width: 100%; }
.gen-desc { min-height: 100px; font-family: var(--font-sans); font-size: var(--fs-body); line-height: var(--lh-body); }
.counter-row { display: flex; align-items: center; justify-content: space-between; gap: var(--space-md); flex-wrap: wrap; }
.counter { font-size: var(--fs-small); color: var(--muted); }
.counter.over { color: var(--danger-ink); }
.link-btn { min-height: 44px; padding: 0; border: 0; background: transparent; color: var(--accent); font-size: var(--fs-small); text-decoration: underline; text-align: left; }
.banner { align-items: center; }
.banner-success { background: var(--success-bg); color: var(--success-ink); }
.gen-foot { display: flex; align-items: center; gap: var(--space-md); flex-wrap: wrap; }
.gen-foot .btn { min-height: 44px; }
.spin { animation: spin 300ms linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
</style>
