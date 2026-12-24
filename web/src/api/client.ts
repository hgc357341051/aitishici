// 所有请求统一走这里：解析 {code,data,message} 信封，code≠0 抛结构化错误。
// 网关身份由 X-Trim-Userid 注入，前端绝不传 uid；SSE 15s 无首字节回退非流式（一次）。
import type {
  BatchResult, Elements, EnhanceRequest, EnhanceResult, GenerateRulesRequest, GenerateRulesResult,
  GenerateSceneRequest, GenerateSceneResult, GroupWrite, ImportRequest, ImportResult,
  InlineCatalogRequest, Model, ModelGroup, ModelWrite,
  Scene, SceneList, SceneWrite, Session, SessionPage, StreamEvent,
  TestConnectionRequest, TestResult, UpstreamModelList,
} from './types'
export class ApiError extends Error {
  constructor(
    public readonly code: number,
    message: string,
    public readonly status: number,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}
class FallbackSignal extends Error {
  constructor() { super('stream-no-first-byte') }
}
const API_BASE = `${import.meta.env.BASE_URL.replace(/\/$/, '')}/api/v1`
const FIRST_BYTE_MS = 15000
const STREAM_TOTAL_MS = 120000
const EMPTY_ELEMENTS: Elements = {
  input_info: '', goal: '', context: '', constraints: '', output_structure: '', acceptance: '',
}
const ERROR_HINTS: Record<number, string> = {
  40001: '参数有误，请检查填写内容',
  40102: '请从飞牛 NAS 应用入口打开本应用',
  40401: '记录不存在或已被删除',
  40901: '同名模型已存在，请换一个显示名称',
  40902: '该场景与任务组合已存在，请换一个标识',
  41301: '内容过长，请缩短输入',
  42201: '模型服务暂不可用，请检查地址或稍后手动重试',
  42202: '模型鉴权失败，请检查 API Key',
  42203: '模型服务限流，请稍后手动重试',
  42204: '模型返回格式不符合要求，建议更换模型',
  42205: '尚未选择模型，请先到模型管理添加',
  42206: '密钥解密失败，请重新录入 API Key',
  42207: '场景组合不存在或已被删除，请到「场景与模板」重新选择或新建',
  42208: '工作规则超过 8000 字上限，请精简后再保存',
  42209: '生成结果不符合要求，请修改描述后手动重试',
  50401: '模型响应超时，可调大超时或换一个模型',
  50001: '服务暂时不可用，请稍后手动重试',
}
function hint(code: number, fallback: string): string {
  return ERROR_HINTS[code] || fallback || '请求失败，请检查网络后手动重试'
}
interface Envelope<T> { code: number; data: T; message: string }
async function parseEnvelope<T>(res: Response): Promise<Envelope<T>> {
  let env: Envelope<T> | null = null
  try { env = await res.json() as Envelope<T> } catch { /* 非 JSON 响应 */ }
  if (!env || typeof env.code !== 'number') {
    throw new ApiError(-1, '服务返回异常，请稍后手动重试', res.status)
  }
  if (env.code !== 0) {
    throw new ApiError(env.code, hint(env.code, env.message), res.status)
  }
  return env
}
/** 保留 code=0 时的 message：后端用它提示「部分历史不可读」等降级信息。 */
async function requestEnvelope<T>(path: string, init: RequestInit = {}, timeoutMs = 30000): Promise<Envelope<T>> {
  const controller = new AbortController()
  let timedOut = false
  const timer = window.setTimeout(() => { timedOut = true; controller.abort() }, timeoutMs)
  try {
    let res: Response
    try {
      res = await fetch(`${API_BASE}${path}`, {
        ...init,
        signal: controller.signal,
        headers: { 'Content-Type': 'application/json', ...(init.headers || {}) },
      })
    } catch {
      if (timedOut) throw new ApiError(-1, '请求超时，请稍后手动重试', 0)
      throw new ApiError(-1, '网络连接失败，请检查网络后手动重试', 0)
    }
    if (res.status === 204) return { code: 0, data: undefined as T, message: '' }
    return await parseEnvelope<T>(res)
  } finally {
    window.clearTimeout(timer)
  }
}
/** 生成耗时且消耗模型额度：超时放宽到 90s；失败不自动重试，由 UI 提供手动重试。 */
const GENERATE_TIMEOUT_MS = 90000
async function request<T>(path: string, init: RequestInit = {}, timeoutMs = 30000): Promise<T> {
  return (await requestEnvelope<T>(path, init, timeoutMs)).data
}
/** POST /api/v1/scenes 无幂等键、不重试：同一时刻只允许一个在途创建请求（SPEC §15.3）。 */
let scenePostInFlight = false

export const api = {
  listModels: () => request<Model[]>('/models'),
  createModel: (body: ModelWrite) => request<Model>('/models', {
    method: 'POST', body: JSON.stringify(body),
  }),
  updateModel: (id: string, body: Partial<ModelWrite>) => request<Model>(
    `/models/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify(body) },
  ),
  deleteModel: (id: string) => request<void>(
    `/models/${encodeURIComponent(id)}`, { method: 'DELETE' },
  ),
  listGroups: () => request<ModelGroup[]>('/model-groups'),
  createGroup: (body: GroupWrite) => request<ModelGroup>('/model-groups', {
    method: 'POST', body: JSON.stringify(body),
  }),
  updateGroup: (id: string, body: GroupWrite) => request<ModelGroup>(
    `/model-groups/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify(body) },
  ),
  deleteGroup: (id: string) => request<void>(
    `/model-groups/${encodeURIComponent(id)}`, { method: 'DELETE' },
  ),
  testModel: (body: TestConnectionRequest) => request<TestResult>('/models/test', {
    method: 'POST', body: JSON.stringify(body),
  }, 12000),
  /** 拉取上游可用模型列表；上游失败是业务结果（ok=false），不抛 ApiError。 */
  listAvailableModels: (id: string) => request<UpstreamModelList>(
    `/models/available/${encodeURIComponent(id)}`, {}, 35000,
  ),
  /** 未保存的内联配置拉列表（新增模型批量导入前预览）。 */
  listInlineModels: (body: InlineCatalogRequest) => request<UpstreamModelList>('/models/available', {
    method: 'POST', body: JSON.stringify(body),
  }, 35000),
  /** 批量导入：同一供应商 + 一批模型名；部分成功合法（created/failed 明细）。 */
  importModels: (body: ImportRequest) => request<ImportResult>('/models/import', {
    method: 'POST', body: JSON.stringify(body),
  }, 60000),
  /** 批量删除：一次请求完成整批，返回成功数与未命中明细。 */
  batchDeleteModels: (ids: string[]) => request<BatchResult>('/models/batch-delete', {
    method: 'POST', body: JSON.stringify({ ids }),
  }),
  /** 批量启用/禁用：enabled 为显式目标值，false 是有效值不可省略。 */
  batchSetModelEnabled: (ids: string[], enabled: boolean) => request<BatchResult>('/models/batch-status', {
    method: 'POST', body: JSON.stringify({ ids, enabled }),
  }),
  /** 批量归类：group_id 空串表示移回未分组。 */
  batchSetModelGroup: (ids: string[], groupId: string) => request<BatchResult>('/models/batch-group', {
    method: 'POST', body: JSON.stringify({ ids, group_id: groupId }),
  }),
  enhance: (body: EnhanceRequest) => request<EnhanceResult>('/enhance', {
    method: 'POST', body: JSON.stringify(body),
  }, 90000),
  generateScene: (body: GenerateSceneRequest) => request<GenerateSceneResult>('/generate/scene', {
    method: 'POST', body: JSON.stringify(body),
  }, GENERATE_TIMEOUT_MS),
  generateRules: (body: GenerateRulesRequest) => request<GenerateRulesResult>('/generate/rules', {
    method: 'POST', body: JSON.stringify(body),
  }, GENERATE_TIMEOUT_MS),
  listSessions: async (page = 1, limit = 20) => {
    const env = await requestEnvelope<SessionPage>(`/sessions?page=${page}&limit=${limit}`)
    return { data: env.data, notice: env.message || '' }
  },
  getSession: (id: string) => request<Session>(`/sessions/${encodeURIComponent(id)}`),
  deleteSession: (id: string) => request<void>(
    `/sessions/${encodeURIComponent(id)}`, { method: 'DELETE' },
  ),
  listScenes: () => request<SceneList>('/scenes'),
  getScene: (id: string) => request<Scene>(`/scenes/${encodeURIComponent(id)}`),
  createScene: (body: SceneWrite) => {
    if (scenePostInFlight) {
      return Promise.reject(new ApiError(-1, '正在提交，请勿重复点击', 0))
    }
    scenePostInFlight = true
    return request<Scene>('/scenes', { method: 'POST', body: JSON.stringify(body) })
      .finally(() => { scenePostInFlight = false })
  },
  updateScene: (id: string, body: Partial<SceneWrite>) => request<Scene>(
    `/scenes/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify(body) },
  ),
  deleteScene: (id: string) => request<void>(
    `/scenes/${encodeURIComponent(id)}`, { method: 'DELETE' },
  ),
}

export interface StreamHooks {
  onDelta: (fullText: string) => void
  onDone: (result: EnhanceResult) => void
  onFallback: () => void
}

async function consumeSse(req: EnhanceRequest, hooks: StreamHooks): Promise<void> {
  const controller = new AbortController()
  let firstByte = false
  let settled = false
  let fallbackAbort = false
  let totalAbort = false

  const fallbackTimer = window.setTimeout(() => {
    if (!firstByte && !settled) { fallbackAbort = true; controller.abort() }
  }, FIRST_BYTE_MS)
  const totalTimer = window.setTimeout(() => {
    if (!settled) { totalAbort = true; controller.abort() }
  }, STREAM_TOTAL_MS)
  const clear = () => { window.clearTimeout(fallbackTimer); window.clearTimeout(totalTimer) }

  let res: Response
  try {
    res = await fetch(`${API_BASE}/enhance/stream`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...req, stream: true }),
      signal: controller.signal,
    })
  } catch {
    clear()
    if (fallbackAbort) throw new FallbackSignal()
    throw new ApiError(-1, '网络连接失败，请检查网络后手动重试', 0)
  }

  if (!res.ok || !res.body) {
    clear()
    let code = -1
    let msg = ''
    try {
      const env = await res.json() as { code: number; message: string }
      code = env.code
      msg = env.message
    } catch { /* 非 JSON 错误响应 */ }
    throw new ApiError(code, hint(code, msg), res.status)
  }

  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let text = ''
  let result: EnhanceResult | null = null

  function handleLine(raw: string) {
    const line = raw.trim()
    if (settled || !line.startsWith('data:')) return
    const payload = line.slice(5).trim()
    if (!payload) return
    if (payload === '[DONE]') { settled = true; return }
    firstByte = true
    let ev: StreamEvent
    try { ev = JSON.parse(payload) as StreamEvent } catch { return }
    if (ev.type === 'delta' && typeof ev.text === 'string') {
      text += ev.text
      hooks.onDelta(text)
    } else if (ev.type === 'done') {
      result = {
        id: ev.id || '',
        enhanced: text,
        elements: ev.elements || EMPTY_ELEMENTS,
        usage: ev.usage || { prompt_tokens: 0, completion_tokens: 0 },
        created_at: ev.created_at || '',
      }
    } else if (ev.type === 'error') {
      settled = true
      const code = ev.code ?? -1
      throw new ApiError(code, hint(code, ev.message || ''), 200)
    }
  }

  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      let idx = buffer.indexOf('\n')
      while (idx !== -1) {
        handleLine(buffer.slice(0, idx).replace(/\r$/, ''))
        buffer = buffer.slice(idx + 1)
        idx = buffer.indexOf('\n')
      }
    }
  } catch (e) {
    clear()
    if (e instanceof ApiError) throw e
    if (fallbackAbort) throw new FallbackSignal()
    if (totalAbort) throw new ApiError(-1, '增强超时，请手动重试', 0)
    if (!firstByte) throw new FallbackSignal()
    throw new ApiError(-1, '连接中断，请手动重试', 0)
  } finally {
    clear()
    reader.cancel().catch(() => undefined)
  }

  if (!result) {
    throw new ApiError(42204, settled ? '服务未返回结果，请手动重试' : '输出未完整，请手动重试', 200)
  }
  hooks.onDone(result)
}

/** 流式增强；仅当 15s 内没有任何首字节时回退一次非流式。业务失败不自动重试。 */
export async function enhanceStream(req: EnhanceRequest, hooks: StreamHooks): Promise<void> {
  try {
    await consumeSse(req, hooks)
  } catch (e) {
    if (e instanceof FallbackSignal) {
      hooks.onFallback()
      hooks.onDone(await api.enhance({ ...req, stream: false }))
      return
    }
    throw e
  }
}
