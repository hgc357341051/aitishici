<script setup lang="ts">
// 批量操作条：选择计数、全选/清空、启用/禁用/归类/删除；busy 时整条锁定。
import { LoaderCircle, Power, PowerOff, FolderInput, Trash2, X } from 'lucide-vue-next'

defineProps<{ count: number; total: number; allSelected: boolean; busy: boolean }>()
const emit = defineEmits<{
  selectAll: []
  clear: []
  enable: []
  disable: []
  group: []
  delete: []
}>()
</script>

<template>
  <div class="bulk-bar" :class="{ active: count > 0, busy }" role="group" aria-label="批量操作">
    <div class="bulk-left">
      <span class="bulk-count">已选 <strong>{{ count }}</strong> <span class="muted">/ {{ total }}</span></span>
      <button type="button" class="link-btn" :disabled="busy" @click="emit('selectAll')">{{ allSelected ? '取消全选' : '全选当前' }}</button>
      <button type="button" class="link-btn" :disabled="busy || !count" @click="emit('clear')"><X :size="14" />清空</button>
      <span v-if="busy" class="bulk-busy"><LoaderCircle :size="14" class="spin" aria-hidden="true" />处理中…</span>
    </div>
    <div class="bulk-actions">
      <button type="button" class="btn btn-sm" :disabled="busy || !count" @click="emit('enable')"><Power :size="16" />启用</button>
      <button type="button" class="btn btn-sm" :disabled="busy || !count" @click="emit('disable')"><PowerOff :size="16" />停用</button>
      <button type="button" class="btn btn-sm" :disabled="busy || !count" @click="emit('group')"><FolderInput :size="16" />归入分组</button>
      <button type="button" class="btn btn-sm btn-danger" :disabled="busy || !count" @click="emit('delete')"><Trash2 :size="16" />删除</button>
    </div>
  </div>
</template>

<style scoped>
.bulk-bar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--space-md); padding: var(--space-sm) var(--space-md); border: 1px solid var(--border); border-radius: var(--rounded-md); background: var(--raised); margin-bottom: var(--space-md); }
.bulk-bar.active { border-color: var(--accent); background: var(--info-bg); }
.bulk-left, .bulk-actions { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-sm); }
.bulk-count { font-size: var(--fs-small); color: var(--ink); white-space: nowrap; }
.bulk-count strong { font-weight: var(--fw-medium); color: var(--info-ink); font-variant-numeric: tabular-nums; }
.link-btn { display: inline-flex; align-items: center; gap: 2px; padding: 2px var(--space-xs); border: 0; background: transparent; color: var(--info-ink); font-size: var(--fs-small); }
.link-btn:hover { text-decoration: underline; }
.bulk-busy { display: inline-flex; align-items: center; gap: var(--space-xs); font-size: var(--fs-small); color: var(--muted); }
.spin { animation: spin 300ms linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
</style>
