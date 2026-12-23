# API 契约 · fnOS ai提示词增强器 v2.1（HTTP 路径仍为 /api/v1）

> 签发人：高见远（首席架构师）。v1.0 日期：2026-12-09；v2.0 增量日期：2026-12-10；v2.1 增量日期：2026-12-11。
> 机器可读契约：`openapi.yaml`（OpenAPI 3.0.3，document version 1.2.0）。人读版与 yaml 冲突时以 yaml 为准，两者必须同步修改。
> **v2.0 只做增量**：新增 `scenes` 资源与模型字段；已有 v1 字段名、类型、语义、错误码一律不变（见 SPEC §15.5）。
> **v2.1 只做增量**：新增 `generate` 资源两个 AI 辅助生成端点与错误码 42209；**解除工作规则 `rules` 的格式限制**（见 SPEC §16）；v1/v2 既有字段、语义、错误码一律不变。
> 后端可追加「实现注记」小节，但**不许改契约字段**；要改先回到架构师这里改 spec。

## 八维契约

| 维度 | 结论 | 证据 / 落地位置 |
|---|---|---|
| 资源 | `models` / `scenes`(v2.0) / `generate`(v2.1) / `enhance` / `sessions` / `health` 六类；模型、场景模板与会话均为用户私有资源，按 uid 隔离 | `openapi.yaml` paths |
| 方法 | GET 读取、POST 创建与动作、PATCH 部分更新、DELETE 删除；不用 POST 做删除 | 端点清单 |
| 状态码 | 200/201/204 成功；400/401/404/409/413/422/504/500 失败，且信封 `code` 同步给出 | §错误码 |
| 命名 | 路径 `/api/v1/{复数资源}`，AI 生成动作资源用 `/api/v1/generate/{动作}`（scene/rules）；snake_case 字段，UUID v4 id；版本放路径不放 Header | 端点清单 |
| 分页 | `?page=1&limit=20`，`limit` 上限 100；返回 `total/page/limit/hasMore`；scenes 列表不分页（≤100 条） | `GET /api/v1/sessions` |
| 筛选 | 会话列表本期仅分页，不开放筛选参数；模型列表与 scenes 列表不分页、不开放筛选 | `openapi.yaml` SessionPage / SceneList |
| 错误 | 统一信封 `{code,data,message}`；上游错误只回安全摘要，不回原文与密钥；AI 生成结果非法回 42209，禁止静默兜底 | §错误码 |
| 兼容 | v1/v2 路径永久保留；本次为增量变更，不新增 `/api/v2/`，不删改任何 v1/v2 字段；`rules` 由「格式受限」放宽为「不限」是放宽非收紧；破坏性变更才新增 v2 | `openapi.yaml` info.version |

## 通用约定

- 基路径：`/app/prompt-enhancer/api/v1`（网关）；本地开发同时注册 `/api/v1`。
- 身份：`X-Trim-Userid` 由网关注入且必填；客户端自称 uid 一律忽略；缺失返回 40102。
- 请求 `application/json`；流式响应 `text/event-stream`；时间 RFC3339 带时区。
- 幂等：`POST /api/v1/models` 以 `name` 在 uid 内唯一，重复返回 409；`POST /api/v1/enhance*` 与 `POST /api/v1/generate/*` **不可重试**（消耗用户模型额度），零自动重试，失败由用户手动重试；`DELETE` 幂等。
- AI 生成端点双前缀注册：`/api/v1/generate/*` 与 `/app/prompt-enhancer/api/v1/generate/*` 完全等价，与其余端点一致。

## 端点清单

