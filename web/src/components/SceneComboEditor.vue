<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { AlertCircle, CheckCircle2, LoaderCircle, Pencil } from 'lucide-vue-next'
import { api } from '../api/client'
import { MAX_RULES_CHARS, SCENE_SORT_ORDER_MAX, SCENE_SORT_ORDER_MIN } from '../api/types'
import type { Scene } from '../api/types'
import GenerateRulesPanel from './GenerateRulesPanel.vue'
import SceneDisplayFields from './SceneDisplayFields.vue'

// 单个组合的右侧编辑器：规则、排序值与工作台显示开关一次保存，口径与列表行开关一致。
const props = defineProps<{ scene: Scene }>()
const emit = defineEmits<{ saved: []; 'rules-generated': []; edit: []; 'goto-models': [] }>()

const rules = ref('')
const sortOrder = ref(0)
const showInWorkbench = ref(true)
const saving = ref(false)
const saveError = ref('')
const savedMark = ref(false)
const genBusy = ref(false)

function reset() {
  rules.value = props.scene.rules
  sortOrder.value = props.scene.sort_order
  showInWorkbench.value = props.scene.show_in_workbench
  savedMark.value = false
  saveError.value = ''
}
watch(() => props.scene.id, reset, { immediate: true })
// 列表行开关或外部保存导致同一组合字段变化时同步编辑器，不清除「已保存」标记。
watch(() => [props.scene.rules, props.scene.sort_order, props.scene.show_in_workbench], () => {
  rules.value = props.scene.rules
  sortOrder.value = props.scene.sort_order
  showInWorkbench.value = props.scene.show_in_workbench
})

const charCount = computed(() => rules.value.length)
const overLimit = computed(() => charCount.value > MAX_RULES_CHARS)
const nearLimit = computed(() => charCount.value >= MAX_RULES_CHARS * 0.9)
const sortInvalid = computed(() => !Number.isInteger(sortOrder.value)
  || sortOrder.value < SCENE_SORT_ORDER_MIN || sortOrder.value > SCENE_SORT_ORDER_MAX)
const dirty = computed(() => rules.value !== props.scene.rules
  || sortOrder.value !== props.scene.sort_order
  || showInWorkbench.value !== props.scene.show_in_workbench)
const canSave = computed(() => dirty.value && !saving.value && !genBusy.value
  && !overLimit.value && !sortInvalid.value)

async function saveCombo() {
  if (!canSave.value) return
  saving.value = true
  saveError.value = ''
  savedMark.value = false
  try {
    await api.updateScene(props.scene.id, {
      rules: rules.value, sort_order: sortOrder.value, show_in_workbench: showInWorkbench.value,
    })
    savedMark.value = true
    emit('saved')
  } catch (e) {
    saveError.value = e instanceof Error ? e.message : '保存失败'
  } finally { saving.value = false }
}

function onRulesGenerated(text: string) {
  rules.value = text
  savedMark.value = false
  saveError.value = ''
  emit('rules-generated')
}
</script>

<template>
  <div class="editor-col">
    <div class="editor-head">
      <div>
        <div class="editor-title">{{ scene.task_label }}</div>
        <span class="field-hint mono">{{ scene.scene_key }} / {{ scene.task_type }}</span>
      </div>
      <span v-if="savedMark" class="saved"><CheckCircle2 :size="16" aria-hidden="true" />已保存</span>
    </div>
    <SceneDisplayFields v-model:sort-order="sortOrder" v-model:show-in-workbench="showInWorkbench"
      :sort-invalid="sortInvalid" />
    <GenerateRulesPanel :context="{ scene_key: scene.scene_key, task_type: scene.task_type, scene_label: scene.scene_label, task_label: scene.task_label }"
      @generated="onRulesGenerated" @generating-change="genBusy = $event" @goto-models="emit('goto-models')" />
    <div class="field">
      <label class="field-label" for="rules-editor">增强器工作规则</label>
      <textarea id="rules-editor" v-model="rules" class="textarea rule-editor" spellcheck="false" :class="{ invalid: overLimit }" />
      <span class="field-hint">内容不做格式限制，可自由编辑；留空即回落内置默认规则集。</span>
      <div class="counter-row">
        <span v-if="overLimit" class="field-error"><AlertCircle :size="16" />已超出 {{ charCount - MAX_RULES_CHARS }} 字，请精简</span>
        <span v-else class="field-hint">修改后点保存组合才会落盘</span>
        <span class="counter num" :class="{ warn: nearLimit, over: overLimit }">已输入 {{ charCount }} 字</span>
      </div>
    </div>
    <div v-if="saveError" class="banner banner-error" role="alert"><AlertCircle :size="16" />{{ saveError }}</div>
    <div class="editor-foot">
      <button class="btn btn-sm" @click="emit('edit')"><Pencil :size="16" aria-hidden="true" />改名称</button>
      <button class="btn btn-primary" :disabled="!canSave" @click="saveCombo">
        <LoaderCircle v-if="saving" :size="16" class="spin" aria-hidden="true" />
        {{ saving ? '保存中…' : '保存组合' }}
      </button>
    </div>
  </div>
</template>

<style scoped>
.editor-col { background: var(--surface); border: 1px solid var(--border); border-radius: var(--rounded-md); padding: var(--space-lg); display: flex; flex-direction: column; gap: var(--space-lg); }
.editor-head { display: flex; align-items: center; justify-content: space-between; gap: var(--space-md); }
.editor-title { font-size: var(--fs-body); font-weight: var(--fw-medium); }
.saved { display: inline-flex; align-items: center; gap: var(--space-xs); font-size: var(--fs-small); color: var(--success-ink); }
.rule-editor { font-family: var(--font-sans); font-size: var(--fs-body); line-height: var(--lh-body); white-space: pre-wrap; min-height: 280px; }
.counter-row { display: flex; align-items: center; justify-content: space-between; gap: var(--space-md); flex-wrap: wrap; }
.counter { font-size: var(--fs-small); color: var(--muted); }
.counter.warn { color: var(--warning-ink); }
.counter.over { color: var(--danger-ink); }
.editor-foot { display: flex; align-items: center; justify-content: flex-end; gap: var(--space-md); }
.spin { animation: spin 300ms linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
</style>
