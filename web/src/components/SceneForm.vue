<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { AlertCircle, X } from 'lucide-vue-next'
import { api, ApiError } from '../api/client'
import { MAX_RULES_CHARS, SCENE_KEY_PATTERN, SCENE_SORT_ORDER_MAX, SCENE_SORT_ORDER_MIN } from '../api/types'
import { ALL_GROUPS } from '../api/types'
import type { GenerateSceneResult, Scene, SceneWrite } from '../api/types'
import { useAppStore } from '../stores/app'
import GenerateScenePanel from './GenerateScenePanel.vue'
import GenerateRulesPanel from './GenerateRulesPanel.vue'
import SceneDisplayFields from './SceneDisplayFields.vue'

// 新增与编辑共用一个 860px 弹窗；常驻可见字段 4 个（组合名称 / 场景 / 任务类型 / 规则）。
// 「新建场景」才展开标识与名称两个输入，不算常驻字段（DESIGN §19.2）。
const props = defineProps<{ scene: Scene | null; existing: Scene[] }>()
const emit = defineEmits<{ close: []; saved: [] }>()
const store = useAppStore()
function onGotoModels() { emit('close'); store.setActiveGroup(ALL_GROUPS); store.navigate('models') }
const DRAFT_KEY = 'prompt-enhancer:scene-draft'
const NEW_SCENE = '__new__'

const form = reactive({
  task_label: '', task_type: '', scene_choice: '',
  new_scene_key: '', new_scene_label: '', rules: '',
  sort_order: 0, show_in_workbench: true,
})
const touched = reactive({ task_label: false, scene: false, task_type: false, key: false, label: false, sort_order: false })
const errors = reactive({ task_label: '', scene: '', task_type: '', new_scene_key: '', new_scene_label: '', rules: '', sort_order: '' })
const saving = ref(false)
const saveError = ref('')
const genBusy = ref(false)
const genConflict = ref(false)
const firstRef = ref<HTMLInputElement | null>(null)
const modalRef = ref<HTMLElement | null>(null)
let previousFocus: HTMLElement | null = null
const creating = computed(() => !props.scene)
const sceneGroups = computed(() => {
  const out: Array<{ key: string; label: string }> = []
  for (const s of props.existing) {
    if (!out.some((g) => g.key === s.scene_key)) out.push({ key: s.scene_key, label: s.scene_label })
  }
  return out
})
const charCount = computed(() => form.rules.length)
const overLimit = computed(() => charCount.value > MAX_RULES_CHARS)
const canSave = computed(() => !saving.value && !genBusy.value && !Object.values(errors).some(Boolean))
function sceneKey() {
  return form.scene_choice === NEW_SCENE ? form.new_scene_key.trim() : form.scene_choice
}
function sceneLabel() {
  if (form.scene_choice === NEW_SCENE) return form.new_scene_label.trim()
  return sceneGroups.value.find((g) => g.key === form.scene_choice)?.label ?? ''
}
// 规则解禁只针对 rules 字段；label 仍走后端 validateLabel（非法字面量/换行返回 42208）。
// AI 生成的 label 会直接回填，这里即时拦一道，避免用户改完保存才被服务端拒绝。
const LABEL_FORBIDDEN = ['{{', '## ①', '## ②', '## ③', '## ④', '## ⑤', '## ⑥'] as const
function labelError(value: string, name: string): string {
  const v = value.trim()
  if (!v) return `请填写${name}`
  if (v.length > 30) return `${name}不超过 30 字`
  if (/[\r\n]/.test(value)) return `${name}不能包含换行`
  if (LABEL_FORBIDDEN.some((x) => value.includes(x))) return `${name}不能包含标题或占位符字面量`
  return ''
}
function defaultSortOrder() {
  const max = props.existing.reduce((acc, s) => Math.max(acc, s.sort_order ?? 0), 0)
  return Math.min(max + 1, SCENE_SORT_ORDER_MAX)
}
function validate() {
  errors.task_label = labelError(form.task_label, '组合名称')
  // 规则格式已解禁：只保留 8000 字资源上限，不拦截 ## ① / {{ 等任何内容。
  errors.rules = overLimit.value ? `已超出 ${charCount.value - MAX_RULES_CHARS} 字，请精简` : ''
  errors.sort_order = !Number.isInteger(form.sort_order)
    || form.sort_order < SCENE_SORT_ORDER_MIN || form.sort_order > SCENE_SORT_ORDER_MAX
    ? `排序值需为 ${SCENE_SORT_ORDER_MIN}–${SCENE_SORT_ORDER_MAX} 整数` : ''
  errors.scene = ''
  errors.task_type = ''
  errors.new_scene_key = ''
  errors.new_scene_label = ''
  if (!creating.value) return !Object.values(errors).some(Boolean)
  const key = form.task_type.trim()
  errors.task_type = !key ? '请填写任务类型标识'
    : !SCENE_KEY_PATTERN.test(key) ? '小写字母开头，只用小写字母、数字与下划线（2–64 位）'
      : props.existing.some((s) => s.scene_key === sceneKey() && s.task_type === key)
        ? '该场景下已有同名任务类型' : ''
  if (!errors.task_type) genConflict.value = false
  if (!form.scene_choice) {
    errors.scene = '请选择一个场景'
  } else if (form.scene_choice === NEW_SCENE) {
    const sk = form.new_scene_key.trim()
    errors.new_scene_key = !sk ? '请填写场景标识'
      : !SCENE_KEY_PATTERN.test(sk) ? '小写字母开头，只用小写字母、数字与下划线（2–64 位）' : ''
    errors.new_scene_label = labelError(form.new_scene_label, '场景名称')
  }
  return !Object.values(errors).some(Boolean)
}

