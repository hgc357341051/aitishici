<script setup lang="ts">
import { Eye, EyeOff, Pencil, Trash2 } from 'lucide-vue-next'
import type { Scene } from '../api/types'

// 场景与模板列表行：排序值、工作台显示开关、编辑与删除入口。
defineProps<{ scene: Scene; chosen: boolean; busy: boolean }>()
const emit = defineEmits<{ select: []; toggle: []; edit: []; remove: [] }>()
</script>

<template>
  <div class="combo-row" :class="{ chosen, 'is-hidden': !scene.show_in_workbench }" role="listitem">
    <button class="combo-main" :aria-current="chosen ? 'true' : undefined" @click="emit('select')">
      <span class="combo-name truncate">{{ scene.task_label }}<span v-if="!scene.show_in_workbench" class="hidden-tag">工作台隐藏</span></span>
      <span class="combo-meta field-hint">{{ scene.is_builtin ? '内置' : '自建' }} · 排序 {{ scene.sort_order }} · {{ scene.task_type }} · {{ scene.rules.length }} 字</span>
    </button>
    <div class="row-actions">
      <button class="icon-btn" :disabled="busy"
        :aria-label="`${scene.show_in_workbench ? '在工作台隐藏' : '在工作台显示'}组合 ${scene.task_label}`"
        :aria-pressed="scene.show_in_workbench ? 'true' : 'false'" @click="emit('toggle')">
        <Eye v-if="scene.show_in_workbench" :size="16" /><EyeOff v-else :size="16" />
      </button>
      <button class="icon-btn" :aria-label="`编辑组合 ${scene.task_label}`" @click="emit('edit')"><Pencil :size="16" /></button>
      <button class="icon-btn" :aria-label="`删除组合 ${scene.task_label}`" @click="emit('remove')"><Trash2 :size="16" /></button>
    </div>
  </div>
</template>

<style scoped>
.combo-row { display: flex; align-items: center; gap: var(--space-xs); border-radius: var(--rounded-sm); }
.combo-row.chosen { background: var(--info-bg); color: var(--info-ink); }
.combo-row.is-hidden .combo-name { color: var(--muted); }
.hidden-tag { display: inline-block; margin-left: var(--space-sm); padding: 0 var(--space-xs); border: 1px solid var(--border); border-radius: var(--rounded-sm); font-size: var(--fs-small); font-weight: var(--fw-regular); color: var(--muted); }
.combo-main { flex: 1 1 auto; min-width: 0; min-height: 44px; display: flex; flex-direction: column; align-items: flex-start; justify-content: center; gap: var(--space-xs); padding: var(--space-sm) var(--space-md); border: 0; background: transparent; color: inherit; text-align: left; }
.combo-name { max-width: 100%; font-size: var(--fs-body); }
.combo-meta { font-size: var(--fs-small); }
.row-actions { display: flex; flex: 0 0 auto; }
</style>
