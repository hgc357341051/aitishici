<script setup lang="ts">
// 批量确认弹窗：删除二次确认、归入分组选择；单条归类也复用同一弹窗（ids 长度为 1）。
import { computed, ref, watch } from 'vue'
import { AlertCircle, LoaderCircle } from 'lucide-vue-next'
import type { ModelGroup } from '../api/types'

const props = defineProps<{
  mode: 'none' | 'delete' | 'group'
  count: number
  names: string[]
  groups: ModelGroup[]
  busy: boolean
  error: string
}>()
const emit = defineEmits<{ close: []; confirm: [groupId: string] }>()
const groupId = ref('')
const shownNames = computed(() => props.names.slice(0, 5))
watch(() => props.mode, (m) => { if (m === 'group') groupId.value = '' })
</script>

<template>
  <Teleport to="body">
    <div v-if="mode !== 'none'" class="modal-backdrop" @click.self="emit('close')" @keydown.esc="emit('close')">
      <div class="modal modal-sm" role="alertdialog" aria-modal="true" :aria-labelledby="`batch-${mode}-title`">
        <div class="modal-head">
          <h2 :id="`batch-${mode}-title`" class="modal-title">{{ mode === 'delete' ? '批量删除模型' : '归入分组' }}</h2>
        </div>
        <div class="modal-body">
          <div v-if="error" class="banner banner-error" role="alert"><AlertCircle :size="16" />{{ error }}</div>
          <template v-if="mode === 'delete'">
            <p class="field-hint">将删除选中的 <strong>{{ count }}</strong> 个模型，删除不可恢复；使用它们的历史记录仍保留。</p>
            <ul class="name-list">
              <li v-for="n in shownNames" :key="n" class="mono truncate">{{ n }}</li>
              <li v-if="names.length > shownNames.length" class="muted">等共 {{ count }} 个模型</li>
            </ul>
          </template>
          <template v-else>
            <p class="field-hint">将把选中的 <strong>{{ count }}</strong> 个模型归入指定分组，模型配置与密钥不变。</p>
            <label class="field-label" for="batch-group-select">目标分组</label>
            <select id="batch-group-select" v-model="groupId" class="select" :disabled="busy">
              <option value="">未分组</option>
              <option v-for="g in groups" :key="g.id" :value="g.id">{{ g.name }}</option>
            </select>
          </template>
        </div>
        <div class="modal-foot">
          <button class="btn" :disabled="busy" @click="emit('close')">取消</button>
          <button class="btn" :class="mode === 'delete' ? 'btn-danger' : 'btn-primary'" :disabled="busy" @click="emit('confirm', groupId)">
            <LoaderCircle v-if="busy" :size="16" class="spin" aria-hidden="true" />
            {{ busy ? '处理中…' : mode === 'delete' ? '确认删除' : '确认归类' }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.name-list { margin: 0; padding: var(--space-sm) var(--space-md); border: 1px solid var(--border); border-radius: var(--rounded-sm); background: var(--raised); list-style: none; font-size: var(--fs-small); }
.name-list li { padding: 2px 0; }
.spin { animation: spin 300ms linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
</style>