| 方法 | 路径 | 说明 | 成功状态 |
|---|---|---|---|
| GET | /api/v1/health | 启动就绪探针，无需鉴权 | 200 |
| GET | /api/v1/models | 模型列表，Key 仅掩码 | 200 |
| POST | /api/v1/models | 新增模型 | 201 |
| PATCH | /api/v1/models/{id} | 部分更新模型 | 200 |
| DELETE | /api/v1/models/{id} | 删除模型 | 204 |
| POST | /api/v1/models/test | 测试连接（结果含 ok） | 200 |
| POST | /api/v1/enhance | 非流式增强 | 200 |
| POST | /api/v1/enhance/stream | SSE 流式增强 | 200 |
| GET | /api/v1/sessions | 会话列表（分页） | 200 |
| GET | /api/v1/sessions/{id} | 会话详情 | 200 |
| DELETE | /api/v1/sessions/{id} | 删除会话 | 204 |
| GET | /api/v1/scenes | 场景与模板列表（v2.0，含 fallback 标志） | 200 |
| GET | /api/v1/scenes/{id} | 场景/任务组合详情（v2.0） | 200 |
| POST | /api/v1/scenes | 新增场景/任务组合（v2.0） | 201 |
| PATCH | /api/v1/scenes/{id} | 修改场景/任务组合，含工作规则（v2.0） | 200 |
| DELETE | /api/v1/scenes/{id} | 删除场景/任务组合，可删内置项（v2.0） | 204 |
| POST | /api/v1/generate/scene | AI 生成场景/任务组合，回填表单不落盘（v2.1） | 200 |
| POST | /api/v1/generate/rules | AI 生成增强器工作规则，原样返回（v2.1） | 200 |

## 关键字段

- `ModelWrite`：`name`(1–50, uid 内唯一)、`protocol`(openai_compatible|anthropic)、`base_url`(http/https)、`api_key`(只写，PATCH 省略=保持/空串=清空)、`model_name`、`capabilities`、`custom_headers`(≤10 项)、`timeout_ms`(1000–120000, 默认 30000)。
  - v2.0 新增：`capabilities.thinking`、`capabilities.custom_protocol`（布尔，仅存储）；`max_input_tokens`(0..262144, 0/null=使用提供商默认值)、`max_output_tokens`(0..65536, 0/null=使用提供商默认值)。**四个新增字段均为能力标记，不参与 Provider 请求**；`max_tokens` 仍由服务端模板固定 4096。v1 的 `tools`/`images`/`multimodal`/`responses_api` 语义不变。
  - `model_name` UI 占位：`输入模型参数值，例如 gpt-4o 或 openai/gpt-4o`。
- `Model`：同上但 `api_key` 换成 `api_key_masked`；另有 `id`/`created_at`/`updated_at`；v2.0 回传新增字段。
- `Scene` / `SceneWrite`（v2.0）：`id`、`scene_key`、`scene_label`、`task_type`、`task_label`、`rules`(工作规则，0–8000 字符)、`is_builtin`(只读)、`created_at`、`updated_at`；落 `users/u_<uid>/scenes.json`。唯一约束 `(scene_key, task_type)`，重复 40902。**v2.1 起 `rules` 内容格式完全不限**：可含六节标题字面量与 `{{`，8000 仅为资源上限，不再触发 42208。**解禁范围严格限于 `rules`**：`scene_label` / `task_label` 作为骨架显示名，仍禁止 `## ①`…`## ⑥` 标题字面量、`{{` 占位符与换行，非法返回 42208（见 `validateLabel`）；AI 生成回填 label 后前端即时校验，避免保存时被后端拒。
- `GenerateSceneRequest` / `GenerateSceneResult`（v2.1，v2.4 调整 rules 来源）：请求 `description`(1–2000)、`model_id`；响应 `scene_key`/`task_type`(均 `^[a-z][a-z0-9_]{1,63}$`)、`scene_label`/`task_label`(1–30)、`rules`(服务端按 `BuiltinRulesFor(task_type)` 填充内置模板，不依赖 AI 输出或外部规则)。服务端不落盘，用户确认后再 `POST /api/v1/scenes`。
- `GenerateRulesRequest` / `GenerateRulesResult`（v2.1）：请求 `description`(1–2000)、`model_id`，可选上下文 `scene_key`/`task_type`(≤64)、`scene_label`/`task_label`(≤30)；响应 `rules`(纯文本，服务端不改写、不加标题、不套模板、不截断语义)。
- `EnhanceRequest`：`input`(1–8000)、`scene`、`task_type`、`model_id`、`stream`。**v2.0 起 scene/task_type 由 `GET /api/v1/scenes` 动态校验，写死枚举取消**；字段类型/必填性不变，v2.4 的内置 9 个组合值仍有效（未被删除时）；引用已删除组合返回 42207。
- `EnhanceResult`：`id`/`enhanced`/`elements`(六要素)/`usage`/`created_at`。
- `SessionSummary.scene` / `task_type` 是写入时的原始字符串；组合被删后前端原样展示标识，不报错、不丢原文。
- SSE 事件：`{"type":"delta","text":...}` / `{"type":"done","id":...,"elements":...,"usage":...}` / `{"type":"error","code":...,"message":...}`，以 `data: [DONE]` 收尾。

