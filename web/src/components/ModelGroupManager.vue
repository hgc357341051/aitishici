<script setup lang="ts">
// 分组管理弹窗：创建/重命名/删除；删除分组不删模型，只让成员回落未分组。
import { ref } from 'vue'
import { AlertCircle, Pencil, Plus, Trash2, X } from 'lucide-vue-next'
import { api } from '../api/client'
import { MAX_GROUPS } from '../api/types'
import type { ModelGroup } from '../api/types'
import { useAppStore } from '../stores/app'

const props = defineProps<{ groups: ModelGroup[]; counts: Record<string, number> }>()
const emit = defineEmits<{ close: [] }>()
const store = useAppStore()
const name = ref(''); const busy = ref(false); const error = ref('')
const editingId = ref(''); const editName = ref(''); const deleting = ref<ModelGroup | null>(null)

async function reload() { await Promise.all([store.loadGroups(true), store.loadModels(true)]) }
async function create() {
  if (!name.value.trim() || busy.value) return
  busy.value = true; error.value = ''
  try {
    await api.createGroup({ name: name.value.trim() }); name.value = ''
    await reload(); store.showToast('success', '分组已创建')
  } catch (e) { error.value = e instanceof Error ? e.message : '创建失败' }
  finally { busy.value = false }
}
async function rename(g: ModelGroup) {
  if (!editName.value.trim() || editName.value.trim() === g.name || busy.value) { editingId.value = ''; return }
  busy.value = true; error.value = ''
  try {
    await api.updateGroup(g.id, { name: editName.value.trim() }); editingId.value = ''
    await reload(); store.showToast('success', '分组已重命名')
  } catch (e) { error.value = e instanceof Error ? e.message : '重命名失败' }
  finally { busy.value = false }
}
async function remove() {
  if (!deleting.value || busy.value) return
  busy.value = true; error.value = ''
  try {
    await api.deleteGroup(deleting.value.id)
    if (store.activeGroupId === deleting.value.id) store.setActiveGroup('__all__')
    deleting.value = null
    await reload(); store.showToast('success', '分组已删除，成员已回落未分组')
  } catch (e) { error.value = e instanceof Error ? e.message : '删除失败' }
  finally { busy.value = false }
}
</script>

<template>
  <Teleport to="body">
    <div class="modal-backdrop" @click.self="emit('close')" @keydown.esc="emit('close')">
      <div class="modal modal-sm" role="dialog" aria-modal="true" aria-labelledby="group-manager-title">
        <div class="modal-head">
          <h2 id="group-manager-title" class="modal-title">管理分组</h2>
          <button class="icon-btn" aria-label="关闭" @click="emit('close')"><X :size="20" /></button>
        </div>
        <div class="modal-body">
          <div v-if="error" class="banner banner-error" role="alert"><AlertCircle :size="16" />{{ error }}</div>
          <label class="field-label" for="group-new-name">新建分组</label>
          <div class="group-new">
            <input id="group-new-name" v-model="name" class="input" placeholder="新分组名称（最多 30 字）" maxlength="30" :disabled="props.groups.length >= MAX_GROUPS" @keydown.enter.prevent="create" />
            <button class="btn btn-primary" :disabled="busy || !name.trim() || props.groups.length >= MAX_GROUPS" @click="create"><Plus :size="16" />新建</button>
          </div>
          <div v-if="props.groups.length >= MAX_GROUPS" class="field-hint">最多 {{ MAX_GROUPS }} 个分组。</div>
          <div v-if="!props.groups.length" class="empty-state"><div class="empty-title">还没有分组</div><p class="empty-desc">分组只用于归类筛选，删除分组不会删除模型。</p></div>
          <div v-for="g in props.groups" :key="g.id" class="group-item">
            <template v-if="editingId === g.id">
              <input v-model="editName" class="input" maxlength="30" @keydown.enter.prevent="rename(g)" @keydown.esc="editingId = ''" />
              <button class="btn btn-sm btn-primary" :disabled="busy" @click="rename(g)">保存</button>
            </template>
            <template v-else>
              <span class="group-name">{{ g.name }}</span><span class="muted">{{ props.counts[g.id] ?? 0 }} 个模型</span>
              <button class="icon-btn" :aria-label="`重命名 ${g.name}`" @click="editingId = g.id; editName = g.name"><Pencil :size="16" /></button>
              <button class="icon-btn" :aria-label="`删除 ${g.name}`" @click="deleting = g"><Trash2 :size="16" /></button>
            </template>
          </div>
        </div>
        <div class="modal-foot"><button class="btn" @click="emit('close')">完成</button></div>
      </div>
    </div>

    <div v-if="deleting" class="modal-backdrop" @click.self="deleting = null">
      <div class="modal modal-sm" role="alertdialog" aria-modal="true" aria-labelledby="group-delete-title">
        <div class="modal-head"><h2 id="group-delete-title" class="modal-title">删除分组</h2></div>
        <div class="modal-body">
          <p class="field-hint">将删除分组「{{ deleting.name }}」，其中 {{ props.counts[deleting.id] ?? 0 }} 个模型将变为未分组，模型与密钥不会被删除。</p>
        </div>
        <div class="modal-foot">
          <button class="btn" @click="deleting = null">取消</button>
          <button class="btn btn-danger" :disabled="busy" @click="remove">确认删除</button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.group-new { display: flex; gap: var(--space-sm); margin-bottom: var(--space-md); }
.group-item { display: flex; align-items: center; gap: var(--space-sm); padding: var(--space-sm) 0; border-bottom: 1px solid var(--border); }
.group-name { font-weight: var(--fw-medium); flex: 1 1 auto; }
.group-item .input { flex: 1 1 auto; }
.banner { margin-bottom: var(--space-md); }
</style>
