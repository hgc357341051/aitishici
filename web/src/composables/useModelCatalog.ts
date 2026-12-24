// 模型目录的共用状态机：模型表单专用（AI 生成面板与工作台不展示目录）。
// 数据来自 GET /api/v1/models/available/{id} 或 POST /api/v1/models/available（内联表单值）；
// 上游失败是预期业务结果：ok=false + 可操作 message，按错误态展示，保留手输兜底，绝不锁死表单。
import { ref, watch, type Ref } from 'vue'
import { api } from '../api/client'
import type { Model, UpstreamModel, UpstreamModelList } from '../api/types'
import { useAppStore } from '../stores/app'

export type CatalogStatus = 'idle' | 'loading' | 'ready' | 'error'

export interface ModelCatalogState {
  models: Ref<UpstreamModel[]>
  status: Ref<CatalogStatus>
  message: Ref<string>
  load: (model: Model | null, force?: boolean) => Promise<void>
  reset: () => void
  /** 直接写入一份已拉取的列表（内联接口结果），供新增态批量导入使用。 */
  imported: (list: UpstreamModelList) => void
  /** 手动置为失败态（内联接口抛错时与 load 的 catch 行为一致）。 */
  fail: (message: string) => void
}

/** 上次成功加载的 (model_id)，避免同配置反复请求；force 由「刷新」按钮触发。 */
export function useModelCatalog(): ModelCatalogState {
  const store = useAppStore()
  const models = ref<UpstreamModel[]>([])
  const status = ref<CatalogStatus>('idle')
  const message = ref('')
  let loadedFor = ''

  async function load(model: Model | null, force = false) {
    if (!model) {
      reset()
      return
    }
    if (!force && loadedFor === model.id && status.value !== 'error') return
    status.value = 'loading'
    message.value = ''
    try {
      const list = await api.listAvailableModels(model.id)
      imported(list)
      loadedFor = model.id
    } catch (e) {
      // 网络层失败（非业务 ok=false）：保留旧数据提示重试，不清空已加载选项。
      fail(e instanceof Error ? e.message : '获取模型列表失败，请手输模型名称')
    }
  }

  function imported(list: UpstreamModelList) {
    models.value = list.models
    message.value = list.message ?? ''
    // ok=false 是上游业务失败（鉴权失效 / 协议不支持 / 空列表），按错误态醒目展示并给可操作提示。
    status.value = list.ok ? 'ready' : 'error'
  }

  function fail(msg: string) {
    message.value = msg
    status.value = 'error'
  }

  function reset() {
    models.value = []
    status.value = 'idle'
    message.value = ''
    loadedFor = ''
  }

  // 编辑中的模型在别处被删除/更新后，失效缓存由下一次 load 重新拉取。
  watch(() => store.models, () => { loadedFor = '' })
  return { models, status, message, load, reset, imported, fail }
}

/** 上游目录 + 已配置模型兜底：目录就绪用目录，否则回落当前配置的 model_name。 */
export function modelNameOptions(sourceModel: Model | null, catalog: ModelCatalogState) {
  if (catalog.status.value === 'ready' && catalog.models.value.length > 0) {
    return catalog.models.value.map((m) => ({
      value: m.id,
      label: m.display_name ? `${m.display_name}（${m.id}）` : m.id,
    }))
  }
  if (sourceModel && sourceModel.model_name) {
    return [{ value: sourceModel.model_name, label: `${sourceModel.model_name}（当前配置）` }]
  }
  return []
}