## 错误码

| HTTP | code | 含义 |
|---|---|---|
| 400 | 40001 | 参数错误，字段名在 message |
| 401 | 40102 | 缺失/非法 `X-Trim-Userid` |
| 404 | 40401 | 不存在或不属于当前 uid |
| 409 | 40901 | 同名模型已存在 |
| 409 | 40902 | 场景/任务组合 (scene_key, task_type) 已存在（v2.0） |
| 413 | 41301 | 请求体过大 |
| 422 | 42201 | 上游不可用 |
| 422 | 42202 | 上游鉴权失败 |
| 422 | 42203 | 上游限流 |
| 422 | 42204 | 上游响应格式非法 |
| 422 | 42205 | 未选择模型 |
| 422 | 42206 | 密钥解密失败，需重新录入 |
| 400 | 42207 | 场景/任务类型不支持；v2.0 起含「组合不存在或已被删除」 |
| 422 | 42208 | 工作规则非法（**v2.1 起仅剩**：超 8000 字符 / key 或 label 非法；六节标题与 `{{` 已解禁） |
| 422 | 42209 | AI 生成结果不符合要求（JSON 解析失败 / 字段缺失 / 类型或格式不符），零重试（v2.1） |
| 504 | 50401 | 上游超时 |
| 500 | 50001 | 服务端内部错误 |

## v2.0 增量契约（场景与模板）

- **动态校验**：`POST /api/v1/enhance` 与 `/enhance/stream` 的 `scene`/`task_type` 不再对照写死枚举，改为对照 `scenes.json` 的 `(scene_key, task_type)`。缺失/已删除 → 42207，message 指名具体组合。
- **兜底（必须实现）**：`scenes.json` 缺失、为空、损坏，或命中项 `rules` 为空时，服务端按 `BuiltinRulesFor(task_type)` 回落到对应内置模板，`GET /api/v1/scenes` 返回 `fallback:true`；增强请求继续可用，**绝不允许因为用户删光内置项而全变 42207**。文件存在但 `items=[]` 不自动重新播种（否则用户删不掉）。
- **v2.4 统一提示词模板**：三套内置模板 `DefaultRules` / `PolishRules` / `EnhanceRules` 以 `EnhanceRules` 为基准，移除 `{{SCENE_LABEL}}`/`{{SCENE_KEY}}`/`{{TASK_LABEL}}`/`{{RULES}}`/`{{USER_INPUT}}` 占位符，统一以 `USER INPUT:` 分隔 system/user，并以 `{{ 用户输入的内容 }}` 作为唯一输入嵌入占位符。`BuildPrompt` 按该标记一次性纯文本替换，不二次展开；`ParseElements` 契约不变。
- **v2.4 种子精简**：删除 `general/general` 内置项，新增 `development/prompt_enhance`（标签「通用」），保留 `general/prompt_polish`（润色增强）与 `general/prompt_enhance`（提示词增强），共 9 项；`scene`/`task_type` 空值回落 `general`/`prompt_enhance`。非六要素任务（`prompt_polish`、`prompt_enhance`）跳过 `ParseElements`、`elements` 落空且不报「格式不符」，前端按原文展示；API 形状（`EnhanceResult`、`Session`、`elements` 字段）不变。
- **rules 边界（v2.0 原文，v2.1 已推翻格式限制）**：v2.0 曾禁止六节标题字面量与 `{{` 占位符；**v2.1 起该格式限制解除**，仅保留长度 ≤8000 的资源上限（超长仍 42208）。服务端始终不把 `rules` 拼进可执行位置，只作为纯文本注入。见下方 v2.1 章节与 SPEC §16。
- **归属与并发**：与 models/sessions 一致，按 `X-Trim-Userid` 分目录，原子替换 + 文件锁；跨 uid 访问返回 404。
- **历史兜底**：会话与列表里的 `scene`/`task_type` 永不回填；组合被删后前端展示原始标识字符串。

## v2.1 增量契约（AI 辅助生成与规则解禁）

> 完整决策见 `SPEC.md §16`；本节的契约字段以 `openapi.yaml`（document version 1.2.0）为准。

**1. 两个新端点（双前缀注册，统一 `{code,data,message}` 信封）**