// 输入即校验（错误是否显示由 touched 控制：首次失焦才报错）；
// 新增态把已填内容存本地草稿，刷新/断网后可恢复。
watch(form, () => { validate(); if (creating.value) localStorage.setItem(DRAFT_KEY, JSON.stringify(form)) }, { deep: true })

async function save() {
  Object.assign(touched, { task_label: true, scene: true, task_type: true, key: true, label: true, sort_order: true })
  if (!validate()) return
  saving.value = true
  saveError.value = ''
  try {
    if (props.scene) {
      // 改 scene_key / task_type 视为新组合，编辑态只改名称、规则、排序与显示开关（服务端仍会 40902）。
      await api.updateScene(props.scene.id, {
        task_label: form.task_label.trim(), rules: form.rules,
        sort_order: form.sort_order, show_in_workbench: form.show_in_workbench,
      })
    } else {
      const body: SceneWrite = {
        scene_key: sceneKey(), scene_label: sceneLabel(),
        task_type: form.task_type.trim(), task_label: form.task_label.trim(),
        rules: form.rules,
        sort_order: form.sort_order, show_in_workbench: form.show_in_workbench,
      }
      await api.createScene(body)
    }
    localStorage.removeItem(DRAFT_KEY)
    emit('saved')
  } catch (e) {
    saveError.value = e instanceof Error ? e.message : '保存失败'
    // 失败保留全部已填内容；网络断开时提示草稿已在，由用户手动重试。
    if (e instanceof ApiError && e.status === 0) saveError.value += '，已保存草稿，联网后重试'
  } finally {
    saving.value = false
  }
}

// 组合生成：结果逐字回填；已有同名场景直接选中，否则切到「新建场景」并带上标识与名称。
// 生成结果不含排序与显示开关，保留默认「最高排序值 + 1 / 工作台显示」，保存后立即可见。
// 同名组合只提示冲突、不锁死：用户改掉任务标识后即可保存（服务端 40902 仍兜底）。
function onSceneGenerated(result: GenerateSceneResult) {
  form.task_label = result.task_label
  form.task_type = result.task_type
  form.rules = result.rules
  const matched = props.existing.find((s) => s.scene_key === result.scene_key)
  if (matched) {
    form.scene_choice = result.scene_key
  } else {
    form.scene_choice = NEW_SCENE
    form.new_scene_key = result.scene_key
    form.new_scene_label = result.scene_label
  }
  Object.assign(touched, { task_label: true, scene: true, task_type: true, key: true, label: true })
  genConflict.value = props.existing.some(
    (s) => s.scene_key === result.scene_key && s.task_type === result.task_type,
  )
  validate()
}

