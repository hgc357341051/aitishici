import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api } from '../api/client'
import { ALL_GROUPS, UNGROUPED } from '../api/types'
import type { Model, ModelGroup, Scene } from '../api/types'

export type ViewKey = 'home' | 'scenes' | 'history' | 'models' | 'about'

export interface Toast {
  id: number
  kind: 'success' | 'error' | 'info'
  text: string
  /** 可选撤销动作；挂在全局宿主，比触发它的面板活得久（DESIGN §19.3）。 */
  actionLabel?: string
  onAction?: () => void
}

export const useAppStore = defineStore('app', () => {
  const activeView = ref<ViewKey>('home')

  const models = ref<Model[]>([])
  const modelsLoading = ref(false)
  const modelsLoaded = ref(false)
  const modelsError = ref('')

  const groups = ref<ModelGroup[]>([])
  const groupsLoading = ref(false)
  const groupsLoaded = ref(false)
  const groupsError = ref('')
  const activeGroupId = ref<string>(ALL_GROUPS)
  /** 一次性消费的定位目标：模型管理页滚动高亮后清空，不持久化、不进 URL。 */
  const focusModelId = ref('')

  // 场景列表由工作台选择器与「场景与模板」页共用；写操作后统一 force 刷新。
  const scenes = ref<Scene[]>([])
  const fallback = ref(false)
  const scenesLoading = ref(false)
  const scenesLoaded = ref(false)
  const scenesError = ref('')

  const modelFormOpen = ref(false)
  const editingModel = ref<Model | null>(null)

  const toasts = ref<Toast[]>([])
  let toastSeq = 0
  let loadSeq = 0
  let groupSeq = 0
  let sceneSeq = 0

  function navigate(view: ViewKey) {
    activeView.value = view
  }

  function openModelForm(model: Model | null = null) {
    editingModel.value = model
    modelFormOpen.value = true
  }

  function closeModelForm() {
    modelFormOpen.value = false
    editingModel.value = null
  }

  function dismissToast(id: number) {
    toasts.value = toasts.value.filter((t) => t.id !== id)
  }

  function showToast(kind: Toast['kind'], text: string, actionLabel?: string, onAction?: () => void) {
    const id = ++toastSeq
    toasts.value.push({ id, kind, text, actionLabel, onAction })
    window.setTimeout(() => dismissToast(id), onAction ? 5000 : 4000)
  }

  function runToastAction(t: Toast) {
    dismissToast(t.id)
    t.onAction?.()
  }

  async function loadModels(force = false) {
    if (modelsLoading.value || (modelsLoaded.value && !force)) return
    const seq = ++loadSeq
    modelsLoading.value = true
    modelsError.value = ''
    try {
      const data = await api.listModels()
      if (seq !== loadSeq) return
      models.value = data
      modelsLoaded.value = true
    } catch (e) {
      if (seq !== loadSeq) return
      modelsError.value = e instanceof Error ? e.message : '模型列表加载失败'
    } finally {
      if (seq === loadSeq) modelsLoading.value = false
    }
  }

  async function loadGroups(force = false) {
    if (groupsLoading.value || (groupsLoaded.value && !force)) return
    const seq = ++groupSeq
    groupsLoading.value = true
    groupsError.value = ''
    try {
      const data = await api.listGroups()
      if (seq !== groupSeq) return
      groups.value = Array.isArray(data) ? data : []
      groupsLoaded.value = true
    } catch (e) {
      if (seq !== groupSeq) return
      groupsError.value = e instanceof Error ? e.message : '分组加载失败'
    } finally {
      if (seq === groupSeq) groupsLoading.value = false
    }
  }

  /** 筛选只切视图、不改数据；上限判定始终用全量 models。 */
  const visibleModels = computed(() => {
    if (activeGroupId.value === ALL_GROUPS) return models.value
    if (activeGroupId.value === UNGROUPED) return models.value.filter((m) => !m.group_id)
    return models.value.filter((m) => m.group_id === activeGroupId.value)
  })

  /** 工作台与生成面板只列启用模型；停用只影响可选性，不改配置与历史。 */
  const usableModels = computed(() => models.value.filter((m) => m.enabled))

  const groupCounts = computed(() => {
    const counts: Record<string, number> = { [ALL_GROUPS]: models.value.length, [UNGROUPED]: 0 }
    for (const g of groups.value) counts[g.id] = 0
    for (const m of models.value) {
      if (!m.group_id || !(m.group_id in counts)) counts[UNGROUPED] += 1
      else counts[m.group_id] += 1
    }
    return counts
  })

  function setActiveGroup(id: string) { activeGroupId.value = id }
  function consumeFocus() { focusModelId.value = '' }

  /** 统一跳转定位：必要时自动切分组、清掉冲突筛选；目标不存在明确提示。 */
  function gotoModel(modelId: string) {
    navigate('models')
    const target = models.value.find((m) => m.id === modelId)
    if (!target) {
      activeGroupId.value = ALL_GROUPS
      focusModelId.value = ''
      showToast('info', '模型已删除，无法定位')
      return
    }
    const groupExists = groups.value.some((g) => g.id === target.group_id)
    activeGroupId.value = target.group_id && groupExists ? target.group_id : UNGROUPED
    focusModelId.value = target.id
    loadModels(true)
  }

  function gotoGroup(groupId: string) {
    navigate('models')
    if (!groups.value.some((g) => g.id === groupId)) {
      activeGroupId.value = ALL_GROUPS
      focusModelId.value = ''
      showToast('info', '分组已删除，已切回全部')
      return
    }
    activeGroupId.value = groupId
    focusModelId.value = ''
  }

  async function loadScenes(force = false) {
    if (scenesLoading.value || (scenesLoaded.value && !force)) return
    const seq = ++sceneSeq
    scenesLoading.value = true
    scenesError.value = ''
    try {
      const data = await api.listScenes()
      if (seq !== sceneSeq) return
      scenes.value = Array.isArray(data.items) ? data.items : []
      fallback.value = Boolean(data.fallback)
      scenesLoaded.value = true
    } catch (e) {
      if (seq !== sceneSeq) return
      // 失败保留旧数据，不把列表清空冒充出错（DESIGN §19.5）。
      scenesError.value = e instanceof Error ? e.message : '场景列表加载失败'
    } finally {
      if (seq === sceneSeq) scenesLoading.value = false
    }
  }

  return {
    activeView, models, modelsLoading, modelsLoaded, modelsError,
    groups, groupsLoading, groupsLoaded, groupsError, activeGroupId, focusModelId,
    visibleModels, usableModels, groupCounts,
    scenes, fallback, scenesLoading, scenesLoaded, scenesError,
    modelFormOpen, editingModel, toasts,
    navigate, openModelForm, closeModelForm,
    showToast, dismissToast, runToastAction,
    loadModels, loadGroups, loadScenes,
    setActiveGroup, consumeFocus, gotoModel, gotoGroup,
  }
})
