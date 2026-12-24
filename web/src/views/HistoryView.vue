<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  AlertCircle, ArrowLeft, Clipboard, History, RefreshCw, Trash2, X,
} from 'lucide-vue-next'
import { api } from '../api/client'
import { PLAIN_OUTPUT_TASK_TYPES } from '../api/types'
import type { SessionPage } from '../api/types'
import { useAppStore } from '../stores/app'
import EnhanceResultPanel from '../components/EnhanceResult.vue'

const store = useAppStore()
const limit = 20
const page = ref(1)
const pageData = ref<SessionPage | null>(null)
const loading = ref(false)
const errorText = ref('')
const notice = ref('')
const detailId = ref('')
const detail = ref<Awaited<ReturnType<typeof api.getSession>> | null>(null)
const detailLoading = ref(false)
const detailError = ref('')
const deletingId = ref('')
const removing = ref(false)
const deleteError = ref('')

const atFirst = computed(() => page.value <= 1)
const atLast = computed(() => !pageData.value || !pageData.value.hasMore)

// 历史里的 scene / task_type 是写入时的原始字符串：服务端永不回填、永不改写成 label。
// 前端原样展示，不查静态映射、不报错、不隐藏、不丢原文（SPEC §15.3）。
// 只有在场景列表确实加载成功且找不到该组合时，才补一句「该场景已删除」。
function isSceneDeleted(scene: string, taskType: string) {
  if (!store.scenesLoaded || store.scenesError) return false
  return !store.scenes.some((s) => s.scene_key === scene && s.task_type === taskType)
}
function time(iso: string) {
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString('zh-CN', { hour12: false })
}

async function load() {
  loading.value = true
  errorText.value = ''
  notice.value = ''
  try {
    const res = await api.listSessions(page.value, limit)
    pageData.value = res.data
    notice.value = res.notice
  } catch (e) {
    errorText.value = e instanceof Error ? e.message : '历史记录加载失败'
  } finally {
    loading.value = false
  }
}

function go(next: number) {
  if (next < 1 || next > page.value) return
  page.value = next
  load()
}

async function openDetail(id: string) {
  detailId.value = id
  detail.value = null
  detailError.value = ''
  detailLoading.value = true
  try {
    detail.value = await api.getSession(id)
  } catch (e) {
    detailError.value = e instanceof Error ? e.message : '详情加载失败'
  } finally {
    detailLoading.value = false
  }
}

async function copyInput() {
  if (!detail.value?.input) return
  try {
    await navigator.clipboard.writeText(detail.value.input)
    store.showToast('success', '原始需求已复制')
  } catch {
    store.showToast('error', '复制失败，请手动选择')
  }
}

async function remove() {
  if (!deletingId.value) return
  removing.value = true
  deleteError.value = ''
  const id = deletingId.value
  try {
    await api.deleteSession(id)
    deletingId.value = ''
    if (detailId.value === id) detailId.value = ''
    await load()
    store.showToast('success', '会话已删除')
  } catch (e) {
    deleteError.value = e instanceof Error ? e.message : '删除失败，已保留原数据'
  } finally {
    removing.value = false
  }
}

onMounted(() => { load(); store.loadScenes(); store.loadModels() })

// 历史里的模型名可点：模型仍在则定位到该行，已删除则明确提示，历史记录本身保留。
function gotoHistoryModel() {
  if (!detail.value) return
  const id = detail.value.model_id
  detailId.value = ''
  if (store.models.some((m) => m.id === id)) store.gotoModel(id)
  else { store.navigate('models'); store.showToast('info', '模型已删除，历史记录仍保留') }
}
</script>

