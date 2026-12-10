<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  AlertCircle, CheckCircle2, LoaderCircle, Pencil, Plus, RefreshCw, Trash2,
} from 'lucide-vue-next'
import { api } from '../api/client'
import { MAX_MODELS } from '../api/types'
import type { Model, TestResult } from '../api/types'
import { useAppStore } from '../stores/app'

const store = useAppStore()
const testingId = ref('')
const testResults = ref<Record<string, TestResult>>({})
const deletingId = ref('')
const removing = ref(false)
const deleteError = ref('')

const atLimit = computed(() => store.models.length >= MAX_MODELS)
const targetModel = computed(() => store.models.find((m) => m.id === deletingId.value) ?? null)

onMounted(() => store.loadModels(true))

async function testRow(m: Model) {
  testingId.value = m.id
  testResults.value = { ...testResults.value, [m.id]: { ok: false, message: '正在测试…' } }
  try {
    const result = await api.testModel({ model_id: m.id })
    testResults.value = { ...testResults.value, [m.id]: result }
  } catch (e) {
    testResults.value = {
      ...testResults.value,
      [m.id]: { ok: false, message: e instanceof Error ? e.message : '测试失败' },
    }
  } finally {
    testingId.value = ''
  }
}

async function remove() {
  if (!deletingId.value) return
  removing.value = true
  deleteError.value = ''
  try {
    await api.deleteModel(deletingId.value)
    deletingId.value = ''
    await store.loadModels(true)
    store.showToast('success', '模型已删除')
  } catch (e) {
    deleteError.value = e instanceof Error ? e.message : '删除失败，已保留原数据'
  } finally {
    removing.value = false
  }
}
</script>

<template>
  <section class="panel" aria-label="模型管理">
    <div class="panel-head">
      <div class="panel-title">
        模型管理 <span class="muted">· {{ store.models.length }} / {{ MAX_MODELS }}</span>
      </div>
      <button class="btn btn-primary" :disabled="atLimit" @click="store.openModelForm()">
        <Plus :size="20" aria-hidden="true" />添加模型
      </button>
    </div>

    <div class="panel-body">
      <div v-if="atLimit" class="banner banner-warn">
        <AlertCircle :size="16" aria-hidden="true" />已达到 {{ MAX_MODELS }} 个模型上限，删除一个后可继续添加
      </div>
      <div v-if="store.modelsError" class="banner banner-error" role="alert">
        <AlertCircle :size="16" aria-hidden="true" />
        <span>更新失败，显示上次内容：{{ store.modelsError }}</span>
        <button class="btn btn-sm" @click="store.loadModels(true)"><RefreshCw :size="16" aria-hidden="true" />刷新</button>
      </div>

      <div v-if="store.modelsLoading" class="skeleton-wrap" aria-live="polite">
        <div v-for="i in 5" :key="i" class="skeleton skeleton-line" />
      </div>

      <div v-else-if="store.models.length === 0" class="empty-state">
        <Server :size="24" aria-hidden="true" />
        <div class="empty-title">还没有配置模型</div>
        <p class="empty-desc">添加一个 OpenAI 兼容或 Anthropic 原生模型，测试连接通过即可在增强工作台使用。</p>
        <button class="btn btn-primary" @click="store.openModelForm()"><Plus :size="16" aria-hidden="true" />添加模型</button>
      </div>

      <div v-else class="table-wrap">
        <table class="table">
          <thead>
            <tr>
              <th>名称</th><th>协议</th><th>接口地址</th><th>模型</th>
              <th>密钥</th><th>超时</th><th>连接</th><th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="m in store.models" :key="m.id">
              <td data-label="名称" class="name-cell">{{ m.name }}</td>
              <td data-label="协议"><span class="badge">{{ m.protocol === 'anthropic' ? 'Anthropic' : 'OpenAI 兼容' }}</span></td>
              <td data-label="接口地址" class="mono truncate url-cell">{{ m.base_url }}</td>
              <td data-label="模型" class="mono truncate model-cell">{{ m.model_name }}</td>
              <td data-label="密钥" class="mono truncate key-cell">{{ m.api_key_masked }}</td>
              <td data-label="超时" class="num">{{ m.timeout_ms }} ms</td>
              <td data-label="连接">
                <button class="btn btn-sm" :disabled="testingId === m.id" @click="testRow(m)">
                  <LoaderCircle v-if="testingId === m.id" :size="16" class="spin" aria-hidden="true" />
                  {{ testingId === m.id ? '测试中' : '测试' }}
                </button>
                <div v-if="testResults[m.id] && testingId !== m.id" class="test-line"
                  :class="testResults[m.id].ok ? 'ok' : 'bad'">
                  <CheckCircle2 v-if="testResults[m.id].ok" :size="16" aria-hidden="true" />
                  <AlertCircle v-else :size="16" aria-hidden="true" />
                  <span class="truncate">{{ testResults[m.id].ok ? `${testResults[m.id].latency_ms ?? 0} ms` : testResults[m.id].message }}</span>
                </div>
              </td>
              <td data-label="操作">
                <div class="row-actions">
                  <button class="icon-btn" :aria-label="`编辑模型 ${m.name}`" @click="store.openModelForm(m)"><Pencil :size="16" /></button>
                  <button class="icon-btn" :aria-label="`删除模型 ${m.name}`" @click="deletingId = m.id"><Trash2 :size="16" /></button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </section>

  <Teleport to="body">
    <div v-if="deletingId" class="modal-backdrop" @click.self="deletingId = ''" @keydown.esc="deletingId = ''">
      <div class="modal modal-sm" role="alertdialog" aria-modal="true" aria-labelledby="delete-model-title">
        <div class="modal-head"><h2 id="delete-model-title" class="modal-title">删除模型</h2></div>
        <div class="modal-body">
          <p class="field-hint">将删除模型「{{ targetModel?.name }}」，使用它的历史记录仍保留，且删除不可恢复。</p>
          <div v-if="deleteError" class="banner banner-error" role="alert"><AlertCircle :size="16" />{{ deleteError }}</div>
        </div>
        <div class="modal-foot">
          <button class="btn" @click="deletingId = ''">取消</button>
          <button class="btn btn-danger" :disabled="removing" @click="remove">确认删除</button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.banner { margin-bottom: var(--space-lg); }
.skeleton-wrap { padding: var(--space-md) 0; }
.name-cell { font-weight: var(--fw-medium); }
.url-cell { max-width: 220px; }
.model-cell { max-width: 160px; }
.key-cell { max-width: 130px; }
.test-line { display: flex; align-items: center; gap: var(--space-xs); font-size: var(--fs-small); max-width: 180px; }
.test-line.ok { color: var(--success-ink); }
.test-line.bad { color: var(--danger-ink); }
.spin { animation: spin 300ms linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@media (max-width: 640px) {
  .table thead { display: none; }
  .table, .table tbody, .table tr, .table td { display: block; width: 100%; }
  .table tr { border-bottom: 1px solid var(--border); padding: var(--space-md); }
  .table td { border: 0; padding: var(--space-xs) 0; display: flex; align-items: center; justify-content: space-between; gap: var(--space-md); }
  .table td::before { content: attr(data-label); color: var(--muted); flex: 0 0 auto; }
  .table .row-actions { justify-content: flex-end; }
  .url-cell, .model-cell, .key-cell { max-width: 55%; }
}
</style>
