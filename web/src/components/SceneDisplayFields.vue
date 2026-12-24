<script setup lang="ts">
import { useId } from 'vue'
import { AlertCircle } from 'lucide-vue-next'
import { SCENE_SORT_ORDER_MAX, SCENE_SORT_ORDER_MIN } from '../api/types'

// 场景与模板列表、新增/编辑弹窗共用的排序与显示开关字段，保持交互与校验口径一致。
defineProps<{
  sortOrder: number
  showInWorkbench: boolean
  sortInvalid?: boolean
  sortError?: string
  sortLabel?: string
  hint?: string
  collapsible?: boolean
  summary?: string
}>()
const emit = defineEmits<{
  'update:sortOrder': [value: number]
  'update:showInWorkbench': [value: boolean]
  blur: []
}>()
const sortId = useId()
const visibleId = useId()
</script>

<template>
  <component :is="collapsible ? 'details' : 'div'"
    :class="collapsible ? 'more-settings' : 'field-row display-fields'">
    <summary v-if="collapsible">{{ summary ?? '更多设置' }}</summary>
    <div class="field-row display-fields">
      <div class="field">
        <label class="field-label" :for="sortId">{{ sortLabel ?? '工作台排序值' }}</label>
        <input :id="sortId" type="number" class="input" :value="sortOrder"
          :min="SCENE_SORT_ORDER_MIN" :max="SCENE_SORT_ORDER_MAX" step="1"
          :class="{ invalid: sortInvalid }"
          @input="emit('update:sortOrder', ($event.target as HTMLInputElement).valueAsNumber)"
          @blur="emit('blur')" />
        <span v-if="sortInvalid" class="field-error"><AlertCircle :size="16" />{{ sortError ?? `需为 ${SCENE_SORT_ORDER_MIN}–${SCENE_SORT_ORDER_MAX} 整数` }}</span>
        <span v-else class="field-hint">降序展示，数字越大越靠前</span>
      </div>
      <div class="field">
        <span class="field-label">显示开关</span>
        <label class="check toggle-check" :for="visibleId">
          <input :id="visibleId" type="checkbox" :checked="showInWorkbench"
            @change="emit('update:showInWorkbench', ($event.target as HTMLInputElement).checked)" />
          在增强工作台显示
        </label>
        <span class="field-hint">{{ hint ?? '隐藏仅影响工作台选择器，不删组合、不改历史' }}</span>
      </div>
    </div>
  </component>
</template>

<style scoped>
.display-fields { align-items: end; }
.toggle-check { display: inline-flex; align-items: center; gap: var(--space-sm); min-height: 44px; }
.more-settings { border: 1px solid var(--border); border-radius: var(--rounded-sm); padding: var(--space-sm) var(--space-md); }
.more-settings summary { cursor: pointer; min-height: 44px; display: flex; align-items: center; font-size: var(--fs-small); color: var(--muted); }
.more-settings .display-fields { padding-top: var(--space-sm); }
</style>