<template>
  <section class="panel" aria-label="历史记录">
    <div class="panel-head">
      <div class="panel-title">历史记录 <span class="muted">· {{ pageData?.total ?? 0 }} 条</span></div>
      <button class="btn btn-sm" :disabled="loading" @click="load"><RefreshCw :size="16" aria-hidden="true" />刷新</button>
    </div>

    <div class="panel-body">
      <div v-if="errorText" class="banner banner-error" role="alert">
        <AlertCircle :size="16" aria-hidden="true" />
        <span>更新失败，显示上次内容：{{ errorText }}</span>
      </div>
      <div v-if="notice" class="banner banner-warn" role="status">
        <AlertCircle :size="16" aria-hidden="true" />
        <span>{{ notice }}，当前列表可能不完整</span>
      </div>

      <div v-if="loading && !pageData" class="skeleton-wrap" aria-live="polite">
        <div v-for="i in 8" :key="i" class="skeleton skeleton-line" />
      </div>

      <div v-else-if="!loading && pageData && pageData.items.length === 0" class="empty-state">
        <History :size="24" aria-hidden="true" />
        <div class="empty-title">还没有增强记录</div>
        <p class="empty-desc">完成一次增强后，这里会按时间倒序保存可复现、可复制的历史。</p>
        <button class="btn btn-primary" @click="store.navigate('home')">去增强</button>
      </div>

      <div v-else-if="pageData" class="table-wrap">
        <table class="table">
          <thead>
            <tr><th>任务</th><th>场景</th><th>需求预览</th><th>创建时间</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="s in pageData.items" :key="s.id">
              <td data-label="任务"><span class="badge">{{ s.task_type }}</span></td>
              <td data-label="场景">
                <div class="scene-cell">
                  <span>{{ s.scene }}</span>
                  <span v-if="isSceneDeleted(s.scene, s.task_type)" class="field-hint">该场景已删除</span>
                </div>
              </td>
              <td data-label="需求预览" class="preview truncate">{{ s.preview }}</td>
              <td data-label="创建时间" class="num time-cell">{{ time(s.created_at) }}</td>
              <td data-label="操作">
                <div class="row-actions">
                  <button class="btn btn-sm" @click="openDetail(s.id)">查看</button>
                  <button class="icon-btn" :aria-label="`删除会话 ${s.id}`" @click="deletingId = s.id"><Trash2 :size="16" /></button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="pageData && pageData.total > 0" class="pager">
        <span class="field-hint">第 {{ page }} 页 · 共 {{ pageData.total }} 条</span>
        <div class="pager-actions">
          <button class="btn btn-sm" :disabled="atFirst || loading" @click="go(page - 1)"><ArrowLeft :size="16" aria-hidden="true" />上一页</button>
          <button class="btn btn-sm" :disabled="atLast || loading" @click="go(page + 1)">下一页</button>
        </div>
      </div>
    </div>
  </section>

  <Teleport to="body">
    <div v-if="detailId" class="modal-backdrop" @click.self="detailId = ''" @keydown.esc="detailId = ''">
      <div class="modal detail-modal" role="dialog" aria-modal="true" aria-labelledby="detail-title">
        <div class="modal-head">
          <h2 id="detail-title" class="modal-title">会话详情</h2>
          <button class="icon-btn" aria-label="关闭详情" @click="detailId = ''"><X :size="20" /></button>
        </div>
        <div class="modal-body">
          <div v-if="detailLoading" class="skeleton-wrap" aria-live="polite">
            <div v-for="i in 6" :key="i" class="skeleton skeleton-line" />
          </div>
          <div v-else-if="detailError" class="banner banner-error" role="alert"><AlertCircle :size="16" />{{ detailError }}</div>
          <template v-else-if="detail">
            <div class="meta-row">
              <span class="badge">{{ detail.scene }} · {{ detail.task_type }}</span>
              <span v-if="isSceneDeleted(detail.scene, detail.task_type)" class="field-hint">该场景已删除</span>
              <button type="button" class="link-btn" :aria-label="`定位模型 ${detail.model_name}`" @click="gotoHistoryModel">{{ detail.model_name }}</button>
              <span class="field-hint num">{{ time(detail.created_at) }}</span>
              <span class="field-hint num">tokens {{ detail.usage.prompt_tokens }} / {{ detail.usage.completion_tokens }}</span>
            </div>
            <p class="field-hint">场景与任务标识按写入时的原始值展示，组合删除不影响这条历史。</p>
            <div class="field">
              <div class="meta-line">
                <span class="field-label">原始需求</span>
                <button class="btn btn-sm" @click="copyInput"><Clipboard :size="16" aria-hidden="true" />复制</button>
              </div>
              <pre class="raw-input">{{ detail.input }}</pre>
            </div>
            <EnhanceResultPanel status="success" :stream-text="''" :result="detail" :error-text="''" :plain-text="(PLAIN_OUTPUT_TASK_TYPES as readonly string[]).includes(detail.task_type)" />
          </template>
        </div>
        <div class="modal-foot">
          <button class="btn btn-danger" @click="deletingId = detail?.id ?? ''"><Trash2 :size="16" aria-hidden="true" />删除此会话</button>
          <button class="btn" @click="detailId = ''">关闭</button>
        </div>
      </div>
    </div>

    <div v-if="deletingId" class="modal-backdrop" @click.self="deletingId = ''" @keydown.esc="deletingId = ''">
      <div class="modal modal-sm" role="alertdialog" aria-modal="true" aria-labelledby="delete-session-title">
        <div class="modal-head"><h2 id="delete-session-title" class="modal-title">删除会话</h2></div>
        <div class="modal-body">
          <p class="field-hint">删除后不可恢复，该会话的增强结果将永久丢失。</p>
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
.preview { max-width: 320px; }
.time-cell { white-space: nowrap; }
.scene-cell { display: flex; flex-direction: column; gap: var(--space-xs); }
.pager { display: flex; align-items: center; justify-content: space-between; gap: var(--space-md); padding-top: var(--space-lg); }
.pager-actions { display: flex; gap: var(--space-sm); }
.detail-modal { width: min(900px, 100%); }
.meta-row { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-md); }
.meta-line { display: flex; align-items: center; justify-content: space-between; }
.raw-input {
  margin: 0; padding: var(--space-md); background: var(--raised);
  border-radius: var(--rounded-sm); font-family: var(--font-mono); font-size: var(--fs-body-sm);
  white-space: pre-wrap; word-break: break-word;
}
@media (max-width: 640px) {
  .table thead { display: none; }
  .table, .table tbody, .table tr, .table td { display: block; width: 100%; }
  .table tr { border-bottom: 1px solid var(--border); padding: var(--space-md); }
  .table td { border: 0; padding: var(--space-xs) 0; display: flex; justify-content: space-between; gap: var(--space-md); }
  .table td::before { content: attr(data-label); color: var(--muted); flex: 0 0 auto; }
  .preview { max-width: 55%; }
  .pager { flex-direction: column; align-items: flex-start; }
}
</style>
