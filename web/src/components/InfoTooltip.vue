<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, useId, watch } from 'vue'
import { Info } from 'lucide-vue-next'

// button 触发（非 title 属性）：hover + focus 展开、点击展开/收起（触屏等价）、
// Esc / 点外部关闭；portal 到 body 避开弹窗 overflow:auto 的裁剪（DESIGN §22.4）。
const props = defineProps<{ text: string; label?: string }>()
const triggerRef = ref<HTMLButtonElement | null>(null)
const bubbleRef = ref<HTMLDivElement | null>(null)
const hoverOpen = ref(false)
const clickOpen = ref(false)
const open = computed(() => hoverOpen.value || clickOpen.value)
const bubbleId = `tip-${useId()}`
const pos = ref({ left: 0, top: 0 })

async function place() {
  await nextTick()
  const trigger = triggerRef.value
  const bubble = bubbleRef.value
  if (!trigger || !bubble) return
  const r = trigger.getBoundingClientRect()
  const w = bubble.offsetWidth
  const h = bubble.offsetHeight
  const gutter = 8
  let left = r.left
  let top = r.bottom + gutter
  // 贴右 / 下边缘时向左 / 上翻转，Math.max 保证翻转有终态、不振荡。
  if (left + w > window.innerWidth - gutter) left = Math.max(gutter, window.innerWidth - w - gutter)
  if (top + h > window.innerHeight - gutter) top = Math.max(gutter, r.top - h - gutter)
  pos.value = { left, top }
}
watch(open, (v) => { if (v) place() })

function enter() { hoverOpen.value = true }
function leave() { hoverOpen.value = false }
function toggle() { clickOpen.value = !clickOpen.value }
function closeAll() { hoverOpen.value = false; clickOpen.value = false }

function onDocClick(e: MouseEvent) {
  if (!open.value) return
  const target = e.target as Node
  if (triggerRef.value?.contains(target) || bubbleRef.value?.contains(target)) return
  closeAll()
}
function onKey(e: KeyboardEvent) { if (e.key === 'Escape') closeAll() }

onMounted(() => {
  document.addEventListener('click', onDocClick)
  document.addEventListener('keydown', onKey)
  window.addEventListener('resize', closeAll)
})
onUnmounted(() => {
  document.removeEventListener('click', onDocClick)
  document.removeEventListener('keydown', onKey)
  window.removeEventListener('resize', closeAll)
})
</script>

<template>
  <span class="tip-wrap">
    <button
      ref="triggerRef"
      type="button"
      class="tip-trigger"
      :aria-label="props.label ?? '查看说明'"
      :aria-describedby="bubbleId"
      :aria-expanded="open"
      @mouseenter="enter"
      @mouseleave="leave"
      @focus="enter"
      @blur="leave"
      @click="toggle"
      @keydown.esc="closeAll"
    >
      <Info :size="16" aria-hidden="true" />
    </button>
    <Teleport to="body">
      <div
        v-show="open"
        :id="bubbleId"
        ref="bubbleRef"
        class="tip-bubble"
        role="tooltip"
        :style="{ left: `${pos.left}px`, top: `${pos.top}px` }"
      >{{ props.text }}</div>
    </Teleport>
  </span>
</template>

<style scoped>
.tip-wrap { display: inline-flex; }
.tip-trigger {
  display: inline-grid; place-items: center; width: 44px; height: 44px;
  border: 0; border-radius: var(--rounded-sm); background: transparent; color: var(--muted);
  transition: background-color var(--motion-fast) var(--ease), color var(--motion-fast) var(--ease);
}
.tip-trigger:hover { background: var(--raised); color: var(--ink); }
.tip-bubble {
  position: fixed; z-index: 300; max-width: min(32ch, 100%);
  padding: var(--space-md); background: var(--surface); color: var(--ink);
  border: 1px solid var(--border); border-radius: var(--rounded-sm);
  font-size: var(--fs-small); line-height: var(--lh-caption);
}
</style>
