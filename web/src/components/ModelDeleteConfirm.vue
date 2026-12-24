<script setup lang="ts">
// 删除模型确认弹窗：写清后果与不可恢复性（DESIGN §19.3），从 ModelForm 拆出控规模。
defineProps<{ name?: string; busy: boolean }>()
const emit = defineEmits<{ close: []; confirm: [] }>()
</script>

<template>
  <div class="modal-backdrop" @click.self="emit('close')" @keydown.esc="emit('close')">
    <div class="modal modal-sm" role="alertdialog" aria-modal="true" aria-labelledby="delete-title">
      <div class="modal-head"><h2 id="delete-title" class="modal-title">删除模型</h2></div>
      <div class="modal-body"><p class="field-hint">将删除模型「{{ name }}」，使用它的历史记录仍保留，且删除不可恢复。</p></div>
      <div class="modal-foot"><button class="btn" @click="emit('close')">取消</button><button class="btn btn-danger" :disabled="busy" @click="emit('confirm')">确认删除</button></div>
    </div>
  </div>
</template>
