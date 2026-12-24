<script setup lang="ts">
// 模型目录浮层：按模式分化——pick（编辑态单选回填）/ import（新增态勾选「待导入清单」）。
// 勾选是纯本地选择态，绝不产生写请求；导入由 ModelForm 的「保存」统一提交。
import { computed } from 'vue'
import { AlertCircle } from 'lucide-vue-next'
import type { ModelCatalogState } from '../composables/useModelCatalog'
import { useAppStore } from '../stores/app'

const props = defineProps<{
  mode: 'import' | 'pick'
  catalog: ModelCatalogState
  options: Array<{ value: string; label: string }>
  baseUrl?: string
  checkedIds?: Set<string>
  checkedCount?: number
}>()
const emit = defineEmits<{
  pick: [value: string]
  toggle: [id: string]
  'set-checked': [ids: string[]]
  locate: [id: string]
}>()
const store = useAppStore()
// 已配置过的 (base_url, model_name) 禁勾并标注「已添加」；与后端 configKey 同规则。
const normalize = (u: string) => u.trim().replace(/\/+$/, '')
const addedMap = computed(() => {
  const map: Record<string, string> = {}
  for (const m of store.models) {
    if (normalize(m.base_url) === normalize(props.baseUrl ?? '')) map[m.model_name] = m.id
  }
  return map
})
const selectable = computed(() => props.options.map((o) => o.value).filter((id) => !addedMap.value[id]))
const allChecked = computed(() => selectable.value.length > 0
  && selectable.value.every((id) => props.checkedIds?.has(id)))
</script>

<template>
  <!-- 编辑态：单选回填。 -->
  <div v-if="mode === 'pick' && options.length" class="catalog-pop">
    <button v-for="o in options" :key="o.value" type="button" class="catalog-item" @click="emit('pick', o.value)">
      <span class="truncate">{{ o.label }}</span>
    </button>
  </div>
  <!-- 新增态：勾选待导入清单，无提交按钮。 -->
  <div v-else-if="mode === 'import' && options.length" class="catalog-pop">
    <div class="catalog-head">
      <span class="field-hint">待导入勾选（{{ checkedCount ?? 0 }}/{{ selectable.length }}）</span>
      <button type="button" class="btn btn-sm" :disabled="!selectable.length" @click="emit('set-checked', allChecked ? [] : selectable)">{{ allChecked ? '清空' : '全选' }}</button>
    </div>
    <label v-for="o in options" :key="o.value" class="catalog-item catalog-check" :class="{ 'is-added': addedMap[o.value] }">
      <input type="checkbox" :checked="checkedIds?.has(o.value)" :disabled="Boolean(addedMap[o.value])" @change="emit('toggle', o.value)" />
      <span class="truncate">{{ o.label }}</span>
      <button v-if="addedMap[o.value]" type="button" class="added-tag" @click.prevent.stop="emit('locate', addedMap[o.value])">已添加 · 定位</button>
    </label>
    <div class="catalog-foot field-hint">勾选后配置下方高级选项，点底部「保存并导入」生效。</div>
  </div>
  <div v-else-if="catalog.status.value === 'ready'" class="catalog-pop catalog-empty">
    <span class="field-hint">{{ catalog.message.value || '上游未返回模型，请手输' }}</span>
  </div>
  <div v-else-if="catalog.status.value === 'error'" class="catalog-pop catalog-empty">
    <span class="field-error"><AlertCircle :size="16" />{{ catalog.message.value }}</span>
  </div>
</template>

<style scoped>
.catalog-pop { position: absolute; top: calc(100% + 4px); left: 0; right: 0; z-index: 10; max-height: 240px; overflow-y: auto; background: var(--surface); border: 1px solid var(--border); border-radius: var(--rounded-sm); box-shadow: 0 4px 12px rgba(0,0,0,0.08); }
.catalog-item { display: flex; width: 100%; min-height: 40px; align-items: center; padding: 0 var(--space-md); border: 0; background: transparent; color: inherit; text-align: left; font-size: var(--fs-body); }
.catalog-item:hover { background: var(--info-bg); color: var(--info-ink); }
.catalog-empty { padding: var(--space-md); }
.catalog-head { display: flex; align-items: center; justify-content: space-between; gap: var(--space-md); padding: var(--space-sm) var(--space-md); border-bottom: 1px solid var(--border); position: sticky; top: 0; background: var(--surface); }
.catalog-check { gap: var(--space-sm); cursor: pointer; }
.catalog-check:hover { background: var(--info-bg); color: var(--info-ink); }
.is-added { opacity: 0.7; }
.added-tag { margin-left: auto; border: 0; background: transparent; color: var(--info-ink); font-size: var(--fs-small); white-space: nowrap; cursor: pointer; }
.catalog-foot { padding: var(--space-sm) var(--space-md); border-top: 1px solid var(--border); position: sticky; bottom: 0; background: var(--surface); }
</style>
