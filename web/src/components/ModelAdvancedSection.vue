<script setup lang="ts">
// 模型表单的「高级配置」折叠区：超时 / 能力标记 / 请求协议 / 自定义头。
// 从 ModelForm 拆出以控单文件规模；字段语义与校验口径与主表单完全一致。
import InfoTooltip from './InfoTooltip.vue'
import CustomHeaders from './CustomHeaders.vue'
import TierSegmentedControl from './TierSegmentedControl.vue'

// 逐字取自 SPEC §15.2 / 派单；DESIGN §22.4 的短文案未采用，见交付说明。
const RESPONSES_TIP = '启用后使用 OpenAI Responses API 请求格式（instructions / input / max_output_tokens）。各兼容实现差异未公开，需实测；本项沿用 v1 语义，会切换请求分支。'

const props = defineProps<{
  capabilities: {
    tools: boolean; images: boolean; multimodal: boolean
    thinking: boolean; custom_protocol: boolean; responses_api: boolean
  }
  customHeaders: Array<{ key: string; value: string }>
  maxInputTokens: number
  maxOutputTokens: number
}>()
const emit = defineEmits<{
  'update:capabilities': [value: typeof props.capabilities]
  'update:customHeaders': [value: Array<{ key: string; value: string }>]
  'update:maxInputTokens': [value: number]
  'update:maxOutputTokens': [value: number]
}>()

function setCap<K extends keyof typeof props.capabilities>(key: K, value: (typeof props.capabilities)[K]) {
  emit('update:capabilities', { ...props.capabilities, [key]: value })
}
</script>

<template>
  <details class="advanced">
    <summary>高级配置</summary>
    <div class="advanced-body">
      <fieldset class="group">
        <legend class="group-title">能力标记</legend>
        <p class="group-helper">以下选项仅作能力标记，不影响实际请求</p>
        <div class="cap-row">
          <label><input :checked="capabilities.tools" type="checkbox" @change="setCap('tools', ($event.target as HTMLInputElement).checked)" />工具调用</label>
          <label><input :checked="capabilities.images" type="checkbox" @change="setCap('images', ($event.target as HTMLInputElement).checked)" />图片输入</label>
          <label><input :checked="capabilities.thinking" type="checkbox" @change="setCap('thinking', ($event.target as HTMLInputElement).checked)" />思考模式</label>
          <label><input :checked="capabilities.custom_protocol" type="checkbox" @change="setCap('custom_protocol', ($event.target as HTMLInputElement).checked)" />自定义协议</label>
        </div>
        <TierSegmentedControl label="输入档位" :tiers="[0, 32768, 65536, 131072, 262144]"
          :model-value="maxInputTokens" @update:model-value="emit('update:maxInputTokens', $event)" />
        <TierSegmentedControl label="输出档位" :tiers="[0, 8192, 16384, 32768, 65536]"
          :model-value="maxOutputTokens" @update:model-value="emit('update:maxOutputTokens', $event)" />
        <p class="field-hint">最大输出 4096 tokens 由增强模板固定；两档位仅存储，不参与 Provider 请求。</p>
      </fieldset>

      <fieldset class="group">
        <legend class="group-title">请求协议</legend>
        <div class="protocol-row">
          <label class="check"><input :checked="capabilities.responses_api" type="checkbox" @change="setCap('responses_api', ($event.target as HTMLInputElement).checked)" />OpenAI Responses API</label>
          <InfoTooltip :text="RESPONSES_TIP" label="关于 OpenAI Responses API 的说明" />
        </div>
        <p class="field-hint">开启后会改变请求方式</p>
        <CustomHeaders :model-value="customHeaders" @update:model-value="emit('update:customHeaders', $event)" />
      </fieldset>
    </div>
  </details>
</template>

<style scoped>
.advanced { border-top: 1px solid var(--border); padding-top: var(--space-lg); }
.advanced summary { cursor: pointer; font-size: var(--fs-body); font-weight: var(--fw-medium); }
.advanced-body { display: flex; flex-direction: column; gap: var(--space-lg); padding-top: var(--space-lg); }
.group { margin: 0; padding: var(--space-lg); border: 1px solid var(--border); border-radius: var(--rounded-sm); display: flex; flex-direction: column; gap: var(--space-md); }
.group-title { padding: 0 var(--space-xs); font-size: var(--fs-body); font-weight: var(--fw-medium); }
.group-helper { margin: 0; font-size: var(--fs-small); color: var(--muted); }
.cap-row { display: grid; grid-template-columns: 1fr 1fr; gap: var(--space-sm); font-size: var(--fs-body); }
.cap-row label, .check { display: inline-flex; align-items: center; gap: var(--space-sm); min-height: 44px; }
.protocol-row { display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-sm); }
@media (max-width: 640px) { .cap-row { grid-template-columns: 1fr; } }
</style>
