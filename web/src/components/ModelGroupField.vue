<script setup lang="ts">
// 分组选择：新建/编辑模型与批量导入共用，空值表示未分组。
import type { ModelGroup } from '../api/types'
defineProps<{ modelValue: string; groups: ModelGroup[]; importCount?: number }>()
defineEmits<{ 'update:modelValue': [value: string] }>()
</script>

<template>
  <div class="field">
    <label class="field-label" for="model-group">⑥ 分组（可选）</label>
    <select id="model-group" :value="modelValue" class="select" @change="$emit('update:modelValue', ($event.target as HTMLSelectElement).value)">
      <option value="">未分组</option>
      <option v-for="g in groups" :key="g.id" :value="g.id">{{ g.name }}</option>
    </select>
    <span v-if="importCount" class="field-hint">以下高级配置将应用于本次勾选的 {{ importCount }} 个模型。</span>
  </div>
</template>
