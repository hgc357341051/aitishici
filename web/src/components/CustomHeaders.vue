<script setup lang="ts">
import { AlertCircle, Plus, X } from 'lucide-vue-next'
import { MAX_CUSTOM_HEADERS } from '../api/types'

type Header = { key: string; value: string }
// v-model 传数组；父级 form.custom_headers 是同一 reactive 数组，行内字段直接 v-model。
const headers = defineModel<Header[]>({ required: true })

function add() {
  if (headers.value.length < MAX_CUSTOM_HEADERS) headers.value = [...headers.value, { key: '', value: '' }]
}
function removeAt(i: number) {
  headers.value = headers.value.filter((_, n) => n !== i)
}
function error(h: Header, i: number): string {
  const key = h.key.trim()
  if (!key) return h.value ? '请填写 Header 名' : ''
  if (!/^[A-Za-z0-9-]+$/.test(key)) return 'Header 名只允许字母、数字和连字符'
  if (['authorization', 'host', 'content-length'].includes(key.toLowerCase())) return '该 Header 名被禁止'
  if (headers.value.slice(0, i).some((o) => o.key.trim() === key)) return 'Header 名重复'
  return ''
}
</script>

<template>
  <div class="field">
    <div class="header-line">
      <span class="field-label">自定义 Header（≤{{ MAX_CUSTOM_HEADERS }}）</span>
      <button type="button" class="btn btn-sm" :disabled="headers.length >= MAX_CUSTOM_HEADERS" @click="add">
        <Plus :size="16" aria-hidden="true" />添加
      </button>
    </div>
    <div v-for="(h, i) in headers" :key="i" class="header-block">
      <div class="header-row">
        <label class="header-cell">
          <span class="field-label">Header {{ i + 1 }} 名称</span>
          <input v-model="h.key" class="input" placeholder="Header 名" />
        </label>
        <label class="header-cell">
          <span class="field-label">Header {{ i + 1 }} 值</span>
          <input v-model="h.value" class="input" placeholder="值" />
        </label>
        <button type="button" class="icon-btn" :aria-label="`删除 Header ${i + 1}`" @click="removeAt(i)"><X :size="16" /></button>
      </div>
      <span v-if="error(h, i)" class="field-error"><AlertCircle :size="16" />{{ error(h, i) }}</span>
    </div>
  </div>
</template>

<style scoped>
.header-line { display: flex; align-items: center; justify-content: space-between; }
.header-row { display: flex; align-items: flex-end; gap: var(--space-md); }
.header-cell { flex: 1 1 0; min-width: 0; display: flex; flex-direction: column; gap: var(--space-xs); }
.header-block { display: flex; flex-direction: column; gap: var(--space-xs); }
@media (max-width: 640px) { .header-row { flex-wrap: wrap; } }
</style>
