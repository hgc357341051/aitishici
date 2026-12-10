import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '../api/client'
import type { Model, Scene } from '../api/types'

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
    scenes, fallback, scenesLoading, scenesLoaded, scenesError,
    modelFormOpen, editingModel, toasts,
    navigate, openModelForm, closeModelForm,
    showToast, dismissToast, runToastAction, loadModels, loadScenes,
  }
})
