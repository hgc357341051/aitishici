<script setup lang="ts">
import { ref } from 'vue'
import { AlertCircle } from 'lucide-vue-next'

// 两个单选项：默认「只补回缺失内置项」（非破坏性）；「全量重置」需再勾确认，
// 并把会删掉的自建项数量 N 写在确认文案里（DESIGN §19.4）。
const props = defineProps<{
  missingCount: number
  customCount: number
  busy: boolean
  error: string
}>()
const emit = defineEmits<{ close: []; confirm: [mode: 'missing' | 'all'] }>()
const mode = ref<'missing' | 'all'>('missing')
const ack = ref(false)

function submit() {
  if (props.busy) return
  if (mode.value === 'missing' && props.missingCount === 0) return
  if (mode.value === 'all' && !ack.value) return
  emit('confirm', mode.value)
}
</script>

<template>
  <Teleport to="body">
    <div class="modal-backdrop" @click.self="emit('close')" @keydown.esc="emit('close')">
      <div class="modal modal-sm" role="alertdialog" aria-modal="true" aria-labelledby="restore-title">
        <div class="modal-head"><h2 id="restore-title" class="modal-title">恢复内置默认</h2></div>
        <div class="modal-body">
          <p class="field-hint">两项的后果不同，请看清楚再确认。</p>
          <fieldset class="choices">
            <legend class="field-label">恢复范围</legend>
            <label class="choice">
              <input v-model="mode" type="radio" value="missing" :disabled="busy || missingCount === 0" />
              <span>
                <strong>只补回缺失内置项</strong>
                <small>非破坏性：保留你改过的规则与全部自建组合。当前缺 {{ missingCount }} 项。</small>
              </span>
            </label>
            <p v-if="missingCount === 0" class="field-hint">内置项已齐全，无需补回。</p>
            <label class="choice">
              <input v-model="mode" type="radio" value="all" :disabled="busy" />
              <span>
                <strong>全部重置为内置默认</strong>
                <small>会删除自建组合与全部自定义规则，回到首次安装的内置规则集。</small>
              </span>
            </label>
          </fieldset>
          <label v-if="mode === 'all'" class="choice ack">
            <input v-model="ack" type="checkbox" :disabled="busy" />
            <span>我知道这会删除我自建的 {{ customCount }} 个组合</span>
          </label>
          <div v-if="error" class="banner banner-error" role="alert"><AlertCircle :size="16" />{{ error }}</div>
        </div>
        <div class="modal-foot">
          <button class="btn" :disabled="busy" @click="emit('close')">取消</button>
          <button
            class="btn btn-primary"
            :disabled="busy || (mode === 'missing' && missingCount === 0) || (mode === 'all' && !ack)"
            @click="submit"
          >{{ busy ? '处理中…' : '确认恢复' }}</button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.choices { margin: 0; padding: 0; border: 0; display: flex; flex-direction: column; gap: var(--space-md); }
.choices legend { padding: 0; }
.choice { display: flex; align-items: flex-start; gap: var(--space-sm); min-height: 44px; font-size: var(--fs-body); }
.choice strong { font-weight: var(--fw-medium); }
.choice small { display: block; font-size: var(--fs-small); color: var(--muted); line-height: var(--lh-caption); }
.choice.ack { font-size: var(--fs-small); }
</style>