// 规则生成：data.rules 原样写入，不 trim、不加标题、不套模板。
function onRulesGenerated(rules: string) { form.rules = rules }

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') { emit('close'); return }
  if (e.key !== 'Tab' || !modalRef.value) return
  const nodes = modalRef.value.querySelectorAll<HTMLElement>(
    'button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled)',
  )
  if (!nodes.length) return
  const first = nodes[0]
  const last = nodes[nodes.length - 1]
  if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus() }
  else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus() }
}

onMounted(async () => {
  previousFocus = document.activeElement as HTMLElement
  if (props.scene) {
    Object.assign(form, {
      task_label: props.scene.task_label, task_type: props.scene.task_type,
      scene_choice: props.scene.scene_key, rules: props.scene.rules,
      sort_order: props.scene.sort_order, show_in_workbench: props.scene.show_in_workbench,
    })
  } else {
    form.sort_order = defaultSortOrder()
    form.show_in_workbench = true
    const raw = localStorage.getItem(DRAFT_KEY)
    if (raw) {
      try {
        const draft = JSON.parse(raw) as Record<string, unknown>
        for (const key of Object.keys(form) as Array<keyof typeof form>) {
          const value = draft[key]
          if (typeof value === typeof form[key]) (form as unknown as Record<string, unknown>)[key] = value
        }
      } catch { localStorage.removeItem(DRAFT_KEY) }
    }
  }
  validate()
  await nextTick()
  firstRef.value?.focus()
})
onUnmounted(() => previousFocus?.focus())
</script>

