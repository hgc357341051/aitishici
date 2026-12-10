// AI 生成区共用的状态机与模型下拉：组合生成、规则生成两处复用，行为完全一致。
// 付费调用：超时 90s 由 api 层负责；失败只显示错误 + 手动重试，绝不自动再请求。
import { computed, onMounted, ref, watch } from 'vue'
import { api } from '../api/client'
import { MAX_GENERATE_DESC_CHARS } from '../api/types'
import type { GenerateRulesResult, GenerateSceneResult } from '../api/types'
import { useAppStore } from '../stores/app'

export type GenStatus = 'idle' | 'generating' | 'success' | 'error'

/** 规则生成的场景上下文，全部可选；有就带给后端，没有就不传。 */
export interface GenContext {
  scene_key?: string
  task_type?: string
  scene_label?: string
  task_label?: string
}

export function useAiGenerate() {
  const store = useAppStore()
  const description = ref('')
  const modelId = ref('')
  const status = ref<GenStatus>('idle')
  const errorText = ref('')

  const descCount = computed(() => description.value.length)
  const descValid = computed(() => description.value.trim().length > 0
    && descCount.value <= MAX_GENERATE_DESC_CHARS)
  const noModel = computed(() => store.modelsLoaded && store.models.length === 0)
  const canGenerate = computed(() => descValid.value && Boolean(modelId.value)
    && status.value !== 'generating')

  onMounted(async () => {
    await store.loadModels()
    if (!modelId.value && store.models.length > 0) modelId.value = store.models[0].id
  })
  // 用户在别的页面补了模型后回来，自动选中第一个，不必重开弹窗。
  watch(() => store.models, (models) => {
    if (!modelId.value && models.length > 0) modelId.value = models[0].id
  })

  function goModels() { store.navigate('models') }

  function fail(e: unknown) {
    errorText.value = e instanceof Error ? e.message : '生成失败，请手动重试'
    status.value = 'error'
  }

  async function runScene(): Promise<GenerateSceneResult | null> {
    if (!canGenerate.value) return null
    status.value = 'generating'
    errorText.value = ''
    try {
      const result = await api.generateScene({ description: description.value, model_id: modelId.value })
      status.value = 'success'
      return result
    } catch (e) {
      fail(e)
      return null
    }
  }

  async function runRules(ctx: GenContext = {}): Promise<GenerateRulesResult | null> {
    if (!canGenerate.value) return null
    status.value = 'generating'
    errorText.value = ''
    try {
      const result = await api.generateRules({
        description: description.value, model_id: modelId.value, ...ctx,
      })
      status.value = 'success'
      return result
    } catch (e) {
      fail(e)
      return null
    }
  }

  return {
    store, description, modelId, status, errorText,
    descCount, descValid, noModel, canGenerate,
    goModels, runScene, runRules,
  }
}