| Method | Path | 请求 | 响应 data | 成功 |
|---|---|---|---|---|
| POST | `/api/v1/generate/scene` | `GenerateSceneRequest{description,model_id}` | `GenerateSceneResult{scene_key,scene_label,task_type,task_label,rules}` | 200 |
| POST | `/api/v1/generate/rules` | `GenerateRulesRequest{description,model_id,scene_key?,task_type?,scene_label?,task_label?}` | `GenerateRulesResult{rules}` | 200 |

- 同样注册在 `/app/prompt-enhancer/api/v1/generate/*`；身份、归属、跨 uid 规则同 v1。
- 两端点都调用用户所选模型，`description` / `model_id` 必填；缺模型 42205、模型不存在 40401、描述非法 40001、上游类 42201–42204、超时 50401。
- **零自动重试**（与 enhance 一致，消耗用户额度）；服务端不持久化生成结果：`generate/scene` 只返回供表单回填，落库由用户确认后走 `POST /api/v1/scenes`；`generate/rules` 原样返回，用户自行决定是否 PATCH 到组合。

**2. `generate/scene` 的输出契约（严格解析，禁止兜底）**

- 服务端要求模型只输出一个严格 JSON 对象；先剥掉 markdown 代码块围栏（```json … ```），再解析。
- 逐字段校验：`scene_key` / `task_type` 匹配 `^[a-z][a-z0-9_]{1,63}$`；`scene_label` / `task_label` 为 1–30 字符；`rules` 为字符串。
- 字段缺失、类型错误、格式不符、JSON 解析失败 → **42209**，message 指名字段；**禁止静默兜底、禁止编造字段、禁止用内置种子代替标识字段**。解析成功后 `data.rules` 由服务端覆盖为 `BuiltinRulesFor(task_type)`（v2.4 起配置内置 Rules，不依赖模型输出或外部规则），用户可编辑标识字段后再保存。

**3. `generate/rules` 的输出契约（原样返回）**

- 生成 prompt 明确写入：「不套六要素、不预设格式、内容完全由用户描述决定」。
- 服务端对 `rules` **不做格式改写、不加标题、不套模板、不截断语义**，原样放进 `data.rules` 返回；可选上下文字段只用于提示词，不参与校验输出。

**4. 规则格式解禁（推翻 v2.0 子约束）**

- v2.0 的 `42208` 曾禁止 `rules` 含 `## ①`…`## ⑥` 标题字面量与 `{{` 占位符；**v2.1 起删除该禁用判定**（服务端 `ValidateSceneRules` 与前端 `RULES_FORBIDDEN` 及即时校验同步取消）。
- `rules` 仅保留 `maxLength: 8000` 作为**资源上限**（超长仍 42208），不再是格式约束。
- `ParseElements` 固定 `headings` 不变。注：v2.4 起 `{{RULES}}` 注入与固定六节骨架已由上文「统一提示词模板」取代，`rules` 即完整模板全文，按 `USER INPUT:` 拆分并替换 `{{ 用户输入的内容 }}`，仍不做二次展开。

## 实现注记（后端可追加，不改契约）

> 填写人：贝洛奇（后端工程师）。日期：2026-12-09。以下只说明落地方式，不修改上方任何契约字段。

### 分层与文件

- `server/cmd/prompt-enhancer/main.go` 只调用 `runCLI`；`cli.go` 负责装配、监听、信号停止、`--healthcheck`、`--migrate`。
- `internal/runtime`（环境解析，缺项启动即失败）→ `internal/gateway`（uid 解析）→ `internal/httpapi`（校验/响应）→ `internal/service` 与 `internal/enhancer`（业务规则）→ `internal/store`（文件仓储）→ `internal/secrets`（加密）。`internal/provider` 只被 enhancer 消费。
- 按资源拆包：`httpapi/models.go`、`httpapi/enhance.go`、`httpapi/sessions.go`；校验独立在 `service/validate.go`；请求类型独立在 `internal/model`。全部源码文件 ≤ 300 行。

### 路由、身份与归属

- `/api/v1/*` 与 `/app/prompt-enhancer/api/v1/*` 双前缀注册；`health` 不鉴权，其余端点经 `withUID` 从 `X-Trim-Userid` 取身份，缺失/非 `[0-9]+` 返回 40102。客户端自称 uid 被忽略；`DEV_UID` 仅在设置 `PORT` 的本地开发态生效。
- 所有数据路径由服务端按 `u_<uid>` 拼装；模型名、会话 id 等路径片段按 `[a-zA-Z0-9_-]` 校验，不合法即拒绝。跨 uid 访问返回 40401。