<template>
  <Teleport to="body">
    <div class="modal-backdrop" @click.self="emit('close')" @keydown="onKeydown">
      <div ref="modalRef" class="modal" role="dialog" aria-modal="true" aria-labelledby="scene-form-title" tabindex="-1">
        <div class="modal-head">
          <h2 id="scene-form-title" class="modal-title">{{ creating ? '新增组合' : '编辑组合' }}</h2>
          <button class="icon-btn" aria-label="关闭弹窗" @click="emit('close')"><X :size="20" /></button>
        </div>
        <form class="modal-body" @submit.prevent="save">
          <div v-if="saveError" class="banner banner-error" role="alert"><AlertCircle :size="16" />{{ saveError }}</div>

          <GenerateScenePanel v-if="creating" @generated="onSceneGenerated"
            @generating-change="genBusy = $event" @goto-models="onGotoModels" />

          <div v-if="genConflict" class="banner banner-warn" role="status">
            <AlertCircle :size="16" aria-hidden="true" />
            <span>已存在同名组合，请修改任务类型标识后再保存。</span>
          </div>

          <div class="field">
            <label class="field-label" for="combo-name">组合名称</label>
            <input id="combo-name" ref="firstRef" v-model="form.task_label" class="input"
              :class="{ invalid: touched.task_label && errors.task_label }" placeholder="例如：代码审查" @blur="touched.task_label = true" />
            <span v-if="touched.task_label && errors.task_label" class="field-error"><AlertCircle :size="16" />{{ errors.task_label }}</span>
          </div>

          <div class="field">
            <label class="field-label" for="combo-scene">场景</label>
            <select id="combo-scene" v-model="form.scene_choice" class="select" :disabled="!creating"
              :class="{ invalid: touched.scene && errors.scene }" @blur="touched.scene = true">
              <option v-for="g in sceneGroups" :key="g.key" :value="g.key">{{ g.label }}（{{ g.key }}）</option>
              <option v-if="creating" :value="NEW_SCENE">+ 新建场景…</option>
            </select>
            <span v-if="touched.scene && errors.scene" class="field-error"><AlertCircle :size="16" />{{ errors.scene }}</span>
            <span v-if="!creating" class="field-hint">改场景或任务标识会变成新组合，请改用「新增组合」。</span>
            <div v-if="creating && form.scene_choice === NEW_SCENE" class="field-row new-scene">
              <div class="field">
                <label class="field-label" for="new-scene-key">场景标识</label>
                <input id="new-scene-key" v-model="form.new_scene_key" class="input"
                  :class="{ invalid: touched.key && errors.new_scene_key }" placeholder="development" @blur="touched.key = true" />
                <span v-if="touched.key && errors.new_scene_key" class="field-error"><AlertCircle :size="16" />{{ errors.new_scene_key }}</span>
              </div>
              <div class="field">
                <label class="field-label" for="new-scene-label">场景名称</label>
                <input id="new-scene-label" v-model="form.new_scene_label" class="input"
                  :class="{ invalid: touched.label && errors.new_scene_label }" placeholder="开发" @blur="touched.label = true" />
                <span v-if="touched.label && errors.new_scene_label" class="field-error"><AlertCircle :size="16" />{{ errors.new_scene_label }}</span>
              </div>
            </div>
          </div>

          <div class="field">
            <label class="field-label" for="combo-task">任务类型标识</label>
            <input id="combo-task" v-model="form.task_type" class="input" :disabled="!creating"
              :class="{ invalid: touched.task_type && errors.task_type }" placeholder="code_review" @blur="touched.task_type = true" />
            <span v-if="touched.task_type && errors.task_type" class="field-error"><AlertCircle :size="16" />{{ errors.task_type }}</span>
            <span class="field-hint">小写字母开头，可用小写字母、数字与下划线。</span>
          </div>

          <GenerateRulesPanel v-if="!creating" :context="{
            scene_key: form.scene_choice, task_type: form.task_type,
            scene_label: sceneLabel(), task_label: form.task_label,
          }" @generated="onRulesGenerated" @generating-change="genBusy = $event"
            @goto-models="onGotoModels" />

          <SceneDisplayFields v-model:sort-order="form.sort_order" v-model:show-in-workbench="form.show_in_workbench"
            :sort-invalid="touched.sort_order && Boolean(errors.sort_order)"
            :sort-error="errors.sort_order" sort-label="排序值" collapsible
            summary="更多设置（排序与工作台显示）"
            hint="新增默认显示且排在最前；关闭后仅隐藏于工作台"
            @blur="touched.sort_order = true" />

          <div class="field">
            <label class="field-label" for="combo-rules">工作规则（可后补）</label>
            <textarea id="combo-rules" v-model="form.rules" class="textarea rule-editor" spellcheck="false"
              :class="{ invalid: overLimit }" placeholder="留空即使用内置默认规则集" />
            <span class="field-hint">内容不做格式限制，可自由编辑；留空即使用内置默认规则集。</span>
            <div class="counter-row">
              <span v-if="overLimit" class="field-error"><AlertCircle :size="16" />已超出 {{ charCount - MAX_RULES_CHARS }} 字，请精简</span>
              <span class="counter num" :class="{ over: overLimit }">已输入 {{ charCount }} 字</span>
            </div>
          </div>

          <div class="modal-foot">
            <button type="button" class="btn" @click="emit('close')">取消</button>
            <button type="submit" class="btn btn-primary" :disabled="!canSave">{{ saving ? '保存中…' : '保存组合' }}</button>
          </div>
        </form>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.new-scene { padding-top: var(--space-sm); }
.rule-editor { font-family: var(--font-sans); font-size: var(--fs-body); line-height: var(--lh-body); white-space: pre-wrap; min-height: 240px; }
.counter-row { display: flex; align-items: center; justify-content: space-between; gap: var(--space-md); flex-wrap: wrap; }
.counter { font-size: var(--fs-small); color: var(--muted); } .counter.over { color: var(--danger-ink); }
</style>
