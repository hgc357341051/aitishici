<script setup lang="ts">
import { useId } from 'vue'

// 原生 fieldset + radio 段控：5 个选项一次可见、Tab 进组一次、方向键切换（DESIGN §22.3）。
// 档位数值来自 api/types.ts（openapi.yaml ModelWrite），0 = 使用提供商默认值。
const props = defineProps<{
  label: string
  tiers: readonly number[]
  modelValue: number
}>()
const emit = defineEmits<{ 'update:modelValue': [value: number] }>()
const groupName = useId()

function text(t: number) {
  return t === 0 ? '使用提供商默认值' : `${t / 1024}K`
}
</script>

<template>
  <fieldset class="tier">
    <legend class="field-label">{{ label }}</legend>
    <div class="seg-grid">
      <label
        v-for="t in props.tiers"
        :key="t"
        class="seg"
        :class="{ chosen: props.modelValue === t, concrete: t !== 0 && props.modelValue === t }"
      >
        <input
          type="radio"
          :name="groupName"
          :value="t"
          :checked="props.modelValue === t"
          @change="emit('update:modelValue', t)"
        />
        <span>{{ text(t) }}</span>
      </label>
    </div>
  </fieldset>
</template>

<style scoped>
.tier { border: 0; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-sm); }
.tier legend { padding: 0; }
.seg-grid { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: var(--space-xs); }
.seg {
  position: relative; display: flex; align-items: center; justify-content: center;
  min-height: 44px; padding: var(--space-xs) var(--space-sm);
  background: var(--surface); color: var(--ink);
  border: 1px solid var(--border); border-radius: var(--rounded-sm);
  font-size: var(--fs-small); font-weight: var(--fw-regular); text-align: center;
  transition: background-color var(--motion-fast) var(--ease), color var(--motion-fast) var(--ease), border-color var(--motion-fast) var(--ease);
}
.seg input { position: absolute; inset: 0; width: 100%; height: 100%; margin: 0; opacity: 0; cursor: pointer; }
.seg:hover { background: var(--raised); }
/* 选中态用语义底，不用 accent 实心；accent 留给保存按钮与焦点环。 */
.seg.chosen { background: var(--info-bg); color: var(--info-ink); font-weight: var(--fw-medium); }
.seg.concrete { border-color: var(--accent); }
.seg input:focus-visible { outline: 2px solid var(--focus-ring); outline-offset: 2px; }
/* 窄屏 5 段换 2 行网格，不降级成 select（同一控件不许两套交互模型）。 */
@media (max-width: 640px) { .seg-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
</style>