### 密钥与 Provider

- `models.json` 中 `api_key` 为 `{"alg":"aes-256-gcm","nonce","ciphertext"}`；密钥由 `SHA256("prompt-enhancer/v1|" + TRIM_SYS_MACHINE_ID + "|prompt-enhancer-salt-v1")` 派生。`TRIM_SYS_MACHINE_ID` 缺失时启动失败并写 `TRIM_TEMP_LOGFILE`，不回落明文。解密失败返回 42206，列表掩码固定为 `[密钥需重新录入]`；Key 只在请求中写入，响应只有 `api_key_masked`。
- `provider.Provider` 按 SPEC 签名实现；OpenAI 走 `/chat/completions`，Anthropic 走 `/v1/messages` 且带 `anthropic-version:2023-06-01`。自定义 header 白名单 ≤10 项，禁止覆盖鉴权类 header。`base_url` 允许内网地址但只接受 http(s)、禁止跟随重定向、连接 3s、响应总量 4MB。付费调用零自动重试；本机网卡 IP 首次拨号失败时回退 `127.0.0.1` 同端口属于连接层兼容（请求体尚未发出），不计为模型调用重试。
- `responses_api=true` 分支已按 SPEC 写出，但各供应商差异文档未公开，标注「需实测」，MVP 默认关闭，不作为验收项。

### 流、错误与超时

- 两个 Provider 各自把 SSE 解析为 `Chunk{Delta, Done, Err}`，任何失败（含 panic）归一化为 `ProviderError`；`Kind` 映射 auth→42202、rate_limit→42203、invalid_response→42204、timeout→50401、其他上游→42201。上游错误正文与 Key 一律不回传。
- 流式事件序列 `delta*` → `done` → `data: [DONE]`；无结束标记回 42204 且不落盘；`done` 才写会话。`message` 在六要素切分不全时提示「输出未完全符合六要素格式」，不重试。
- 预算：handler 继承请求上下文，非流式取 `min(timeout_ms, 60s)`，流式取 `min(timeout_ms, 85s)`，首字节 15s，连接/TLS 3s，测试连接 8s。`timeout_ms` 仅缩短预算，不会放宽全局上限。

### 存储与包配置

- 写操作使用同目录临时文件 + fsync + rename + 父目录 fsync（Linux 部署完整执行；Windows 本地测试不支持目录 fsync），并以 `O_EXCL` 锁文件防并发；会话索引最多 1000 条，损坏文件跳过并通过信封 `message` 提示。
- `package/` 按 SPEC §8：不声明 `service_port`、`install_dep_apps`、`api-scope`；`wizard/config` 仅 tips；`cmd/main` 实现 PID + TERM→10s→KILL + 删 socket + status 0/3；回调幂等。

### 验证结果

- `go vet ./...`、`go build ./...`、`go test ./...` 全部通过（Go 1.25.3 本机，`go.mod` 锁定 go 1.23 语法；测试含 40102、42205、40901、SSE 序列、密钥掩码与落盘密文、跨 uid 隔离）。
- `python3 scripts/gates/api_contract_check.py --root D:/xiaohu/po` → PASS。
- `gates_engineering.py --min-sev P0` 剩余 E01/E29 两条为正则误报：E01 把 Go 的非 JS 校验方式当成无校验（实际 `service/sessions.go` 用 `strconv.Atoi` + 40001 早返回）；E29 把错误码字段名 `code` 当成验证码端点（本应用无登录/短信/支付端点，网关负责登录态，上游 rate_limit 映射 42203）。两处已在代码注释中写明原因，未删除门禁规则，其余 36 项 PASS。
- `make build-x86/build-arm` 命令已按静态编译参数写入 Makefile；本机缺 `make`，交叉编译双包需在构建机执行。

### 已知限制

1. `responses_api` 与网关 SSE 逐块行为需端到端实测（见 SPEC §0.2 / R5 / R6）；前端 15s 无首字节应回退非流式。
2. data-share 使用 Windows ACL，`0600` 只是纵深防御；能读到机器 ID 的本地攻击者仍可推导密钥（见 ADR-0002）。
3. 本地 Windows 测试跳过父目录 fsync；部署目标 Linux 不受影响。
4. `package/config/privilege` 的 username/groupname 采用 SPEC §8.2 的 `promptenhancer`；任务描述中的 `prompt-enhancer` 与之不一致，待架构师确认后再改。
