<script setup lang="ts">
// 分组筛选条：只切视图不改数据；计数来自 store 的全量模型派生。
import { Settings2 } from 'lucide-vue-next'
import { ALL_GROUPS, UNGROUPED } from '../api/types'
import type { ModelGroup } from '../api/types'
defineProps<{ groups: ModelGroup[]; active: string; counts: Record<string, number> }>()
defineEmits<{ change: [id: string]; manage: [] }>()
</script>

<template>
  <div class="group-bar" role="group" aria-label="模型分组筛选">
    <button type="button" class="chip" :class="{ active: active === ALL_GROUPS }" @click="$emit('change', ALL_GROUPS)">全部 <span class="chip-num">{{ counts[ALL_GROUPS] ?? 0 }}</span></button>
    <button type="button" class="chip" :class="{ active: active === UNGROUPED }" @click="$emit('change', UNGROUPED)">未分组 <span class="chip-num">{{ counts[UNGROUPED] ?? 0 }}</span></button>
    <button v-for="g in groups" :key="g.id" type="button" class="chip" :class="{ active: active === g.id }" @click="$emit('change', g.id)">
      {{ g.name }} <span class="chip-num">{{ counts[g.id] ?? 0 }}</span>
    </button>
    <button type="button" class="btn btn-sm group-manage" @click="$emit('manage')"><Settings2 :size="16" />管理分组</button>
  </div>
</template>

<style scoped>
.group-bar { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-xs); margin-bottom: var(--space-lg); }
.chip { display: inline-flex; align-items: center; gap: var(--space-xs); padding: 4px 10px; border: 1px solid var(--border); border-radius: var(--rounded-sm); background: var(--surface); color: var(--muted); font-size: var(--fs-small); cursor: pointer; }
.chip:hover { color: var(--info-ink); background: var(--info-bg); }
.chip.active { border-color: var(--primary); color: var(--primary); font-weight: var(--fw-medium); }
.chip-num { opacity: 0.7; }
.group-manage { margin-left: auto; white-space: nowrap; }
</style>
