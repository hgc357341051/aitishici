<script setup lang="ts">
// 单行模型：主信息 / 副信息分层，状态开关、分组标识、连接测试与行内操作。
import { AlertCircle, CheckCircle2, FolderInput, LoaderCircle, Pencil, Trash2 } from 'lucide-vue-next'
import type { Model, TestResult } from '../api/types'

defineProps<{
  model: Model
  groupLabel: string
  selected: boolean
  focused: boolean
  testing: boolean
  switching: boolean
  busy: boolean
  testResult?: TestResult
}>()
const emit = defineEmits<{
  select: []
  toggleEnabled: []
  test: []
  edit: []
  group: []
  delete: []
}>()
</script>

<template>
  <tr :data-model-id="model.id" tabindex="-1" :class="{ selected, focused, off: !model.enabled }">
    <td class="check-cell">
      <input type="checkbox" class="row-check" :checked="selected" :disabled="busy"
        :aria-label="`选择模型 ${model.name}`" @change="emit('select')" />
    </td>
    <td data-label="模型" class="model-main">
      <div class="model-name">{{ model.name }}</div>
      <div class="model-sub">
        <span class="mono truncate model-id">{{ model.model_name }}</span>
        <span class="badge badge-sm">{{ model.protocol === 'anthropic' ? 'Anthropic' : 'OpenAI 兼容' }}</span>
      </div>
    </td>
    <td data-label="状态">
      <div class="status-cell">
        <button type="button" class="switch" :class="{ on: model.enabled }" role="switch"
          :aria-checked="model.enabled" :disabled="busy || switching"
          :aria-label="`${model.enabled ? '停用' : '启用'}模型 ${model.name}`" @click="emit('toggleEnabled')">
          <span class="switch-knob" />
        </button>
        <LoaderCircle v-if="switching" :size="14" class="spin" aria-hidden="true" />
        <span v-else class="status-pill" :class="model.enabled ? 'on' : 'off'">
          <span class="status-dot" />{{ model.enabled ? '已启用' : '已停用' }}
        </span>
      </div>
    </td>
    <td data-label="分组">
      <button type="button" class="group-tag" :disabled="busy" :aria-label="`将 ${model.name} 归入分组`"
        @click="emit('group')">
        <FolderInput :size="14" aria-hidden="true" /><span class="truncate">{{ groupLabel }}</span>
      </button>
    </td>
    <td data-label="接口与密钥" class="endpoint">
      <div class="mono truncate url-line">{{ model.base_url }}</div>
      <div class="endpoint-sub mono truncate">{{ model.api_key_masked }}</div>
    </td>
    <td data-label="超时" class="num timeout-cell">{{ model.timeout_ms }} ms</td>
    <td data-label="连接">
      <div class="test-cell">
        <button class="btn btn-sm" :disabled="testing || busy" @click="emit('test')">
          <LoaderCircle v-if="testing" :size="14" class="spin" aria-hidden="true" />
          {{ testing ? '测试中' : '测试' }}
        </button>
        <div v-if="testResult && !testing" class="test-line" :class="testResult.ok ? 'ok' : 'bad'">
          <CheckCircle2 v-if="testResult.ok" :size="14" aria-hidden="true" />
          <AlertCircle v-else :size="14" aria-hidden="true" />
          <span class="truncate">{{ testResult.ok ? `${testResult.latency_ms ?? 0} ms` : testResult.message }}</span>
        </div>
      </div>
    </td>
    <td data-label="操作">
      <div class="row-actions">
        <button class="icon-btn icon-btn-sm" :disabled="busy" :aria-label="`编辑模型 ${model.name}`" :title="`编辑 ${model.name}`" @click="emit('edit')"><Pencil :size="16" /></button>
        <button class="icon-btn icon-btn-sm" :disabled="busy" :aria-label="`将 ${model.name} 归入分组`" :title="`归入分组`" @click="emit('group')"><FolderInput :size="16" /></button>
        <button class="icon-btn icon-btn-sm danger" :disabled="busy" :aria-label="`删除模型 ${model.name}`" :title="`删除 ${model.name}`" @click="emit('delete')"><Trash2 :size="16" /></button>
      </div>
    </td>
  </tr>
</template>

<style scoped>
.check-cell { width: 36px; padding-right: 0; }
.row-check { width: 16px; height: 16px; accent-color: var(--accent); cursor: pointer; }
.model-main { min-width: 180px; }
.model-name { font-size: var(--fs-body); font-weight: var(--fw-medium); line-height: var(--lh-title); }
.model-sub { display: flex; align-items: center; gap: var(--space-sm); margin-top: 2px; max-width: 260px; }
.model-id { color: var(--muted); }
.badge-sm { padding: 0 var(--space-xs); font-size: var(--fs-small); }
.status-cell { display: flex; align-items: center; gap: var(--space-sm); }
.switch { position: relative; flex: 0 0 auto; width: 36px; height: 20px; padding: 0; border: 1px solid var(--border); border-radius: var(--rounded-xl); background: var(--raised); }
/* 视觉 36×20，隐形外扩把点击区补到 44×44（DESIGN §12）。 */
.switch::before { content: ''; position: absolute; inset: -12px -4px; }
.switch.on { background: var(--accent); border-color: var(--accent); }
.switch-knob { position: absolute; top: 2px; left: 2px; width: 14px; height: 14px; border-radius: 50%; background: var(--surface); transition: transform var(--motion-fast) var(--ease); }
.switch.on .switch-knob { transform: translateX(16px); }
.status-pill { display: inline-flex; align-items: center; gap: var(--space-xs); padding: 2px var(--space-sm); border-radius: var(--rounded-sm); font-size: var(--fs-small); white-space: nowrap; }
.status-pill.on { background: var(--success-bg); color: var(--success-ink); }
.status-pill.off { background: var(--raised); color: var(--muted); }
.status-dot { width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
.group-tag { display: inline-flex; align-items: center; gap: var(--space-xs); max-width: 140px; padding: 2px var(--space-sm); border: 1px solid var(--border); border-radius: var(--rounded-sm); background: var(--surface); color: var(--muted); font-size: var(--fs-small); }
.group-tag:hover { background: var(--info-bg); color: var(--info-ink); border-color: var(--accent); }
.endpoint { min-width: 180px; max-width: 260px; }
.url-line { color: var(--ink); }
.endpoint-sub { margin-top: 2px; color: var(--muted); }
.timeout-cell { white-space: nowrap; color: var(--muted); }
.test-cell { display: flex; flex-direction: column; gap: var(--space-xs); }
.test-line { display: flex; align-items: center; gap: var(--space-xs); font-size: var(--fs-small); max-width: 180px; }
.test-line.ok { color: var(--success-ink); }
.test-line.bad { color: var(--danger-ink); }
/* 行内按钮视觉 32×32，隐形外扩到 44×44 触控区，避免行高被撑开。 */
.icon-btn-sm { position: relative; width: 32px; height: 32px; }
.icon-btn-sm::before { content: ''; position: absolute; inset: -6px; }
.icon-btn-sm.danger:hover { background: var(--danger-bg); color: var(--danger-ink); }
.off .model-name, .off .url-line { color: var(--muted); }
.spin { animation: spin 300ms linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
</style>
