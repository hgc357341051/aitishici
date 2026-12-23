// 字段与类型的唯一来源是 openapi.yaml v1.1.0（v2.0 增量契约）。
// v2.0 起 scene / task_type 由 GET /api/v1/scenes 动态驱动，写死枚举已删除。
// 网关身份由 X-Trim-Userid 注入，前端绝不自称 uid；api_key 只写，列表只读 api_key_masked。

export type Protocol = 'openai_compatible' | 'anthropic'

export type TestFailReason =
  | 'timeout'
  | 'auth'
  | 'rate_limit'
  | 'upstream'
  | 'invalid_response'
  | 'invalid_config'

/** EnhanceRequest.input 与 Scene.rules / SceneWrite.rules 的 maxLength（openapi.yaml）。 */
export const MAX_INPUT_CHARS = 8000
export const MAX_RULES_CHARS = 8000
export const MAX_CUSTOM_HEADERS = 10
export const MAX_MODELS = 30
export const DEFAULT_TIMEOUT_MS = 30000
/** v1 输出长度与温度由服务端模板固定，不是 ModelWrite 字段，不发给 Provider。 */
export const SERVER_MAX_TOKENS = 4096

/** 档位来自 openapi.yaml ModelWrite；0 = 使用提供商默认值。仅存储，绝不发进 Provider 请求参数。 */
export const INPUT_TOKEN_TIERS = [0, 32768, 65536, 131072, 262144] as const
export const OUTPUT_TOKEN_TIERS = [0, 8192, 16384, 32768, 65536] as const

/** 输出改写后提示词正文的内置任务类型：不套六要素，前端按原文展示。 */
export const PLAIN_OUTPUT_TASK_TYPES = ['prompt_polish', 'prompt_enhance'] as const

/** Scene.scene_key / Scene.task_type 的 pattern（openapi.yaml）。 */
export const SCENE_KEY_PATTERN = /^[a-z][a-z0-9_]{1,63}$/
/** AI 生成的描述输入上限（generate/scene 与 generate/rules 共用）。 */
export const MAX_GENERATE_DESC_CHARS = 2000

export interface Capabilities {
  tools: boolean
  images: boolean
  /** v1 保留字段，UI 不展示第 6 个勾选项；旧数据必须无损保留与回传。 */
  multimodal: boolean
  thinking: boolean
  custom_protocol: boolean
  /** 保持 v1 语义：为 true 时 Provider 改走 /responses 分支。 */
  responses_api: boolean
}

export interface ModelWrite {
  name: string
  protocol: Protocol
  base_url: string
  api_key?: string
  model_name: string
  capabilities?: Capabilities
  custom_headers?: Record<string, string>
  max_input_tokens?: number | null
  max_output_tokens?: number | null
  timeout_ms?: number
}

export interface Model {
  id: string
  name: string
  protocol: Protocol
  base_url: string
  api_key_masked: string
  model_name: string
  capabilities: Capabilities
  custom_headers: Record<string, string>
  max_input_tokens: number | null
  max_output_tokens: number | null
  timeout_ms: number
  created_at: string
  updated_at: string
}

export interface TestConnectionRequest {
  model_id?: string
  protocol?: Protocol
  base_url?: string
  api_key?: string
  model_name?: string
  capabilities?: Capabilities
  custom_headers?: Record<string, string>
  max_input_tokens?: number | null
  max_output_tokens?: number | null
  timeout_ms?: number
}

export interface TestResult {
  ok: boolean
  latency_ms?: number
  reason?: TestFailReason
  message: string
}

export interface EnhanceRequest {
  input: string
  /** v2.0 起为动态字符串，取值来自 GET /api/v1/scenes 的 scene_key。 */
  scene: string
  /** v2.0 起为动态字符串，取值来自 GET /api/v1/scenes 的 task_type。 */
  task_type: string
  model_id: string
  stream?: boolean
}

/** 场景/任务组合。is_builtin 只读；rules 为空时服务端回落内置默认规则集。 */
export interface Scene {
  id: string
  scene_key: string
  scene_label: string
  task_type: string
  task_label: string
  rules: string
  is_builtin: boolean
  created_at: string
  updated_at: string
}

/** POST 全字段必填；PATCH 用 Partial<SceneWrite>。is_builtin 只读，客户端不传。 */
export interface SceneWrite {
  scene_key: string
  scene_label: string
  task_type: string
  task_label: string
  rules: string
}

export interface SceneList {
  items: Scene[]
  fallback: boolean
}

/** POST /generate/scene：由一句描述生成整套组合字段。消耗用户模型额度。 */
export interface GenerateSceneRequest {
  description: string
  model_id: string
}
export interface GenerateSceneResult {
  scene_key: string
  scene_label: string
  task_type: string
  task_label: string
  rules: string
}

/** POST /generate/rules：由描述生成工作规则，正文原样回填、无格式限制。 */
export interface GenerateRulesRequest {
  description: string
  model_id: string
  scene_key?: string
  task_type?: string
  scene_label?: string
  task_label?: string
}
export interface GenerateRulesResult {
  rules: string
}

export interface Elements {
  input_info: string
  goal: string
  context: string
  constraints: string
  output_structure: string
  acceptance: string
}

export interface Usage {
  prompt_tokens: number
  completion_tokens: number
}

export interface EnhanceResult {
  id: string
  enhanced: string
  elements: Elements
  usage: Usage
  created_at: string
}

export interface StreamEvent {
  type: 'delta' | 'done' | 'error'
  text?: string
  id?: string
  elements?: Elements
  usage?: Usage
  created_at?: string
  code?: number
  message?: string
}

/** 历史里的 scene / task_type 是写入时的原始字符串，服务端永不回填、永不改写。 */
export interface SessionSummary {
  id: string
  scene: string
  task_type: string
  preview: string
  created_at: string
}

export interface Session {
  id: string
  uid: string
  scene: string
  task_type: string
  model_id: string
  model_name: string
  input: string
  enhanced: string
  elements: Elements
  usage: Usage
  created_at: string
}

export interface SessionPage {
  items: SessionSummary[]
  total: number
  page: number
  limit: number
  hasMore: boolean
}
