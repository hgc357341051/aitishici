<script setup lang="ts">
import { computed } from 'vue'
import {
  AlertCircle, Clipboard, Info, LoaderCircle, RotateCw, Wand2,
} from 'lucide-vue-next'
import type { Elements, EnhanceResult } from '../api/types'
import { useAppStore } from '../stores/app'

type Status = 'idle' | 'running' | 'success' | 'error'
const props = defineProps<{
  status: Status
  streamText: string
  result: EnhanceResult | null
  errorText: string
  fallbackUsed?: boolean
  /** 润色增强输出改写后的提示词正文，不套六要素；为 true 时不显示格式不符警告。 */
  plainText?: boolean
}>()
const emit = defineEmits<{ retry: [] }>()
const store = useAppStore()

const FIELDS: Array<{ key: keyof Elements; label: string }> = [
  { key: 'input_info', label: '① 输入信息' },
  { key: 'goal', label: '② 目标' },
  { key: 'context', label: '③ 上下文' },
  { key: 'constraints', label: '④ 约束条件' },
  { key: 'output_structure', label: '⑤ 输出结构' },
  { key: 'acceptance', label: '⑥ 验收标准' },
]

const displayText = computed(() => props.result?.enhanced || props.streamText)
const hasElements = computed(() => Boolean(props.result)
  && FIELDS.every((f) => (props.result?.elements[f.key] ?? '').trim().length > 0))

async function copy() {
  if (!displayText.value) return
  try {
    await navigator.clipboard.writeText(displayText.value)
    store.showToast('success', '已复制到剪贴板')
  } catch {
    store.showToast('error', '复制失败，请手动选择')
  }
}
</script>

<template>
  <section class="panel result-panel" aria-label="增强结果">
    <div class="panel-head">
      <div class="panel-title">增强结果</div>
      <div class="head-actions">
        <span v-if="status === 'running'" class="running-tag">
          <LoaderCircle :size="16" class="spin" aria-hidden="true" />{{ plainText ? '正在润色…' : '正在补全六要素…' }}
        </span>
        <button v-if="displayText" class="btn btn-sm" @click="copy">
          <Clipboard :size="16" aria-hidden="true" />复制
        </button>
      </div>
    </div>

    <div class="panel-body result-body">
      <div v-if="status === 'running' && !streamText" class="skeleton-wrap" aria-live="polite">
        <div v-for="i in 6" :key="i" class="skeleton skeleton-line" :style="{ width: `${100 - i * 6}%` }" />
      </div>

      <div v-else-if="status === 'error'" class="banner banner-error" role="alert">
        <AlertCircle :size="20" aria-hidden="true" />
        <div class="error-box">
          <span>{{ errorText }}</span>
          <button class="btn btn-sm" @click="emit('retry')">
            <RotateCw :size="16" aria-hidden="true" />手动重试
          </button>
        </div>
      </div>

      <div v-else-if="!displayText" class="empty-state">
        <Wand2 :size="24" aria-hidden="true" />
        <div class="empty-title">等待原始需求</div>
        <p class="empty-desc">{{ plainText ? '在左侧写下需求并选择「润色增强」，点「开始增强」后润色结果会出现在这里。' : '在左侧写下需求并选择场景，点「开始增强」后六要素会逐段出现在这里。' }}</p>
      </div>

      <div v-else>
        <div v-if="fallbackUsed" class="banner banner-info">
          <Info :size="16" aria-hidden="true" />流式未及时返回，已切换为完整输出
        </div>
        <div v-if="result && !hasElements && !plainText" class="banner banner-warn">
          <AlertCircle :size="16" aria-hidden="true" />输出未完全符合六要素格式，已按原文展示
        </div>

        <div v-if="hasElements && result" class="element-list">
          <div v-for="f in FIELDS" :key="f.key" class="element-item">
            <h3 class="element-label">{{ f.label }}</h3>
            <pre class="element-text">{{ result.elements[f.key] }}</pre>
          </div>
        </div>
        <pre v-else class="raw-text" aria-live="polite">{{ displayText }}<span v-if="status === 'running'" class="caret" /></pre>
      </div>
    </div>
  </section>
</template>

<style scoped>
.result-panel { height: 100%; display: flex; flex-direction: column; }
.result-body { flex: 1; overflow: auto; min-height: 360px; }
.head-actions { display: flex; align-items: center; gap: var(--space-md); }
.running-tag { display: inline-flex; align-items: center; gap: var(--space-xs); font-size: var(--fs-small); color: var(--accent); }
.spin { animation: spin 300ms linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
.error-box { display: flex; flex-direction: column; align-items: flex-start; gap: var(--space-md); }
.element-list { display: flex; flex-direction: column; gap: var(--space-xl); }
.element-item { border-top: 1px solid var(--border); padding-top: var(--space-md); }
.element-label { font-size: var(--fs-small); color: var(--muted); font-weight: var(--fw-medium); margin-bottom: var(--space-sm); }
.element-text, .raw-text {
  margin: 0; font-family: var(--font-mono); font-size: var(--fs-body-sm);
  line-height: var(--lh-body); white-space: pre-wrap; word-break: break-word;
}
.caret { display: inline-block; width: 2px; height: 1em; background: var(--accent); vertical-align: text-bottom; animation: blink 300ms step-end infinite; }
@keyframes blink { 50% { opacity: 0; } }
.skeleton-wrap { padding-top: var(--space-xs); }
</style>
