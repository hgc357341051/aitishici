# fnOS ai提示词增强器 · 架构规格（SPEC v2.0）

> 状态：v2.0 契约冻结 / Phase 1 契约先行（前后端据此并行实现）
> 日期：2026-12-10（v1.0 为 2026-12-09）
> 决策人：高见远（首席架构师）
> 项目根目录：`D:/xiaohu/po`
> 依据：fnOS 开发者文档快照（https://developer.fnnas.com/llms-full.txt，本地快照 `C:/Users/Administrator/.workbuddy/projects/d-xiaohu-po/46557231-56e3-4668-972d-4cda8416fa63/tool-results/chatcmpl-tool-a623365e238dadb4-0dd7c7a5.txt`）
> **本文件是前后端并行的唯一契约。实现与规格冲突时，先改本文件再改代码（活规格）。**
>
> **v2.0 阅读指引**：本次范围变更的完整契约集中在 **§15**，包含场景与模板 CRUD、system prompt 拆分、
> 模型字段扩展、UI 契约、manifest 与赞赏码、向后兼容结论、待确认项。v1 的 §7.1 模板/枚举降级为
> 「内置种子」，v1 的 §1.2 / §6.2 / §8.1 / §10 已就地标注 v2.0 覆盖点。**v1 端点与字段名一律未删除、未改名、未改类型。**

---

## 0. 文档来源与证据边界

### 0.1 已核实（直接引用快照，可作为实现依据）

| 主题 | 来源 | 本文采用的结论 |
|---|---|---|
| Native 案例 | `docs/examples/native` | manifest / cmd/main（PID + TERM→KILL）/ app/ui/config（gatewayPrefix + gatewaySocket）/ `fnpack build --nosign` |
| Manifest | `docs/core-concepts/manifest` | `platform` 取值语义；`all` 仅在包内无架构相关二进制时使用；`service_port`、`checkport`、`install_dep_apps` |
| FAQ | `docs/faq` | 双架构产物较大时**建议分别打包 x86 与 arm，不用 all**；root 模式不可上架；网关 Header |
| 权限 | `docs/core-concepts/privilege` | `run-as: package` + 独立 username/groupname |
| 资源 | `docs/core-concepts/resource` | `data-share` 由系统建目录，运行时读 `TRIM_DATA_SHARE_PATHS`，使用 Windows ACL |
| 向导 | `docs/core-concepts/wizard` | 字段值变成环境变量；`text/password/select` 等静态类型 |
| 网关 | `docs/core-concepts/gateway-registration` | `/app/<appname>` + Unix Socket；`X-Trim-Userid` / `X-Trim-Isadmin` / `X-Trim-Username`；WS 同前缀 |
| 环境变量 | `docs/core-concepts/environment-variables` | `TRIM_APPDEST` / `TRIM_PKGVAR` / `TRIM_DATA_SHARE_PATHS` / `TRIM_SYS_MACHINE_ID` / `TRIM_TEMP_LOGFILE` / `TRIM_API_TOKEN` |
| 运行时 | `docs/core-concepts/runtime` | 官方运行时只有 python312 / nodejs_v22 / java-21-openjdk，**没有 Go 运行时** |
| 图标 | `docs/core-concepts/icon` | 包图标 `ICON.PNG`(64) / `ICON_256.PNG`(256)，sRGB，≤1024KB |
| 应用框架 | `docs/core-concepts/framework` | 安装后目录、`cmd/*` 生命周期脚本、退出码 0/1/3 |

### 0.2 文档未公开 / 需确认（禁止假设可用）

1. **开放 API 后端调用细节**：快照仅包含 `/api/calling` 的索引与更新日志引用，**不含正文**。团队提供的 `trim_open_gateway_apiscope.socket` 与 `TRIM_API_TOKEN` 用法未在本快照内逐字核实 → 本文按最小必要原则**不声明 api-scope、不调用该 Socket**（见 §8.7）。若后续版本需要读平台配置，先取回 `/api/calling` 正文再设计。
2. **系统 keyring / 密钥服务**：fnOS 文档未公开任何可供应用调用的 keyring 接口 → **判定不可用**，不设计依赖它的方案（见 §3.4）。
3. **`TRIM_SYS_ARCH` 的取值枚举**：文档只给出变量名，未列出返回值字符串。v0.3.0（ADR-0008）起改为单包双架构：启动脚本以 `TRIM_SYS_ARCH` 优先（小写归一化匹配）、`uname -m` 兜底。**装机实测已回填（2026-12-10，v0.3.1 事故，证据 `/var/log/apps/prompt-enhancer.log`）：x86_64 内核真机注入值为 `x86`**——v0.3.1 因 case 未含 `x86` 触发 fail loud 而启用失败；v0.3.2 候选值修正为 `x86/x86_64/amd64` 与 `aarch64/arm64`，`TRIM_SYS_ARCH` 不认识时自动落 `uname -m` 兜底，双源都未知才大声失败（报错带两个原始值）。ARM 设备注入值仍待装机实测（`uname -m` 兜底已覆盖 `aarch64/arm64`）（见 §3.3 与 ADR-0008）。
4. **data-share 目录的 POSIX 权限是否生效**：文档明确该目录使用 Windows ACL 而非 POSIX ACL → `chmod 0600` 只能作为纵深防御的一层，**不能作为唯一访问控制边界**（见 §3.4、§9.2）。
5. **流式请求经统一网关的逐块行为**：文档只说 WS 可复用前缀，未说明 SSE 长连接的具体缓冲策略 → MVP 同时提供 SSE 与非流式接口，端到端验证时实测 SSE；若网关缓冲导致不可用，前端自动回退轮询非流式接口（见 §9.4）。
6. **manifest `desc` 是否渲染 HTML / data URI 图片、以及 `desc` 长度上限**：文档只写「必要时可以使用 HTML 内容」，**未说明是否渲染 `<img src='data:...'>`、未给出长度上限、未说明 `;`/`=` 的解析规则**。v2.0 把 16331 字符的 WebP data URI 内联进 `desc`（见 §15.4），必须装机实测；不渲染时保留文字兜底与应用内「关于」页。
7. **manifest `maintainer_url` / `distributor_url` 是否必填**：文档把它们列为可选字段，未说明缺失时应用中心是否报错 → v2.0 按「不许编造 URL」移除两行，装机实测（见 §15.7）。

### 0.3 知识库落地

读取 `references/10-standards/spec-as-contract.md` 与 `references/40-architecture/mvp-stack.md` 后，**落地一条**：规格即契约——本文点名文件路径、接口签名、版本号、已知坑与端到端验证；§12 每条必做项都带「证据」，Phase 2 用 `python3 scripts/gates/spec_check.py --root D:/xiaohu/po` 对账，搜不到即「证据不足」（不等于没实现，但必须核实）。技术选型基线来自 mvp-stack：桌面端工具倾向本地二进制 + 轻量前端，不引入数据库服务。

---

## 1. 目标与范围

## 1.1 目标

在飞牛 fnOS（Native 应用）上提供一个「ai提示词增强器」：用户输入一句模糊需求，选择场景/任务类型，系统按**六要素**（输入信息 / 目标 / 上下文 / 约束条件 / 输出结构 / 验收标准）补全为清晰、可执行、易理解的提示词。用户自己配置模型供应商（OpenAI 兼容协议或 Anthropic 原生协议），API Key 由用户持有、服务端保管，数据不出用户指定的模型服务。

成功长什么样：安装 → 添加模型 → 测试连接通过 → 输入一句需求 → 拿到六要素齐全的提示词 → 历史可查可删。

## 1.2 明确不做（out-of-scope）

- 不实现 RAG / 知识库检索：MVP 只做结构化改写，不查外部资料，避免引入向量库与召回质量的复杂度。
- 不实现 Agent / 工具调用 / Function Calling：`supports_tools` 配置项仅作为模型能力标记保存与透传，MVP 不发起任何工具调用。
- 不实现用户账号体系与登录页：身份完全复用统一网关的 `X-Trim-Userid`，不自建注册/密码/令牌。
- 不实现 Docker 版本：本期只交付 Native `.fpk`。
- 不实现团队协作、分享、评论、评分、模板市场 / 社区共享 / 模板导入导出：v2.0 的「场景与模板」只做单用户自定义（uid 隔离），不做跨用户共享。
- 不实现模型自动路由 / 熔断 / 多模型比价：用户手动选模型，单模型直连。
- 不实现收费 / 支付 / 打赏状态记录：「打赏一下吧」只是跳转到关于页展示静态赞赏码，不接支付、不记账、不回传。
- 不实现自定义六节标题与顺序：`## ①`…`## ⑥` 由服务端固定骨架提供，用户只能编辑「工作规则」段（见 §15.1）。
- 不实现工作规则的版本历史 / 回滚 / 多人协作编辑：`scenes.json` 只保存当前值，覆盖即生效。
- 不把 v2.0 新增的模型能力字段驱动到上游请求：`thinking` / `custom_protocol` / 两档 token 仅存储（见 §15.2 / D3）。
- 不实现图片/多模态输入的端到端链路：`supports_images` / `multimodal` 仅保存配置，MVP 输入仅文本。
- 不实现平台开放 API 授权与文件访问：不声明任何 api-scope。
- 不实现计费与统计看板：本应用不收款、不代付，token 用量仅随单次响应返回，不做持久化汇总。

## 1.3 术语契约（人话 / 决定 / 代价）

| 术语 | 人话 | 决定 | 代价 |
|---|---|---|---|
| REST 接口 | 前端和后端说话的方式 | `/api/v1/` 前缀，统一 `{code,data,message}` 信封；前后端同团队、不对外开放 | 中：契约变更必须同步 openapi.yaml 与两端 |
| 密钥 | 调用用户自己模型要用的密码 | 只写 `api_key` 不回传；AES-256-GCM 密文落 0600 文件；绝不进前端 bundle / 向导环境变量 / 日志 | 高：后补加密要迁移所有已存密钥，MVP 一次做对 |
| 令牌数（token） | AI 读写文字的计算单位 | 仅从上游响应取 `usage` 随单次结果返回，不落库、不汇总 | 低：以后要做成本看板需单独引入持久化 |
| 幻觉 | 模型一本正经地胡说 | 在 system prompt 里强制「不确定写 `[待确认]`、禁止编造 API/版本」；**不用 RAG** | 低：牺牲一部分"看起来很满"的篇幅换可信度 |
| 检索增强生成（RAG） | 让 AI 先查资料再回答 | **删掉**：不在本期范围，见 §1.2 | — |
| 智能体（Agent） | 能自己动手干活的 AI | **删掉**：不在本期范围，见 §1.2 | — |
| 统一网关 | 用 NAS 域名 `/app/...` 访问应用，不用开端口 | `gatewayPrefix=/app/prompt-enhancer` + `gatewaySocket=app.sock` | 中：后端必须识别带前缀的请求路径 |
| 多用户隔离 | 张三不能看到李四的模型和历史 | 所有数据文件按 `X-Trim-Userid` 分目录，uid 严格 sanitize | 高：后补要给所有文件和查询加归属条件，MVP 一次做对 |

---

## 2. 约束清单（五类）

| 类别 | 约束 | 对架构的影响 |
|---|---|---|
| 规模 | 单机 NAS，单用户并发 ≤ 5，历史会话 ≤ 1000 条/用户，模型配置 ≤ 30 个/用户 | JSON 文件 + 内存索引足够，不引入 SQLite/Postgres |
| 延迟 | 首屏 JS ≤ 180KB(gz)；页面可交互 ≤ 2.0s（NAS 局域网）；增强首字节 ≤ 15s（取决于用户模型） | 前端不引组件大库；后端流式优先；超时预算逐层递减 |
| 成本 | 用户自带模型与 Key，应用不收款、不代付；零第三方 SaaS 依赖 | 不需要支付/订阅状态机；金额表示法见 §5.2 |
| 合规 | API Key 属敏感信息；用户提示词可能含业务代码；网关已做登录校验 | 密钥密文落盘；不写日志正文；不声明文件授权；数据只留在用户指定模型服务 |
| 团队能力 | 已定 Go + Vue3 + Vite；Go 用标准库即可完成 HTTP/SSE，无框架学习成本 | 后端零第三方依赖，静态链接；前端锁 Vue 3.5 / Vite 5.4 |
| 平台 | fnOS `os_min_version=1.1.3100`；Native；无 Go 运行时；`platform` 只能 x86/arm/all | 二进制随包静态分发；单包双架构交付（ADR-0008），详见 §3.3 |

---

## 3. 架构决策

### 3.1 方案对比（每个都写代价）

#### 决策 A：后端实现与打包方式

| 方案 | 做法 | 优点 | 代价 | 结论 |
|---|---|---|---|---|
| A1 | Go 静态二进制，构建 **x86 / arm 两个 `.fpk`** | 完全符合 manifest 语义与 FAQ 建议；无运行时依赖；单包体积最小；无运行时架构判断逻辑 | 两条构建流水线、开发者中心传两个包、审核占两个名额；CI 需维护矩阵 | v1 选定；**v0.3.0 被 ADR-0008 推翻** |
| A2（v0.3.0 选定） | Go 静态二进制，一个包含双二进制的包，`platform=all`，`cmd/main` 按 `TRIM_SYS_ARCH`（优先）/`uname -m`（兜底）选二进制 | 只传一个包、用户不会装错架构；FAQ 明文留有口子（「必要时分别提供对应产物，并在运行时选择」）；包体 +7MB 可接受 | Manifest 页对 `all` 的严格定义是「仅当不包含特定架构二进制」，审核放行需装机/过审实测；`TRIM_SYS_ARCH` 取值枚举未公开（已用候选枚举+兜底+大声失败护栏） | **v0.3.0 选**（用户拍板，见 ADR-0008） |
| A3 | Node.js + `install_dep_apps=nodejs_v22`，纯 JS 包 `platform=all` | 与官方 Native 案例一致；无需交叉编译 | 依赖平台 Node 运行时版本；SSE/并发能力弱于 Go；已被团队骨架决策排除 | 否（骨架已定 Go） |

> **v0.3.0 变更（ADR-0008）**：产品方拍板单包双架构，A1→A2。`cmd/main` 按 `TRIM_SYS_ARCH` 优先、`uname -m` 兜底选二进制，未知架构 fail loud；CI 校验两个 ELF 的 `e_machine`（62=X86_64 / 183=AARCH64）防编译配错。若审核拒绝 all 包，回退恢复 A1。
> **v0.3.2 加固（装机实测）**：`TRIM_SYS_ARCH` 真机实测为 `x86`（x86_64 内核），匹配列表加入 `x86` 并对取值做小写归一化；`TRIM_SYS_ARCH` 不认识时自动落 `uname -m` 兜底，双源都识别不了才 fail loud（报错同时带两个原始值）；`report_failure` 双写系统临时日志与 `app.log`，启动时向 `app.log` 写一行架构观测记录（原始值/兜底值/所选二进制路径）。

评分（学习成本/生态/部署/扩展/团队熟悉度，权重高/高/高/低/高）：A1 5/4/5/3/5，A2 4/4/3/4/4，A3 5/5/4/3/3。

#### 决策 B：API Key 存储

| 方案 | 做法 | 优点 | 代价 | 结论 |
|---|---|---|---|---|
| B1（选定） | AES-256-GCM 密文 + 0600 文件 + 0700 目录，密钥由 `TRIM_SYS_MACHINE_ID` + 应用固定 salt 经 SHA-256 派生 | 备份/拷贝数据目录不会直接泄露 Key；实现约半天；配置错误大声失败 | 非军工级：能读到机器 ID 的本地攻击者仍可推导密钥；机器 ID 变化会导致旧密文不可解（必须提示重新录入，不许静默清空） | **选** |
| B2 | 明文 JSON + 0600 | 最简单 | data-share 是 Windows ACL，POSIX 权限未必是有效边界；备份即泄露；不满足"加密存储"要求 | 否 |
| B3 | 系统 keyring / 密钥服务 | 操作系统托管，最规范 | **fnOS 文档未公开可用接口**，无法依赖；等于把 MVP 卡在不可核实的能力上 | 否（标注待确认） |

#### 决策 C：增强引擎

| 方案 | 做法 | 优点 | 代价 | 结论 |
|---|---|---|---|---|
| C1（选定） | 服务端内置 system prompt 模板，调用用户配置的模型 | 零额外服务；六要素逻辑可版本化、可测试；用户换模型即换能力 | 增强质量受用户所选模型影响；无法离线 | **选** |
| C2 | 调用外部 Prompt 优化服务 | 可能质量更高 | 引入第三方、密钥与合规问题；违背"数据不出用户指定模型" | 否 |
| C3 | RAG + 提示词库检索 | 可引用高质量范例 | 需向量库与召回调优；MVP 规模不值得 | 否（见 §1.2） |

### 3.2 每个技术决定的「人话 + 代价」

| 决定 | 我选了什么 | 一句话人话 | 改的代价 |
|---|---|---|---|
| 后端打包 | Go 静态二进制，x86 / arm 两个包 | 一个 NAS 只能装对应架构的包，装上就能跑，不用先装运行环境 | 中：改回单包要重构生命周期脚本与构建矩阵 |
| 前端 | Vue 3.5 + Vite 5.4，构建产物随包分发 | 页面就是 NAS 上的一个应用，打开即用 | 低：框架替换不影响后端契约 |
| 访问 | 统一网关 `/app/prompt-enhancer` | 不用开端口、不用记 IP，NAS 登录态直接复用 | 中：后端路由必须兼容带前缀路径 |
| 身份 | 网关 `X-Trim-Userid`，缺失即 401 | 谁的账号谁的数据，应用自己不存密码 | 高：后补账号体系要重写数据归属，MVP 一次定死 |
| 密钥 | AES-GCM 密文 + 0600 文件 | 你填的 Key 存在 NAS 上，备份被拷走也不会明文泄露 | 高：后补加密要迁移历史密钥，MVP 一次做对 |
| 协议 | OpenAI 兼容 + Anthropic 原生双 Provider | 主流供应商都能填，不会被单一协议卡住 | 中：新增协议只需加一个 Provider 实现 |
| 存储 | JSON 文件，按 uid 分目录 | 没数据库，重装/升级就是拷目录 | 中：数据量涨到万级要换 DB |
| 图标 | 全项目锁定 `lucide-vue-next` 内联 SVG，仅 16/20/24 三档；禁止 emoji 当功能图标、禁止混用第二套图标库 | 图标是一套统一线性风格，尺寸只有三档 | 中：中途换库要全量替换引用 |

### 3.3 Go 架构打包：确切结论

**结论（v0.3.0，ADR-0008 推翻双包；v0.3.2 实测加固）：打一个 `.fpk`，manifest `platform=all`；包内 `app/server/` 同时放 `prompt-enhancer-amd64` 与 `prompt-enhancer-arm64` 两个静态 ELF，`cmd/main` 启动时按 `TRIM_SYS_ARCH`（优先，小写归一化，实测含 `x86`）/`uname -m`（兜底）选择，双源都未知才 fail loud。官方依据：FAQ「必要时分别提供对应产物，并在运行时选择」；审核放行需装机实测，被拒回退双包。**

构建命令（Makefile / CI）：

```bash
CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -ldflags="-s -w" -o package/app/server/prompt-enhancer-amd64 ./server/cmd/prompt-enhancer
CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build -trimpath -ldflags="-s -w" -o package/app/server/prompt-enhancer-arm64 ./server/cmd/prompt-enhancer
# manifest platform=all，fnpack build --key/--cert（官方签名，ADR-0009）→ prompt-enhancer-all-<version>.fpk（单包双架构，ADR-0008）
```

必须写进规格的坑：

1. `CGO_ENABLED=0` 不可省略——一旦开了 cgo，二进制动态依赖 glibc，fnOS 上没有 Go 运行时也没有保证的 libc 版本，装上去会起不来。
2. `manifest` 不要声明 `install_dep_apps`（官方运行时列表只有 python312/nodejs_v22/java-21-openjdk，没有 Go）。留空或省略。
3. `install_callback` **不做架构选择**，只做数据目录初始化；架构由用户下载的包决定。
4. 两个包的 `appname` / `version` 必须一致，开发者中心支持同一版本上传多个平台包。
5. `checkport=false` 且不声明 `service_port`：本应用只监听 Unix Socket，不占 TCP 端口。

### 3.4 API Key 加密存储方案

**选定：B1。**

- 密文文件：`<DATA_DIR>/users/u_<uid>/models.json`，文件模式 `0600`，父目录 `0700`。
- 加密：AES-256-GCM，随机 12 字节 nonce 随密文一起存；字段形态 `{"alg":"aes-256-gcm","nonce":"<base64>","ciphertext":"<base64>"}`。
- 密钥派生：`SHA256("prompt-enhancer/v1|" + TRIM_SYS_MACHINE_ID + "|prompt-enhancer-salt-v1")`。salt 是应用内固定常量（不是秘密），目的是域分隔。
- `TRIM_SYS_MACHINE_ID` 缺失时：**启动即失败**，错误写 `TRIM_TEMP_LOGFILE`，退出码 1，**绝不回退到明文存储**。
- 解密失败（机器 ID 变化 / 文件损坏）：对应模型的 `api_key` 标记为 `decrypt_failed`，列表接口返回掩码 `"[密钥需重新录入]"`，使用接口返回 `42206`；**不静默删除、不生成空 Key**。
- 前端永远拿不到明文：列表只返回 `api_key_masked`（形如 `sk-****abcd`）；`api_key` 只在创建/更新请求里作为只写字段出现。
- 不进向导：向导 `password` 字段会变成环境变量，进程环境中可见，故模型配置一律走应用内配置页。
- 风险直说：data-share 使用 Windows ACL（文档明示），`0600` 未必是有效边界；本方案防的是"备份被拷走"和"无意间被读"，**不防同机 root 或能读到机器 ID 的本地攻击者**。这是明确接受的 MVP 风险，写进 §11。

### 3.5 双协议适配层设计

```
                 ┌──────────────────────────────┐
  HTTP handler   │ enhancer.Service             │  组装 system prompt + 六要素校验
                 │  └─ provider.Registry         │  按 model.protocol 选 Provider
                 └──────────────┬───────────────┘
                                │ Provider 接口（唯一公共契约）
              ┌─────────────────┴─────────────────┐
              ▼                                   ▼
   openai.Provider                        anthropic.Provider
   POST {base_url}/chat/completions       POST {base_url}/v1/messages
   （或 /responses，见高级配置）            header: anthropic-version: 2023-06-01
   SSE: choices[0].delta.content           SSE: content_block_delta.delta.text
              └─────────────────┬─────────────────┘
                                ▼
                 归一化 Chunk{Delta, Done, Err}
                 归一化 ProviderError{Kind, Status, Message}
```

Go 接口（唯一签发，后端不得改签名）：

```go
type Provider interface {
    Protocol() string                                   // "openai_compatible" | "anthropic"
    TestConnection(ctx context.Context, m ModelConfig) TestResult
    Stream(ctx context.Context, m ModelConfig, sys, user string) (<-chan Chunk, error)
    Complete(ctx context.Context, m ModelConfig, sys, user string) (string, Usage, error)
}

type Chunk struct { Delta string; Done bool; Err *ProviderError }
type ProviderError struct { Kind string; Status int; Message string } // Kind ∈ timeout|auth|rate_limit|upstream|invalid_response
```

适配要点（写死，不许各自发挥）：

| 项 | OpenAI 兼容 | Anthropic 原生 |
|---|---|---|
| 端点 | `{base_url}/chat/completions`；`capabilities.responses_api=true` 时改 `{base_url}/responses` | `{base_url}/v1/messages` |
| 系统提示位置 | `messages[0] = {role:"system", content:sys}` | 顶层 `system: sys`，`messages` 只放 user |
| 必填参数 | `model`, `messages`, `stream` | `model`, `messages`, `max_tokens`（MVP 固定 4096）, `stream` |
| 请求头 | `Authorization: Bearer <key>`, `Content-Type: application/json` + `capabilities.custom_headers` | 同左 + `anthropic-version: 2023-06-01` |
| 流式事件 | `data: {...}` → `choices[0].delta.content` | `event: content_block_delta` → `delta.text`；`event: message_stop` → 结束 |
| 用量 | `usage.prompt_tokens` / `usage.completion_tokens` | `usage.input_tokens` / `usage.output_tokens` |
| 高级能力标记 | `supports_tools` → 请求里可带 `tools`（MVP 不发送） | 同左 |

**归一化铁律**：Provider 内部无论 panic、返回 error 还是返回带错误的 JSON，公共接口只暴露一种失败表示 `ProviderError`。调用方判断失败的情况必须只有 1 种。上游错误正文**不回传前端**（可能含 Key 片段或内网地址），只回 `Kind` + 安全摘要。

`base_url` 的 SSRF 立场（显式决策）：用户填自己的模型地址是核心功能，本地 Ollama / LM Studio（`127.0.0.1`、`192.168.x`）**必须可用**，因此故意不封内网段；但限制 `http/https`、禁止跟随重定向（跟随则重新校验目标）、连接超时 3s、响应体上限 4MB（流式按总量计）。这是有意的例外，不是遗漏。

### 3.6 能力缝三角闭合

| 能力 | 定义 | 实现 | 消费者 | 默认值 | 失败语义 |
|---|---|---|---|---|---|
| 模型供应商调用 | `provider.Provider` | `openai` / `anthropic` | `enhancer.Service` | `protocol=openai_compatible` | 归一化 `ProviderError`，**零自动重试**（花的是用户的钱） |
| 密钥加解密 | `secrets.Cipher` | `aes-gcm`（machine-id 派生） | `store.Models` | 无默认，缺失 machine id 启动失败 | 启动即失败，绝不回落明文 |
| 会话存储 | `store.SessionRepository` | `jsonfile` | `httpapi` | `DATA_DIR` 必填，缺失启动失败 | 写失败返回 500，不静默丢弃 |
| 场景与模板（v2.0） | `store.SceneRepository` + `enhancer.Skeleton` | `scenes.json` + 内置默认规则集 | `httpapi/scenes.go`、`enhancer.BuildPrompt` | 首次种子 9 项；空表回落默认规则集 | 42207 组合不存在 / 42208 规则非法 / 兜底时 `fallback:true` |
| 提示词增强 | `enhancer.Service` | 内置 system prompt 模板 v1 | `httpapi` | `scene=general`, `task_type=general` | 上游失败透传归一化错误 |
| 网关身份 | `gateway.Identity` | 读 `X-Trim-Userid` | 全部 `/api/v1/*` | **无默认**，缺失即 401 | 40102；本地开发才允许 `DEV_UID` |

> 不写"预留接口"：其他岗位、多模型路由、工具调用均无消费者，不建骨架代码。

### 3.7 默认值解析（显式 resolve 步骤）

```go
// 启动时一次性解析，失败大声退出；run 只接受已解析的 Spec
func Resolve() (Runtime, error) {
    dataDir := requireEnvFirst("TRIM_DATA_SHARE_PATHS", ":")  // 取第一段，缺失即错
    socket := requireEnv("SOCKET_PATH")                        // cmd/main 注入
    prefix  := withDefault("GATEWAY_PREFIX", "/app/prompt-enhancer")
    machine := requireEnv("TRIM_SYS_MACHINE_ID")               // 密钥派生依赖
    return Runtime{...}, nil
}
```

| 配置项 | 默认值 | 取值范围 | 何时该改 |
|---|---|---|---|
| `scene` | `general` | `development` / `general` | 后续开放其他岗位时扩枚举 |
| `task_type` | `general` | 开发6类或 `general` | 同上 |
| `model.timeout_ms` | 30000 | 1000–120000 | 用户模型慢时调大 |
| `enhance.max_tokens` | 4096 | 1024–8192 | 输出被截断时调大 |
| 会话分页 `limit` | 20 | 1–100 | 前端列表页调整 |
| 上游 `base_url` | **无默认**，必填 | http(s) URL | 用户填写 |
| `protocol` | `openai_compatible` | `openai_compatible` / `anthropic` | 供应商决定 |
| 响应格式 | 非流式 | `stream=false/true` | 用户切换 |

### 3.8 校验边界与错误处理

只在九个边界校验：HTTP 请求体、配置文件/`models.json` 读取、上游模型响应 JSON、环境变量、文件路径、网关 Header、SSE 消息、向导值（本应用无敏感向导值）、持久化读取的版本号。**同进程内部调用不校验**。

- 配置错误：加载时立即失败，错误信息指名字段、期望、实际（不打印 Key 值）。
- 用户输入：返回结构化字段错误，定位到具体字段。
- 外部服务：可重试标可重试，**用户付费调用零自动重试**。
- `cmd/main` 启动失败必须先写 `TRIM_TEMP_LOGFILE` 再以非零码退出，不许只写"启动失败"。
- 退出码：`0` 成功/运行中，`1` 失败，`3` status 未运行。

## 3.9 设计边界与 token 唯一来源（与 DESIGN.md 的契约）

> 本节由设计师提案、架构师锁定，前端按此实现，不许漂移。

- **图标库锁定**：全项目只用 `lucide-vue-next` 内联 SVG，尺寸仅 **16 / 20 / 24** 三档；禁止 emoji 作功能图标（Team P0），禁止引入第二套图标库或图标字体。
- **设计 token 唯一来源**：`DESIGN.md` 顶部 YAML（`colors` / `typography` / `rounded` / `spacing` / `container` / `components`）。组件只引用 token，**不写裸值**。CSS 变量文件已由设计师从该 YAML 导出到 `web/src/styles/tokens.css`（light/dark 两套 + `prefers-reduced-motion` 归零块，80 处 `var()` 引用），前端只 import、不许自行新增色值或字号，也不许手抄 `DESIGN.md`。
- **强调色**：`#2b67b6`（B 端工具蓝，非紫）。编排单默认的 `#4c3aa6` 紫罗兰已按 Team P0 弃用；禁止紫→粉渐变（Team P0）。对比度实测：正文 16.54:1 / 次要 5.26:1 / 主色文字 5.65:1，均 ≥ 4.5:1。
- **字体**：拉丁 Geist / 中文 PingFang SC（回落 Noto Sans SC、system-ui）/ 代码 JetBrains Mono；**字重上限 500**。
- **深色主题**：dark token 值（ink-blue-dark：bg `#111418` / surface `#181b20` / ink `#f4f5f5` / muted `#a6acb4` / accent `#5c95e0`）已在 `DESIGN.md` 定义；MVP 前端接 `prefers-color-scheme` 自动切换，**不做手动切换控件**（避免范围蔓延）。
- **变更路径**：设计 token 变更先改 `DESIGN.md` YAML 并重新导出，再改前端引用；架构师不单独签发色值。

---

## 4. 目录树

### 4.1 源码仓库（开发态）

```
D:/xiaohu/po/
├── SPEC.md                              # 本文件（Phase 1 交付）
├── openapi.yaml                         # OpenAPI 3.0.3，前后端唯一接口契约
├── README.md
├── Makefile                             # build-amd64 / build-arm64 / build / package / dev
├── web/                                 # Vue3 + Vite 前端
│   ├── package.json                     # vue 3.5.x / vite 5.4.x / pinia 2.2.x / lucide-vue-next 0.468.x
│   ├── vite.config.ts                   # base='/app/prompt-enhancer/'，dev proxy → localhost:8080
│   ├── tsconfig.json
│   ├── index.html
│   └── src/
│       ├── main.ts
│       ├── App.vue
│       ├── api/client.ts                # fetch 封装，统一信封解析
│       ├── api/types.ts                 # 由 openapi.yaml 生成/手抄，字段名与契约一致
│       ├── views/HomeView.vue           # 输入 + 场景选择 + 增强结果
│       ├── views/ModelListView.vue      # 模型 CRUD + 测试连接
│       ├── views/HistoryView.vue        # 会话列表 + 详情 + 删除
│       ├── components/EnhanceResult.vue
│       ├── components/ModelForm.vue     # 「添加模型」弹窗
│       ├── stores/app.ts                # pinia
│       ├── styles/tokens.css            # 设计师已导出，含 light/dark + reduced-motion，前端只 import
│       └── styles/base.css
├── server/                              # Go 后端（仅标准库）
│   ├── go.mod                           # go 1.23
│   └── cmd/prompt-enhancer/main.go      # 汇编依赖、启动 HTTP over Unix Socket
│   └── internal/
│       ├── runtime/config.go            # Resolve()：环境变量解析与失败大声退出
│       ├── gateway/identity.go          # X-Trim-Userid 提取 + uid sanitize
│       ├── httpapi/router.go            # 注册 /api/v1/* 与 /app/prompt-enhancer/api/v1/*
│       ├── httpapi/envelope.go          # {code,data,message} + 错误码
│       ├── httpapi/models.go            # 模型 CRUD / 测试连接 handler
│       ├── httpapi/enhance.go           # 非流式 + SSE handler
│       ├── httpapi/sessions.go          # 会话 handler
│       ├── model/model.go               # ModelConfig / Session / 错误类型
│       ├── provider/provider.go         # Provider 接口 + Chunk/ProviderError + Registry
│       ├── provider/openai.go           # OpenAI 兼容（含 responses_api 分支）
│       ├── provider/anthropic.go        # Anthropic 原生
│       ├── secrets/cipher.go            # AES-256-GCM + machine-id 派生
│       ├── store/models.go              # models.json 读写 + 原子替换 + 文件锁
│       ├── store/sessions.go            # 按 uid 分目录
│       └── enhancer/prompt.go           # system prompt 模板 v1 + 六要素校验
├── package/                             # fnpack 包模板（由 fnpack create 生成后改造）
│   ├── manifest                         # platform=all（v0.3.0 单包双架构，ADR-0008）
│   ├── config/privilege
│   ├── config/resource
│   ├── wizard/config                    # 仅 tips 提示，无密钥字段
│   ├── cmd/main                         # start/stop/status
│   ├── cmd/install_callback             # 数据目录初始化（幂等，不做架构选择）
│   ├── cmd/upgrade_callback             # 清理陈旧 PID/Socket（幂等）
│   ├── app/ui/config                    # 统一网关入口
│   ├── app/ui/images/icon_64.png
│   ├── app/ui/images/icon_256.png
│   ├── app/server/                      # 构建时放入静态二进制
│   ├── app/www/                         # 构建时放入 web/dist
│   ├── ICON.PNG                         # 64×64，sRGB，≤1024KB
│   └── ICON_256.PNG                     # 256×256，sRGB，≤1024KB
├── docs/decisions/
│   ├── ADR-0001-go-dual-package.md
│   ├── ADR-0002-api-key-encryption.md
│   ├── ADR-0003-dual-provider.md
│   └── ADR-0004-no-openapi-scope.md
└── scripts/gates/                       # 从专家包 templates/gates 复制，Phase 2 对账
```

### 4.2 文件组织硬规则（写进代码评审）

- 单文件 ≤ 300 行；超过按资源/职责拆分。
- `server/cmd/*/main.go` 只做依赖装配，不写业务逻辑。
- 后端按资源分包（`models` / `sessions` / `enhance`），前端按视图分包，不搞跨层 import。
- 前端不许出现 `v-html`；不许用 emoji 当功能图标；只引 `lucide-vue-next` 内联 SVG，尺寸只用 16/20/24 三档，不混第二套图标库。
- 组件只引用 `DESIGN.md` 顶部 YAML 的 token，不写裸色值/字号/圆角/间距；token 唯一来源是 `DESIGN.md`，前端不得自行新增色值。
- 禁止紫→粉渐变；禁止"赋能/一站式/智能化体验"这类占位文案。

### 4.3 安装后路径与环境变量

| 路径 / 变量 | 值 | 用途 |
|---|---|---|
| `TRIM_APPDEST` | `/var/apps/prompt-enhancer` | 应用文件 + `app.sock` |
| `TRIM_PKGVAR` | `/volN/@appdata/prompt-enhancer` | `app.log` / `app.pid` |
| `TRIM_DATA_SHARE_PATHS` | `/volN/...` 第一段 | 用户数据与密钥文件根目录 `DATA_DIR` |
| `SOCKET_PATH` | `${TRIM_APPDEST}/app.sock` | Go HTTP 服务监听 |
| `GATEWAY_PREFIX` | `/app/prompt-enhancer` | 前端 base 与后端路由前缀 |
| `TRIM_SYS_MACHINE_ID` | 系统提供 | 密钥派生输入 |
| `TRIM_TEMP_LOGFILE` | 系统提供 | 启动失败的用户可见原因 |
| `DEV_UID` | 仅本地开发设置 | 本地无网关 Header 时的模拟 uid；打包环境**禁止**使用 |

---

## 5. 数据模型

## 5.1 数据归属维度

**归属维度：`uid`（来自网关 Header `X-Trim-Userid`）。** 所有文件按 uid 分目录；文件名中的 uid 只允许 `[0-9]+`，其余字符直接拒绝（不替换为 `_`，避免碰撞）；缺失 Header 返回 401。数据访问层统一注入 uid 路径，业务 handler 不许自己拼路径。前端传来的 uid 一律忽略。

## 5.2 金额表示法

本应用**不收款、不代付、不记账**，不涉及金额字段。若后续版本引入计费，金额一律用整数分（`amount_cents`，`int64`），**禁止浮点**，服务端计算，不信任前端传值。本期 openapi.yaml 中无金额字段。

## 5.3 事务边界

无数据库，用「临时文件 + fsync + `os.Rename` 原子替换」模拟单文件事务。以下语句必须作为一个整体，中途失败则保留旧文件、返回 500：

1. 写同目录临时文件（模式 0600，随机名，排除用户可控路径）
2. 写完后 `Sync()` 文件
3. `Rename()` 覆盖目标文件
4. `Sync()` 父目录

多文件不做跨文件原子性：创建会话时先写会话文件再更新 `index.json`，若第二步失败，下次启动以会话文件为准重建索引（允许索引短暂滞后，不允许数据丢失）。

## 5.4 文件路径与结构

```
<DATA_DIR>/
├── schema_version.json                  # {"version":1}
└── users/
    └── u_<uid>/
        ├── models.json                  # 0600，API Key 密文
        ├── scenes.json                  # 0600，v2.0 场景与模板（见 §15.1）
        ├── settings.json                # 0600，默认模型 / 默认场景
        └── sessions/
            ├── index.json               # 摘要列表
            └── <session_uuid>.json      # 单会话完整内容
```

v2.0 新增 `scenes.json`（结构、种子、兜底、锁与原子替换规则见 §15.1）。它与 `models.json` / `sessions/` 同属 uid 私有数据，写入统一走 §5.3 的原子替换与文件锁。

`models.json`：

```json
{
  "version": 1,
  "items": [
    {
      "id": "uuid-v4",
      "name": "我的 DeepSeek",
      "protocol": "openai_compatible",
      "base_url": "https://api.deepseek.com/v1",
      "api_key": {"alg":"aes-256-gcm","nonce":"...","ciphertext":"..."},
      "model_name": "deepseek-chat",
      "capabilities": {"tools":false,"images":false,"multimodal":false,"responses_api":false},
      "custom_headers": {},
      "timeout_ms": 30000,
      "created_at": "2026-12-09T10:00:00+08:00",
      "updated_at": "2026-12-09T10:00:00+08:00"
    }
  ]
}
```

`settings.json`：`{"version":1,"default_model_id":"uuid 或 null","default_scene":"general"}`。

`<session_uuid>.json`：

```json
{
  "id": "uuid-v4",
  "uid": "1000",
  "scene": "development",
  "task_type": "code_review",
  "model_id": "uuid-v4",
  "model_name": "deepseek-chat",
  "input": "帮我看看这段代码有没有问题",
  "enhanced": "## ① 输入信息\n...",
  "usage": {"prompt_tokens": 120, "completion_tokens": 380},
  "created_at": "2026-12-09T10:00:00+08:00"
}
```

`index.json`：`{"version":1,"items":[{"id":"...","scene":"...","task_type":"...","preview":"前 60 字","created_at":"..."}]}`，按 `created_at` 倒序，最多 1000 条，超出删除最旧会话文件。

字段约定：时间统一 RFC3339 带时区；状态用固定枚举字符串；`deleted_at` 语义用文件删除（本应用无审计需求，会话删除即物理删除，明确告知用户不可恢复）。

## 5.5 数据演进与备份

- `schema_version.json` 版本不匹配时**拒绝读取并提示**，不猜结构、不静默迁移；迁移脚本单独发布（`cmd/upgrade_callback` 调 `prompt-enhancer migrate --data-dir ...`）。
- 只增字段、不改类型、不删字段；确需删字段走 expand → migrate → contract 三阶段。
- **RPO**：最近一次成功写入之前的数据；原子替换 + fsync 保证进程崩溃最多丢 1 次未提交写入。
- **RTO**：≤ 5 分钟（重启应用或重装同版本包即可从 data-share 恢复；二进制随包，无外部依赖）。
- 备份范围六类：数据库 **无**；对象存储 **无**；配置 `models.json` + `settings.json`；密钥 `models.json` 内的密文（随配置一起备份）；定时任务 **无**；第三方 **无本地状态**（模型侧数据由供应商负责）。
- 恢复路径：管理员在 fnOS 应用中心停止应用 → 从备份恢复 `<DATA_DIR>` 整个目录（保持 0700/0600）→ 启动应用 → 若 `schema_version` 不匹配则按提示执行迁移。
- **RPO/RTO 目前是架构建议值，需业务方（团队负责人）确认后写入本文件**（见 §11 R1）。

---

## 6. API 契约

> 机器可读版本见 `openapi.yaml`。本节与人读版冲突以 openapi.yaml 为准；两者必须同步修改。

### 6.1 通用约定

- 基路径：网关下 `/app/prompt-enhancer/api/v1`；后端同时注册 `/api/v1`（本地开发直连 8080 用）。
- 统一响应信封：`{"code":0,"data":{...},"message":""}`；`code=0` 成功，非 0 见 §6.4。
- 认证：网关注入 `X-Trim-Userid`（必填）、`X-Trim-Isadmin`、`X-Trim-Username`；后端**忽略**客户端自称 uid。
- 内容类型：请求 `application/json`，流式响应 `text/event-stream`。
- 时间格式：RFC3339。
- 分页：`?page=1&limit=20`，`limit` 上限 100；响应带 `total/page/limit/hasMore`。
- 幂等：`POST /models` 以 `name` 在 uid 内唯一（重复返回 409）；`POST /enhance*` **不可重试**（会产生费用）；`DELETE` 幂等。
- 错误响应也走信封，HTTP 状态码与 `code` 同时给出。

### 6.2 端点清单

| Method | Path | 说明 | 成功 |
|---|---|---|---|
| GET | `/api/v1/health` | 启动就绪探针（供 cmd/main 调用，无需鉴权） | 200 |
| GET | `/api/v1/models` | 模型列表（Key 掩码；v2.8 增 `?group_id=` 服务端筛选） | 200 |
| POST | `/api/v1/models` | 新增模型 | 201 |
| PATCH | `/api/v1/models/{id}` | 修改模型（部分字段） | 200 |
| DELETE | `/api/v1/models/{id}` | 删除模型 | 204 |
| POST | `/api/v1/models/test` | 测试连接 | 200（结果含 ok） |
| GET | `/api/v1/models/available/{id}` | 指定模型配置对应上游的可用模型列表（v2.6） | 200（结果含 ok） |
| POST | `/api/v1/models/available` | 按未保存的内联配置拉上游模型列表（v2.7） | 200（结果含 ok） |
| POST | `/api/v1/models/import` | 同一供应商配置一次导入多个模型（v2.7；v2.8 起只由保存动作调用） | 200（含 created/failed） |
| GET | `/api/v1/model-groups` | 模型分组列表（v2.8，sort_order 降序） | 200 |
| POST | `/api/v1/model-groups` | 新建分组（v2.8） | 201 |
| PATCH | `/api/v1/model-groups/{id}` | 重命名/调整排序（v2.8） | 200 |
| DELETE | `/api/v1/model-groups/{id}` | 删除分组（v2.8，成员回落未分组，不删模型） | 204 |
| POST | `/api/v1/models/batch-delete` | 批量删除模型（v2.9，部分成功合法） | 200 |
| POST | `/api/v1/models/batch-status` | 批量启用/禁用（v2.9，`enabled` 必填） | 200 |
| POST | `/api/v1/models/batch-group` | 批量归入分组（v2.9，`group_id` 空串=未分组） | 200 |
| POST | `/api/v1/enhance` | 非流式增强 | 200 |
| POST | `/api/v1/enhance/stream` | SSE 流式增强 | 200 (SSE) |
| GET | `/api/v1/sessions` | 会话列表（分页） | 200 |
| GET | `/api/v1/sessions/{id}` | 会话详情 | 200 |
| DELETE | `/api/v1/sessions/{id}` | 删除会话 | 204 |
| GET | `/api/v1/scenes` | 场景与模板列表（v2.0，含 `fallback`） | 200 |
| GET | `/api/v1/scenes/{id}` | 场景/任务组合详情（v2.0） | 200 |
| POST | `/api/v1/scenes` | 新增场景/任务组合（v2.0） | 201 |
| PATCH | `/api/v1/scenes/{id}` | 修改组合与工作规则（v2.0） | 200 |
| DELETE | `/api/v1/scenes/{id}` | 删除组合，可删内置项（v2.0） | 204 |

> v2.0 新增 5 个端点，完整契约见 §15.3 与 `openapi.yaml` / `API.md`。**v1 的 11 个端点一个未改**。

### 6.3 关键端点详情

**POST /api/v1/models**

```json
{
  "name": "我的 DeepSeek",
  "protocol": "openai_compatible",
  "base_url": "https://api.deepseek.com/v1",
  "api_key": "sk-xxxxxxxx",
  "model_name": "deepseek-chat",
  "capabilities": {"tools":false,"images":false,"multimodal":false,"responses_api":false},
  "custom_headers": {"X-Custom": "value"},
  "timeout_ms": 30000
}
```

响应 `data` 为模型对象，**不含 `api_key`**，含 `api_key_masked`。`custom_headers` 最多 10 项，header 名只允许 `[A-Za-z0-9-]+`，禁止覆盖 `Authorization`/`Host`/`Content-Length`。

**PATCH /api/v1/models/{id}**：字段全可选；`api_key` 省略=保持原值，空字符串=清空；`capabilities` 为整体替换。

**POST /api/v1/models/test**

```json
{"model_id": "uuid"}   // 或内联新建：{"protocol":"...","base_url":"...","api_key":"...","model_name":"..."}
```

响应：`{"ok":true,"latency_ms":842,"message":""}`；失败时仍返回 HTTP 200 + `{"ok":false,"reason":"auth","message":"鉴权失败（401）"}`（测试连接失败是预期业务结果，不是服务端错误）。`reason ∈ timeout|auth|rate_limit|upstream|invalid_response|invalid_config`。**绝不回显 Key 或上游原始错误正文。**

**GET /api/v1/models/available/{id}**（v2.6）

拉取指定已配置模型对应上游的真实可用模型列表：OpenAI 兼容走 `GET {base_url}/models`，Anthropic 走 `GET {base_url}/v1/models?limit=100`；预算 30s，返回按 `id` 去重升序。响应：`{"ok":true,"models":[{"id":"deepseek-chat","owned_by":"deepseek"}]}`。**上游失败是预期业务结果**：HTTP 200 + `{"ok":false,"models":[],"message":"获取模型列表失败：<安全摘要>"}`；密钥需重录、协议不支持目录、空列表同理各有明确 `message`。绝不回显 Key 或上游原始错误正文。列表只作选择参考，生成调用链仍走既有已配置模型，不落盘。前端只在「添加/编辑模型」弹窗内按需提供目录浮层（编辑态单选回填 `model_name`）；AI 生成面板与增强工作台只用已配置模型的 select，不展示目录，避免重复控件。目录不可用时回落手输，不锁死表单；鉴权失败（`auth`）与本地密钥解密失败的 `message` 均为可操作指引（在 ③ API Key 填入有效密钥后重试），不回显上游正文或密钥。

**POST /api/v1/models/available**（v2.7）

用请求体里的**未保存内联配置**（`protocol`/`base_url`/`api_key`/`custom_headers`）拉同一份上游目录，语义与响应同 GET 端点；供新增模型弹窗在保存前预览并批量勾选，无需先创建一条模型记录。配置校验失败或上游失败一律 HTTP 200 + `ok=false` + 安全 `message`，与 `POST /models/test` 同范式。**编辑态在 API Key 输入框填入新值时走此端点**（用表单当前值而非已存密文），使密钥失效后无需先保存即可重试拉列表。

**POST /api/v1/models/import**（v2.7）

请求 `{"base":{"protocol":"...","base_url":"...","api_key":"...","timeout_ms":30000},"model_names":["m-a","m-b"]}`，响应 `{"created":[<ModelView>],"failed":[{"model_name":"m-b","reason":"..."}]}`。按同一供应商配置一次创建多条模型：显示名默认取模型名，与现有显示名冲突自动加 `-2`…`-9` 后缀（只改显示名，`model_name` 保持上游原值）；`model_names` 为空返回 40001。**部分成功是合法结果**，每条独立判定、已写入的不回滚，只有全部失败才返回 40901。**已有模型数计入 30 个上限**，超出与同一 `(base_url, model_name)` 已配置的条目进 `failed`，不产生重复配置；前端目录浮层同步把已配置项禁勾并标注「已添加」，后端兜底。

**GET /api/v1/model-groups**、**POST /api/v1/model-groups**、**PATCH/DELETE /api/v1/model-groups/{id}**（v2.8）

分组是独立资源，落 `users/u_<uid>/groups.json`（0600，原子替换+文件锁），按 `sort_order` 降序返回（同值按 `created_at`/`id` 稳定兜底）。`name` 1–30 字符、uid 内唯一、最多 20 个；重名 40901，空名/超长/超限 40001，不存在 40401，不新增错误码。**删除分组绝不级联删除模型**：只把成员 `group_id` 置空，模型记录、API Key 密文与历史会话全部保留。

`ModelWrite` / `Model` 增可选 `group_id`（空串=未分组），旧 `models.json` 无此字段时视为未分组，**零数据迁移**、版本号不变、无需重加密密文；归类不影响 `configKey` 去重规则。指向不存在的分组返回 40001。`GET /api/v1/models?group_id=<id>` 服务端筛选：参数存在即筛选，空值专指未分组，不传=全部。

前端硬规则：**勾选不发请求、保存才导入**；**删除分组不删模型**。模型管理页提供分组筛选条（带各自计数）、分组 CRUD、行内「移动到分组」；添加/编辑模型弹窗提供分组选择并继承到批量导入。所有引用模型的位置（增强工作台、AI 生成面板、场景表单跳转链、目录「已添加」标记、历史详情模型名）统一走 `gotoModel` / `gotoGroup` 一次性定位状态：切到模型管理页、必要时自动切换分组、滚动到目标行并高亮；目标已删给明确 toast，不静默、不报错。

**POST /api/v1/models/import**（v2.8 补充）

导入只由「保存模型」动作触发，目录浮层不再有导入按钮。`base` 必须携带完整高级配置（capabilities / timeout_ms / custom_headers / max_input_tokens / max_output_tokens / group_id），服务端在写入前整批校验，任一非法返回 40001 且 **0 条创建**，不出现「部分导入了但配置错」。一次保存只发一次导入请求；部分成功仍是合法结果，已写入不回滚，`created/failed` 明细如实返回。断网失败保留勾选与已填高级项，用户手动重试，绝不自动重发导入。

**POST /api/v1/models/batch-delete**、**POST /api/v1/models/batch-status**、**POST /api/v1/models/batch-group**（v2.9）

三个批量端点各司其职、与 `POST /models/import` 同范式：请求分别带 `ids[]`、`ids[]+enabled`(布尔必填)、`ids[]+group_id`(必填，空串=未分组)，响应统一 `{"succeeded":<int>,"failed":[{"id":"...","reason":"..."}]}`。`ids` 去重后最多 30 项，空数组/非法 id/缺 `enabled`/缺 `group_id`/指向不存在分组返回 40001 且 0 条变更。整批变更在**单次文件锁**内完成，不产生中间态、不重复加解密；不存在的 id 只进 `failed`，不中断同批其他条目，**部分成功是合法结果**，不新增错误码。单条「移动到分组」复用批量归类端点（`ids` 长度为 1）。

`ModelWrite` / `Model` 增可选 `enabled`（布尔）：落盘用 `enabled,omitempty` 指针区分「旧数据未设置」与「显式停用」，旧 `models.json` 无此字段时服务端按 `true` 派生，**零迁移**、无需重加密密文。POST 省略=启用，PATCH 省略=保持原值；单条切换直接复用 `PATCH /api/v1/models/{id}` 的 `enabled` 字段，不新增端点。停用只影响工作台与生成面板的模型可选列表（`usableModels`），不改配置、密钥密文与历史会话；已选中模型被停用时前端收敛到第一个可用模型，避免拿停用 ID 提交。

模型管理页硬规则：**批量删除必须二次确认**（写明不可恢复、列出待删名称）；批量归类必须选择目标分组；启用/停用可直接执行但必须给结果反馈。批量条提供多选/全选当前/清空、处理中锁定、成功/部分失败/失败三类反馈；筛选或刷新后剔除失效勾选；与单条编辑/删除/测试/归类互不冲突。

**POST /api/v1/enhance**

```json
{
  "input": "帮我重构这段 Python 代码",
  "scene": "development",
  "task_type": "code_refactor",
  "model_id": "uuid",
  "stream": false
}
```

`input` 长度 1–8000 字符；`scene` ∈ `development|general`；`task_type` 按 §7.1 枚举。响应 `data`：

```json
{
  "id": "session-uuid",
  "enhanced": "## ① 输入信息\n...",
  "elements": {"input_info":"...","goal":"...","context":"...","constraints":"...","output_structure":"...","acceptance":"..."},
  "usage": {"prompt_tokens":120,"completion_tokens":380},
  "created_at": "2026-12-09T10:00:00+08:00"
}
```

`elements` 由服务端按 `## ① ...` 标题切分得到；切分失败（模型没按格式输出）时 `elements` 各字段为空字符串但 `enhanced` 原样返回，并在 `message` 里给 `"输出未完全符合六要素格式"`——**不重试**（避免重复计费）。

**POST /api/v1/enhance/stream**：请求体同上（`stream` 可省略）：

```
data: {"type":"delta","text":"## ① 输入信息\n"}
data: {"type":"delta","text":"..."}
data: {"type":"done","id":"...","elements":{...},"usage":{...},"created_at":"..."}
data: {"type":"error","code":42201,"message":"上游服务不可用"}

data: [DONE]
```

前端把 `delta.text` 逐块追加；收到 `error` 事件时停止并显示错误；`[DONE]` 后关闭连接。会话在 `done` 时落盘。

**GET /api/v1/sessions**：`?page=1&limit=20`，`data={"items":[...],"total":..,"page":..,"limit":..,"hasMore":false}`。

### 6.4 错误码

| HTTP | code | 含义 | 前端处理 |
|---|---|---|---|
| 400 | 40001 | 参数错误（字段名在 message 中） | 表单高亮 |
| 401 | 40102 | 缺失 `X-Trim-Userid` / 未通过网关 | 提示从 NAS 入口打开 |
| 404 | 40401 | 资源不存在（或不属于当前 uid） | 列表刷新 |
| 409 | 40901 | 同名模型已存在 | 提示改名 |
| 409 | 40902 | 场景/任务组合 `(scene_key, task_type)` 已存在（v2.0） | 提示改 key 或改任务类型 |
| 413 | 41301 | 请求体过大 | 缩短输入 |
| 422 | 42201 | 上游不可用 | 稍后重试（用户主动） |
| 422 | 42202 | 上游鉴权失败 | 检查 Key |
| 422 | 42203 | 上游限流 | 稍后重试 |
| 422 | 42204 | 上游响应格式非法 | 换模型 |
| 422 | 42205 | 未选择模型 / 无默认模型 | 去模型页配置 |
| 422 | 42206 | 密钥解密失败 | 重新录入 Key |
| 400 | 42207 | 场景/任务类型不支持；**v2.0 起含「组合不存在或已被删除」** | 去「场景与模板」新建或选其他组合 |
| 422 | 42208 | 工作规则非法（**v2.1 解禁后仅剩**：超 8000 字符 / key 或 label 非法；六节标题与 `{{` 已不受限） | 定位到 rules 字段高亮 |
| 422 | 42209 | AI 生成结果不符合要求（JSON 解析失败 / 字段缺失 / 类型或格式不符），零重试（v2.1） | 提示重新生成或手动填写 |
| 504 | 50401 | 上游超时 | 调大 timeout_ms 或换模型 |
| 500 | 50001 | 服务端内部错误 | 看日志，不暴露细节 |

### 6.5 超时预算表（外层 > 内层）

| 层 | 超时 |
|---|---|
| 浏览器整体读取（SSE） | 120s |
| Go HTTP handler 总时限 | 90s |
| Provider 流式最长时长 | 85s |
| Provider 非流式总时限 | 60s |
| Provider 首字节 | 15s |
| 测试连接 | 8s |
| TCP/TLS 连接 | 3s |

---

## 7. AI 能力调用设计

> **v2.0 覆盖说明**：本节保留 v1 模板作为「内置默认规则集」的来源与历史基线。v2.0 起模板拆成
> 「服务端固定骨架 + 用户可编辑工作规则段」，场景/任务枚举改为从 `scenes.json` 动态读取，
> 兜底规则见 **§15.1**；实现以 §15.1 为准。六节标题与 `ParseElements` 行为**不变**。

### 7.1 System Prompt 模板 v1（服务端内置，版本化；v2.0 降级为内置默认规则集）

> 历史段落（v1 模板，v2.4 起已移除 `{{SCENE_LABEL}}`/`{{SCENE_KEY}}`/`{{TASK_LABEL}}` 占位符，统一以 `{{ 用户输入的内容 }}` 作输入嵌入点，见 §15.1.2）。

变量：`{{SCENE_LABEL}}`、`{{SCENE_KEY}}`、`{{TASK_LABEL}}`，服务端替换；用户输入作为 **user message**，不放进 system prompt（便于缓存）。

```
你是「提示词结构增强器」。你的唯一任务：把用户给出的一句模糊需求，改写为一份清晰、可执行、易理解的提示词。不要替用户完成任务本身，只输出增强后的提示词。

【当前场景】{{SCENE_LABEL}}（{{SCENE_KEY}}）
【任务类型】{{TASK_LABEL}}

【工作规则】
1. 输出必须依次包含下列六节，顺序固定，标题逐字一致：
   ## ① 输入信息
   ## ② 目标
   ## ③ 上下文
   ## ④ 约束条件
   ## ⑤ 输出结构
   ## ⑥ 验收标准
2. ① 输入信息：列出完成任务所需的材料、数据与前置条件。用户没给但推断需要的，写「[假设] …」。
3. ② 目标：一句话，动词开头，可验证，不写空泛形容词。
4. ③ 上下文：背景、使用者/读者、运行环境、已知限制。
5. ④ 约束条件：技术栈、规范、禁止事项、边界。无法确定的写「[待确认] …」。
6. ⑤ 输出结构：明确格式、层级、长度与交付物形态。
7. ⑥ 验收标准：3–6 条，每条能用「是/否」判定，写成 "- [ ] …"。
8. 缺失信息处理：不得反问用户。基于场景合理推断，但凡推断必须带 [假设] 或 [待确认]，禁止把推断写成既定事实。
9. 禁止臆造：不得编造 API、库名、版本号或事实；不确定就写 [待确认]。
10. 代码场景（scene=development）额外要求：在「④ 约束条件」写明目标语言/框架版本，用户未指定则写 [假设]；「⑥ 验收标准」必须包含可编译/可运行或边界用例覆盖相关条目。
11. 语言：与用户原始需求一致；技术术语保留原文。
12. 篇幅：六节合计 300–800 字；验收标准不超过 6 条。
13. 只输出上述六节 Markdown，不要前言、解释、总结，不要用代码块包裹整份输出。

user message:
原始需求：
<{{USER_INPUT}}>

请按上述规则输出六节增强后的提示词。
```

场景与任务类型枚举（**v1 写死；v2.0 起降级为首次初始化的 9 项内置种子，见 §15.1**）：

| scene | task_type | 标签 | 输出骨架 |
|---|---|---|---|
| `development` | `code_generate` | 代码生成 | 六节 |
| `development` | `code_debug` | 代码调试 | 六节 |
| `development` | `code_refactor` | 代码重构 | 六节 |
| `development` | `code_review` | 代码审查 | 六节 |
| `development` | `code_explain` | 代码解释 | 六节 |
| `development` | `solution_design` | 方案设计 | 六节 |
| `development` | `prompt_enhance` | 通用 | **独立提示词**（不套六要素，见 §15.1.2） |
| `general` | `prompt_polish` | 润色增强 | **独立提示词**（不套六要素，见 §15.1.2） |
| `general` | `prompt_enhance` | 提示词增强 | **独立提示词**（不套六要素，见 §15.1.2） |

v1 时其他组合返回 `42207`、选择器由 `web/src/api/types.ts` 内的常量驱动。**v2.0 起选择器改由 `GET /api/v1/scenes` 驱动，用户可增删改这 9 项（含删除内置项）；引用已删除组合仍返回 42207；全部删光时回落内置默认规则集而不报 42207。**

### 7.2 两种请求格式适配（写死）

**OpenAI 兼容**（默认）：

```http
POST {base_url}/chat/completions
Authorization: Bearer <api_key>
Content-Type: application/json

{"model":"deepseek-chat","messages":[{"role":"system","content":"<system prompt>"},{"role":"user","content":"<user message>"}],"stream":true,"max_tokens":4096}
```

`capabilities.responses_api=true` 时改走 `POST {base_url}/responses`，入参用 `{"model":..,"instructions":"<system prompt>","input":"<user message>","stream":true,"max_output_tokens":4096}`，流事件从 `response.output_text.delta` 取。**该分支属于高级配置，文档未公开各供应商的具体差异 → 标注「文档未公开，需实测」**，MVP 默认关闭。

**Anthropic 原生**：

```http
POST {base_url}/v1/messages
x-api-key: <api_key>
anthropic-version: 2023-06-01
Content-Type: application/json

{"model":"claude-...","system":"<system prompt>","messages":[{"role":"user","content":"<user message>"}],"max_tokens":4096,"stream":true}
```

注意 Anthropic 用 `x-api-key` 而非 Bearer（部分兼容实现也接受 Bearer，本实现固定用 `x-api-key`）；`system` 是顶层字段；`max_tokens` 必填。

### 7.3 流归一化

两个 Provider 的 SSE 都在各自文件内解析成 `Chunk{Delta, Done, Err}`，`enhancer.Service` 只消费统一 Chunk。`bufio.Scanner` 缓冲 1MB，逐行解析 `data:`（Anthropic 还要看 `event:`），遇到非 JSON 行跳过，累计 Delta 写入会话。上游提前断流且无 `message_stop`/`[DONE]` 时，标记 `Kind=invalid_response` 并回 `42204`，**已产出内容保留但不落盘**（避免半截结果污染历史）。

---

## 8. fnOS 包配置定值

### 8.1 manifest（x86 包；arm 包仅改 `platform`）

```ini
appname=prompt-enhancer
version=0.1.0
display_name=ai提示词增强器
desc="<文本兜底描述>（HTML，含 <img src='data:image/webp;base64,<16331 字符 data URI>'> 赞赏码 + 文字兜底）"
maintainer=hgc357341051
distributor=hgc357341051
source=thirdparty
platform=all
desktop_uidir=ui
desktop_applaunchname=prompt-enhancer.main
os_min_version=1.1.3100
ctl_stop=true
checkport=false
disable_authorization_path=true
```

**`desc` 完整值以 `package/manifest` 为准**（该行 16461 字符，内联 `.design/reward-datauri.txt` 的 WebP data URI，用单引号 HTML 属性 + 外层双引号包裹）。构成：文字兜底描述 → `<br>` → `<img src='data:image/webp;base64,…' alt='赞赏码' width='420' height='420'>` → `<br>` → 「若图片未显示，请打开应用「关于」页查看赞赏码。」。`maintainer_url` / `distributor_url` **已移除**：用户未提供，不许编造 URL（见 §15.7 待确认）。documented 依据：manifest 文档写「`desc` 必要时可以使用 HTML 内容」，并列出 `distributor` 为合法字段。

**fnOS 详情是否渲染 data URI 未公开，需装机实测；不渲染时保留文字兜底 + 应用内「关于」页**（见 §0.2 第 6 条、§15.4）。另外 manifest 解析器对 16K 长行、值内 `;`（MIME 类型自带）与 `=`（base64 填充）的处理亦未公开，已列入 §15.7 待确认。

不声明 `service_port`（只监听 Unix Socket）；不声明 `install_dep_apps`（无 Go 运行时依赖）。`disable_authorization_path=true` 因为本应用不需要用户授权文件目录。

### 8.2 config/privilege

```json
{
  "defaults": {"run-as": "package"},
  "username": "promptenhancer",
  "groupname": "promptenhancer"
}
```

不使用 root、不加入任何 `join-groups`。

### 8.3 config/resource

```json
{
  "data-share": {
    "shares": [{"name": "prompt-enhancer/data"}]
  }
}
```

运行时从 `TRIM_DATA_SHARE_PATHS` 第一段取路径；不做文件管理器暴露给其他应用（不配 `permission`）。

### 8.4 app/ui/config

```json
{
  ".url": {
    "prompt-enhancer.main": {
      "title": "ai提示词增强器",
      "icon": "images/icon_{0}.png",
      "type": "iframe",
      "protocol": "",
      "gatewayPrefix": "/app/prompt-enhancer",
      "gatewaySocket": "app.sock",
      "url": "/app/prompt-enhancer",
      "allUsers": true
    }
  }
}
```

入口 ID 与 `desktop_applaunchname` 一致；`protocol`/`port` 在网关模式下被忽略。`app/ui/images/icon_64.png` 与 `icon_256.png` 必须存在。

### 8.5 wizard/config 的判断（为什么动态「添加模型」不能走向导）

`wizard/*` 是**静态 JSON 表单**，字段值在配置时收集并变成环境变量；模型列表是**运行时动态 CRUD**：条目数量不定、每条含密钥、需要「测试连接」实时校验、需要增删改。静态向导无法表达列表、无法在提交前做网络探测。更关键的是，向导 `password` 字段会把 Key 放进进程环境变量（同用户可读 `/proc/<pid>/environ`），比 0600 密文文件更不安全。

**结论**：`wizard/config` 只放一条 `tips`：

```json
[
  {
    "stepTitle": "ai提示词增强器",
    "items": [
      {"type": "tips", "helpText": "模型与 API Key 请在应用内「模型管理」页面添加，本应用不在安装向导中收集密钥。"}
    ]
  }
]
```

`wizard/install`、`wizard/upgrade`、`wizard/uninstall` 不需要（无必需用户选择）。

### 8.6 cmd/main 关键逻辑

```bash
LOG_FILE="${TRIM_PKGVAR}/app.log"
PID_FILE="${TRIM_PKGVAR}/app.pid"
APP_BIN="${TRIM_APPDEST}/server/prompt-enhancer"
DATA_DIR="${TRIM_DATA_SHARE_PATHS%%:*}"
GATEWAY_PREFIX="/app/prompt-enhancer"
SOCKET_PATH="${TRIM_APPDEST}/app.sock"
```

- `start`：若 PID 存活则直接返回 0；否则后台启动 `DATA_DIR=... GATEWAY_PREFIX=... SOCKET_PATH=... "$APP_BIN"`，写 PID；随后循环最多 15 次 × 0.5s，调用 `"$APP_BIN" --healthcheck "$SOCKET_PATH"`（该子命令通过 Unix Socket 请求 `/api/v1/health`，2s 超时）。超时/失败：**写明确原因到 `TRIM_TEMP_LOGFILE` 并 exit 1**，不许只报"启动失败"。
- `stop`：`kill -TERM` → 最多等 10s → 仍存活则 `kill -KILL` → 删 PID 与 Socket（删除前 `lstat` 判符号链接，不用递归删除）。
- `status`：PID 存活返回 0，否则返回 3。
- `install_callback`（幂等）：校验 `DATA_DIR` 非空 → `mkdir -p "$DATA_DIR/users"` → `chmod 0700 "$DATA_DIR"` → 若 `schema_version.json` 不存在则写入 `{"version":1}`（0600）。**不做架构选择**（见 §3.3）。
- `upgrade_callback`（幂等）：清理陈旧 PID/Socket；数据迁移由二进制 `--migrate` 子命令按版本号执行，版本不匹配时写 `TRIM_TEMP_LOGFILE` 并退出 1。

### 8.7 网关鉴权与 api-scope 最小必要判断

- 复用网关登录态，读 `X-Trim-Userid` / `X-Trim-Isadmin` / `X-Trim-Username`；**不信任客户端传来的 uid**。
- 本应用不读平台配置、不访问用户文件、不调用文件 ACL/路径转换、不需要 JS SDK 授权跳转 → **不声明任何 `api-scope`，不使用 `TRIM_API_TOKEN`，不调用 `trim_open_gateway_apiscope.socket`**。
- 理由：最小必要；且 `/api/calling` 正文不在已抓取快照内（§0.2），不拿未核实的接口做设计。若 v2 要读平台配置，先取回正文、单独出 ADR。
- SSE 连接也在建立时绑定同一个 uid（从握手 Header 取，不读消息体里的 uid）。

### 8.8 图标与 P0 团队规则

- 包图标：`ICON.PNG`(64×64)、`ICON_256.PNG`(256×256)，PNG/sRGB/≤1024KB，圆角矩形主体，不留细字。
- 界面图标：**锁定 `lucide-vue-next` 内联 SVG 一套**，全项目统一，尺寸仅 16/20/24 三档；禁止 emoji 作功能图标（Team P0），禁止混用第二套图标库。
- 设计 token 唯一来源为 `DESIGN.md` 顶部 YAML（见 §3.9），组件不写裸值；强调色 `#2b67b6`，字体 Geist/PingFang SC/ JetBrains Mono，字重上限 500。
- 禁止紫→粉渐变配色（Team P0）；禁止 AI 模板味文案（Team P0）。

---

## 9. 非功能

### 9.1 性能预算

| 指标 | 目标 |
|---|---|
| 首屏 JS（gzip） | ≤ 180KB |
| LCP（NAS 局域网） | ≤ 2.0s |
| API P95（模型列表/会话列表） | ≤ 200ms |
| 增强首字节 | ≤ 15s（受用户模型影响，超时按 §6.5） |
| 单文件读取 | ≤ 10ms（1000 会话索引 < 200KB） |
| 分页 | 默认 20，上限 100 |

### 9.2 安全

- 身份：仅网关 Header；缺失即 401。uid 严格 `[0-9]+`，否则 401。
- 授权：所有数据访问路径含 uid；用 A 的 uid 请求 B 的资源返回 404（必须有一条越权用例）。
- 密钥：见 §3.4；前端 bundle 中搜不到 `api_key` 明文；日志不记录请求体、Key、模型返回正文。
- 注入：无 SQL；DOM 用 Vue 默认转义，不用 `v-html`；`base_url` 只 http/https、不跟随重定向；`custom_headers` 白名单。
- 路径：所有路径由服务端按 uid 拼装，用户不可传路径参数。
- 环境变量：启动即校验必填项，缺失大声失败。
- 管理接口：本期无独立管理接口。

### 9.3 可靠性

- 无自动重试（用户模型调用产生费用）；只有用户手动点击「重试」才重发。
- 降级清单：
  - 模型不可达 → 42201 + 建议检查地址/换模型，保留用户输入。
  - 网关 SSE 被缓冲 → 前端 15s 无首字节自动切换到非流式 `/enhance`（一次，不循环）。
  - 会话文件损坏 → 跳过该文件并在列表标「部分历史不可读」，不影响主流程。
  - 密钥解密失败 → 42206 + 引导重新录入，不落空 Key。
- RPO/RTO 见 §5.5（待业务方确认）。

### 9.4 灰度

本期不做 Feature Flag（没有需要灰度的既有用户）。v2 新增场景/能力时用 `feature_flags` 表或配置文件灰度，内测 → 5% → 50% → 全量，观察错误率与首字节延迟。

---

## 10. 分期计划

**MVP 首版（0.1.0）**
- Native 单包双架构（platform=all + amd64/arm64 双 ELF，ADR-0008）、统一网关、包用户运行、data-share。
- 模型管理：OpenAI 兼容 + Anthropic 双协议 CRUD、测试连接、密钥密文存储。
- 增强：六要素 system prompt v1，非流式 + SSE 流式，development 6 类 + general。
- 会话：列表/详情/删除，按 uid 隔离。
- 端到端验证（§13）通过；`spec_check.py` 证据命中率 ≥ 80%。

**v2.0（本次契约先行，0.1.0 包内新增能力）**
- 场景与模板：新增菜单、CRUD、工作规则可编辑、内置 9 项种子可删可改、空表兜底。
- 模型表单：5 个能力勾选项、输入/输出档位（含「使用提供商默认值」）、`model_name` 占位文案、Responses API 说明气泡。
- manifest 作者/发布者与 desc 赞赏码；左下角「打赏一下吧」→ 关于页；关于页展示 `reward-code.png`。
- 详见 §15；v1 端点与字段向后兼容，见 §15.5。

**后续（0.2.0+，本期不做）**
- 模板市场 / 跨用户共享 / 导入导出、工作规则版本历史。
- 多模型对比 / 自动路由 / 熔断降级。
- 图片与多模态输入、`responses_api` 实测支持。
- 统计看板（若引入计费，金额走整数分）。
- 平台开放 API 接入（先取回 `/api/calling` 正文并出 ADR）。

---

## 11. 风险与待确认项（每条带推荐项）

| # | 风险 / 待确认 | 影响 | 推荐项 |
|---|---|---|---|
| R1 | RPO/RTO 为架构建议值，业务方未确认 | 备份策略无从判定够不够 | 确认「RPO=最近一次成功写入、RTO≤5min」并回填 §5.5 |
| R2 | API Key 加密为非军工级；机器 ID 变化会导致旧密文不可解 | 换机/重置后需重新录入 Key | 接受 MVP 风险；解密失败明确提示重新录入，**绝不静默回落明文** |
| R3 | data-share 为 Windows ACL，`0600` 未必是有效边界 | 同机其他用户可能读到密文文件 | 依赖密文 + 系统 ACL；不把 0600 当唯一边界，写进用户文档 |
| R4 | `/api/calling` 正文未核实 | 若 v2 需平台配置会卡住 | 本期不声明 api-scope；v2 前取回正文出 ADR |
| R5 | 网关对 SSE 的缓冲行为未核实 | 流式可能退化成"等全部完成才显示" | 前端 15s 无首字节自动回退非流式；端到端实测并记录 |
| R6 | `responses_api` 各供应商差异未公开 | 高级配置可能不可用 | 默认关闭，标注「需实测」，不作为 MVP 验收项 |
| R7 | 版本锚定值（Vue 3.5 / Vite 5.4 / Go 1.23）需在构建时实测 | 版本不符会出现幻觉 API | 构建前 `go version` / `npm ci` 锁定，按锁文件写调用 |
| R8 | ~~两个 `.fpk` 上传与审核名额~~ | v0.3.0（ADR-0008）改单包双架构后此风险消除；新风险：`platform=all` 含架构二进制的审核放行未实测（见 ADR-0008 残余风险） | 装机/过审实测；被拒则回退双包 |
| R9 | 模型配置 `name` 唯一约束可能与用户习惯冲突 | 重复命名返回 409 | 保留唯一（防误覆盖），409 文案提示改名 |
| R10 | 无人值守设备上 `TRIM_SYS_MACHINE_ID` 是否恒稳 | 变化会导致密钥失效 | 启动时校验；记录到日志（不记 Key）；异常明确提示 |
| R11 | fnOS 应用中心是否渲染 `desc` 中的 data URI 图片；`desc` 长度上限是否允许 16K | 赞赏码可能只显示为文字或安装校验失败 | 装机实测；保留文字兜底 + 应用内关于页；若拒绝长行则把 data URI 移到关于页、desc 只留文字（见 §15.4） |
| R12 | manifest 解析器对值内 `;`（MIME 自带）与 `=`（base64 填充）的处理未公开 | 可能截断 desc 或解析报错 | 已用双引号包裹整值 + 单引号 HTML 属性；装机实测，必要时改由 `cmd/install_callback` 生成 desc |
| R13 | `maintainer_url` / `distributor_url` 移除后应用中心是否要求必填 | 上架校验可能失败 | 不编造 URL；装机实测；若必填，请用户提供真实链接（见 §15.7） |
| R14 | D3「新增字段仅作标记」与 v1 `responses_api` 驱动 `/responses` 分支的适用范围存在歧义 | 若把五个勾选项全当纯标记，会改变 v1 字段语义 | **推荐**：仅 `thinking` / `custom_protocol` / 两档 token 为纯标记；`responses_api` 保持 v1 语义（见 §15.2 与 §15.7） |
| R15 | 用户删光内置场景后是否仍允许增强 | 若直接 42207 会让功能不可用 | 已定义兜底：回落内置默认规则集 + `fallback:true`，装机验证「删光后仍能出六节结果」 |
| R16 | `reward-code.png` 是否随包进入 `app/www` 并可被网关访问 | 关于页图片 404 | Makefile 已有 `cp -R web/dist/. package/app/www/`；前端按 `/app/prompt-enhancer/reward-code.png` 引用，装机实测 |
| R17 | 包版本号仍为 `0.1.0` 但契约升到 v2.0 | 应用中心版本识别与升级路径不清 | 已升 `version=0.2.1`（v2.0 阶段先升 0.2.0，v2.1 再升 0.2.1），前端“关于页”经 `__APP_VERSION__` 同步；升级路径仍需装机实测确认 |

---

## 12. 必做项与证据对账

> Phase 2 实现后逐条搜代码核实：`python3 scripts/gates/spec_check.py --root D:/xiaohu/po`。证据搜不到 = 需核实，不等于没做。
> **v2.0 新增能力尚未实现，其验收清单在 §15.6，不并入本节**（否则 `spec_check` 会把「尚无代码」判成证据不足，破坏 13/13 基线）。实现落地后由架构师把 §15.6 条目带证据回填本节，再重跑门禁（活规格）。

- [ ] 用户能在应用内新增/修改/删除模型配置（证据：POST /api/v1/models）
- [ ] 模型列表不返回明文 API Key（证据：api_key_masked）
- [ ] 用户能测试模型连接是否可用（证据：POST /models/test 或 POST /api/v1/models/test）
- [ ] 用户能把一句模糊需求增强为六要素提示词（证据：POST /api/v1/enhance）
- [ ] 用户能看到流式产出的增强过程（证据：POST /api/v1/enhance/stream）
- [ ] 用户只能看到自己的会话与模型（证据：X-Trim-Userid）
- [ ] 用户能查看并删除历史会话（证据：GET /api/v1/sessions）
- [ ] API Key 以密文落盘，密钥缺失时启动失败（证据：TRIM_SYS_MACHINE_ID）
- [ ] 后端只监听 Unix Socket，走统一网关（证据：gatewaySocket）
- [ ] 应用以独立包用户运行，不使用 root（证据：run-as）
- [ ] 前端只用一套 SVG 图标库、不用 emoji 作功能图标（证据：lucide-vue-next）
- [ ] 后端按 uid 分目录存储，写操作原子替换（证据：models.json）
- [ ] 启动失败写 TRIM_TEMP_LOGFILE 并返回非零码（证据：TRIM_TEMP_LOGFILE）
- [ ] 单包双二进制 ELF 架构正确，配错无法出包（证据：ci_verify_fpk.py——e_machine 62/183、prompt-enhancer-amd64，并覆盖 platform=all、checksum=md5(app.tgz)、version 与 tag 一致、desc 完整 data URI、cmd/* 与双二进制均 0755）
- [ ] cmd/main 架构选择分支含兜底与大声失败路径，本地与 CI 同判据（证据：resolve_app_bin，arch_branch_check.py AB01–AB05）

---

## 13. 验收方式与端到端验证

- [ ] `make build` 交叉编译出 amd64/arm64 两个 ELF，`make package` 产出单个 `.fpk`（`platform=all`），包内 `ci_verify_fpk.py` 校验通过（含 e_machine 62/183）。
- [ ] 用 `appcenter-cli install-fpk` 在 x86 测试设备安装，桌面入口 `/app/prompt-enhancer` 能打开，页面首屏可见输入框与模型入口。
- [ ] 在「模型管理」添加 OpenAI 兼容模型并「测试连接」返回 `ok:true`；再添加一个 Anthropic 原生模型并测试通过。
- [ ] 输入「帮我审查这段 Python 代码」，场景选 development / code_review，点增强：结果含六个标题 `## ①`…`## ⑥`，`⑥ 验收标准` 有 3–6 条 `- [ ]`。
- [ ] 流式模式下逐字出现（或 15s 内自动回退非流式并拿到完整结果）。
- [ ] 用两个 NAS 账号各建一条会话，A 账号调用 `GET /api/v1/sessions` 看不到 B 的会话；直接请求 B 的 session id 返回 404。
- [ ] 检查 `<DATA_DIR>/users/u_<uid>/models.json`：`api_key` 字段为 `alg:"aes-256-gcm"` 结构，文件权限 0600；前端 bundle 全文搜索不到测试用的 Key 字符串。
- [ ] 停止应用：`cmd/main stop` 后 PID 文件与 `app.sock` 均被清理，进程不残留。
- [ ] 启动失败注入（清空 `TRIM_DATA_SHARE_PATHS`）：`TRIM_TEMP_LOGFILE` 有指名缺失字段的明确原因，退出码 1。
- [ ] `python3 scripts/gates/spec_check.py --root D:/xiaohu/po` 证据命中率 ≥ 80%，无 FAIL。
- [ ] 首次安装后 `GET /api/v1/scenes` 返回 9 项内置种子；删除 `development/code_review` 后再请求该组合返回 42207，且历史里旧记录仍显示原始字符串。
- [ ] 删光全部场景后 `GET /api/v1/scenes` 返回 `fallback:true`，此时输入一句需求仍能拿到六节齐全的增强结果。
- [ ] 编辑某组合 `rules` 后增强结果的措辞随之变化；`rules` 里塞 `## ① 输入信息` 或 `{{X}}` 返回 42208 且不落盘。
- [ ] 模型表单出现 5 个勾选项、输入/输出档位与「使用提供商默认值」；保存后 `GET /api/v1/models` 回传新字段，且抓包确认 Provider 请求里 `max_tokens` 仍为 4096、不含两档 token。
- [ ] 装机后应用中心详情展示赞赏码（或文字兜底）；点击左下角「打赏一下吧」进入关于页且 `reward-code.png` 可见。
- [ ] v1 客户端（不带新字段、仍传 `development/code_review`）全部接口行为不变。

---

## 14. 变更记录

| 版本 | 日期 | 变更 | 决策人 |
|---|---|---|---|
| v1.0 | 2026-12-09 | Phase 1 架构定案：双包 Go 静态分发、双 Provider、AES-GCM 密钥、网关 uid 隔离、不声明 api-scope | 高见远 |
| v1.3.0 | 2026-12-10 | ADR-0008：推翻双包决策，改单包双架构（platform=all + 双 ELF + 运行时选择）；版本升 0.3.0 | 产品方拍板 / 架构评审 |
| v1.3.1 | 2026-12-10 | ADR-0008 装机实测更新：TRIM_SYS_ARCH=x86 实锤回填（§0.2 第 3 条）、uname 兜底 + 双源 fail loud、report_failure 双写 app.log、启动观测行；门禁 AB 判据同步；版本升 0.3.2 | 装机实测 / 高见远 |
| v1.1 | 2026-12-09 | 按设计师提案锁定图标库（lucide 内联 SVG 16/20/24）与 token 唯一来源（DESIGN.md 顶部 YAML、强调色 #2b67b6、字重上限 500、dark 走 prefers-color-scheme）；新增 §3.9、修订 §3.2/§4.2/§8.8 |
| v1.1.1 | 2026-12-09 | 确认 `web/src/styles/tokens.css` 已由设计师导出（light/dark + reduced-motion，80 处 var）；§3.9 与 §4.1 标明前端只 import、不手抄 | 高见远 |
| v1.1.2 | 2026-12-09 | 修正本地门禁 G08：白名单由专家包默认 RemixIcon 改为 `lucide-vue-next`，移除 RemixIcon 合法值（否则等于允许混用第二套图标库）。理由：Team P0 + 本文 §3.9 锁定 lucide 内联 SVG；**改门禁配置不改前端代码**。新增 `gates.config.json` 将扫描源设为 `web`/`server`（默认源不含 `web/`，导致 G08 看不到前端文件）；扫描范围修正后另暴露 G13/G16/G19 三条前端真实问题，已转前端处理，不通过放宽门禁掩盖 | 高见远 |
| v1.1.3 | 2026-12-09 | §3.9 单源裁决：**不放宽、不加双源例外**。设计师报告 base.css 手抄 token 且 tokens.css 未 import；架构师复核当前代码为 `main.ts:4` 先 import tokens.css、`base.css` 仅 reset/组件样式且无 token 定义块（仅遮罩 `#000` 中性例外），`visual_metrics_check --root .` PASS/P0=0，判定该报告基于旧版本，偏离已不成立。前端所述"8 档字号触发门禁"理由经核不成立（FS_RE 只匹配 `font-size:` 声明，VM03 阈值 >9）。DR08 的 14 个未引用 token 属 DESIGN.md 契约档位/派生项，按 advisory 保留不删。设计师已复核关闭该偏离 | 高见远 |
| v1.1.4 | 2026-12-09 | 全量交付复核：`spec_check` 由 77% 提到 **100%（13/13）**——本地 `spec_check.py` 的 CODE_EXT 纳入无扩展名文件（fnOS 契约文件 manifest/config/privilege/app/ui/config/cmd/main 均无后缀），并把测试连接证据写成 `POST /models/test 或 POST /api/v1/models/test`（后端路由由前缀常量拼接）。G13/G19 两条残留按证据裁决：**G13 z-index:-1 与 G19 sticky/overflow 均属门禁启发式误报**（前者在 `.modal-backdrop{isolation:isolate}` 内作遮罩背景层；后者 overflow:hidden 来自 `.truncate` 文本工具类，与 `.topbar` 的 sticky 不在同一元素），不放宽门禁；G19 的 3 处 `100vh` 是真实建议，推荐前端补 `height:100dvh` 兜底 | 高见远 |
| v1.1.5 | 2026-12-09 | **终态：全量门禁 20/20、退出码 0**。前端未走 v1.1.4 的"误报免改"路径，而是全部在代码里收敛：G13 伪元素改 `z-index:0` 且 `.modal` 设 `relative/z-index:10`；G16 五处循环动效改 300ms（infinite 旋转 150ms 抖动，属可读性下限，非状态切换 token 适用范围）；G19 用百分比高度替代 100vh（根链已 100%，比 dvh 双写更稳）并把 `.truncate` 改 `overflow-x:hidden` 消除 sticky 启发式命中。**未改任何门禁规则、未放宽阈值**；`spec_check` 13/13、`api_contract_check` PASS、`verify --phase 1` PASS。v1.1.4 中的 advisory 由此关闭 | 高见远 |
| **v2.0** | **2026-12-10** | **范围变更 · Phase 1 契约先行**。用户新增需求按 4 项已确认决策（D1 内置 7 项可自由增删改 / D2 工作规则可编辑、六节标题服务端固定 / D3 模型新增字段仅作标记 / D4 desc 内联 data URI 赞赏码）冻结契约：新增 §15（场景与模板 CRUD、`scenes.json` 种子与兜底、system prompt 拆分、模型字段扩展、UI/menu/关于页契约、manifest 定值与待确认项）；`openapi.yaml` 增 5 端点 / 3 参数 / 2 响应 / 4 schema 并升 document version 1.1.0；`API.md` 同步端点、字段、错误码 40902/42208 与 42207 语义；`package/manifest` 设 maintainer/distributor=hgc357341051、移除 URL 行、desc 内联 16331 字符 WebP data URI。**v1 端点、字段名、类型、语义一律未改**；就地更新 §1.2 / §5.4 / §6.2 / §6.4 / §7 / §8.1 / §10 / §11 / §12 / §13 | 高见远 |
| **v2.1** | **2026-12-11** | **范围变更 · AI 辅助生成与规则解禁**。新增 §16：两个 AI 生成端点（`POST /api/v1/generate/scene`、`POST /api/v1/generate/rules`，双前缀注册）、错误码 42209、**解除 v2.0 对 `rules` 的格式限制**（六节标题字面量与 `{{` 不再禁用，仅保留 8000 字符资源上限）、全应用移动端自适应 UI 契约；`openapi.yaml` 增 2 path / 4 schema / 2 响应并升 document version 1.2.0；`API.md` 同步八维、端点、字段、错误码；新建 ADR-0006 记录对 v2.0 D2 子约束的推翻。**v1/v2 既有端点、字段名、类型、语义未改**；就地更新 §6.4 / §15.1.2 / §15.6 | 高见远 |
| **v2.2** | **2026-12-22** | **范围变更 · 新增内置任务「润色增强」**。种子 7→8，新增 `general/prompt_polish`（润色增强）及其内置 `polishRules`；该任务以 `polishRules` 全文直接作为 system message、user message 原样发送草稿，不套六要素骨架，`ParseElements` 跳过、结果按原文展示，前端流式/历史详情均不误报格式不符；其余 7 项六节骨架、所有 v1/v2 端点、字段名、类型、语义一律未改。就地更新 §7.1 / §15.1.1 / §15.1.2 / §15.1.3 / §16.10 | 高见远 |
| **v2.4** | **2026-12-23** | **范围变更 · 统一内置提示词模板与场景精简**。删除 `general/general` 内置项，新增 `development/prompt_enhance`（标签「通用」），种子维持 9 项；从 `DefaultRules`/`EnhanceRules`/`PolishRules` 移除 `{{SCENE_LABEL}}`/`{{SCENE_KEY}}`/`{{TASK_LABEL}}`/`{{RULES}}`/`{{USER_INPUT}}` 占位符，统一以 `USER INPUT:` 分隔并以 `{{ 用户输入的内容 }}` 作输入嵌入占位符；`BuildPrompt` 统一拆分与替换，`BuiltinRulesFor` 按 task_type 回落；`generate/scene` 产出模板一律配置内置 Rules，不依赖外部规则；就地更新 §7.1 / §15.1.1 / §15.1.2 / §15.1.3 / §16.2 / §16.3 / §16.4 | 高见远 |
| **v2.3** | **2026-12-23** | **范围变更 · 新增内置任务「提示词增强」**。种子 8→9，新增 `general/prompt_enhance`（提示词增强）及其内置 `enhanceRules` 英文模板；以 `USER INPUT:` 为界拆成 system/user，`{{ 用户输入的内容 }}` 一次性纯文本替换，附加场景/任务类型元信息；不套六要素、跳过 `ParseElements`、结果按原文展示；其余 7 项六节骨架与 `prompt_polish`、所有 v1/v2 端点、字段名、类型、语义一律未改。就地更新 §3 / §7.1 / §15.1.1 / §15.1.2 / §15.1.3 / §16.10 | 高见远 |
| **v2.8** | **2026-12-24** | **范围变更 · 模型分组与「保存即导入」**。新增 `/api/v1/model-groups` 4 端点与 `GET /api/v1/models?group_id=` 服务端筛选；`ModelWrite`/`Model` 增可选 `group_id`（旧数据零迁移）；删除分组不删模型，成员回落未分组；`openapi.yaml` 增 2 path / 2 schema 并升 v2.8 说明；**导入只由「保存模型」动作触发**，勾选不发写请求，`base` 高级配置整批校验、非法 0 条创建；前端新增分组筛选条/CRUD/行内归类、全引用点 `gotoModel`/`gotoGroup` 一次性定位、`ModelGroupField`/`ModelGroupBar`/`ModelGroupManager` 拆件控规模；新增 `integration_model_groups_test.go`。**v1/v2 既有端点、字段名、类型、语义与错误码一律未改**；就地更新 §6.2 / §6.3 / §14 | 高见远 |
| **v2.9** | **2026-12-24** | **范围变更 · 模型批量操作与开关状态**。新增 `/api/v1/models/batch-delete`、`/batch-status`、`/batch-group` 3 端点与 `BatchResult`/`BatchFailure` 契约，单次文件锁内整批变更、未命中 id 只进 `failed`、部分成功合法、不新增错误码；`ModelWrite`/`Model` 增可选 `enabled`（旧数据零迁移按 true 派生），单条切换复用既有 PATCH；`openapi.yaml` 增 3 path / 5 schema 与 v2.9 说明；前端模型列表重构为「选择 + 批量条 + 分层表格」：多选/全选/清空、二次确认、加载态、成功/失败反馈、批量启停与批量归类、状态开关与分组标识、`ModelRow`/`ModelBulkBar`/`ModelBatchDialogs` 拆件控规模；工作台/生成面板改列 `usableModels`；新增 `integration_models_batch_test.go`。**v1/v2 既有端点、字段名、类型、语义与错误码一律未改**；就地更新 §6.2 / §6.3 / §14 | 高见远 |
| **v2.6** | **2026-12-24** | **范围变更 · 上游模型目录与统一模型选择**。新增 `GET /api/v1/models/available/{id}`（OpenAI 兼容 `GET {base_url}/models` / Anthropic `GET {base_url}/v1/models?limit=100`，id 去重升序，上游失败 ok=false + 安全摘要，不落盘）；`openapi.yaml` 升 document version 1.4.0（新增 1 path / 2 schema）；前端模型表单（编辑态默认拉取并选中当前配置 model_name）、AI 生成面板与增强工作台统一提供上游模型下拉（`useModelCatalog` / `ModelCatalogSelect`），目录不可用回落手输/当前配置；`ModelForm` 高级配置拆出 `ModelAdvancedSection` 控单文件规模。**v1/v2 既有端点、字段名、类型、语义未改**；就地更新 §6.2 / §6.3 | 高见远 |

---

## 15. v2.0 契约变更（Phase 1 契约先行）

> 本章是 v2.0 的**唯一完整契约**；与前文冲突时以本章为准。v1 端点与字段一律未变，结论见 §15.5。
> 上游已确认、不得推翻的四项决策：
> - **D1** 内置 7 类场景/任务完全自由增删改，**可删除内置项**。
> - **D2** 用户可编辑「工作规则」段；**六节标题与顺序仍由服务端固定**，保证 `ParseElements` 不炸、结果逐要素可验收。
> - **D3** 模型新增字段仅作能力标记存储，**不驱动上游请求参数**（`max_tokens` 仍由服务端模板固定 4096）。
> - **D4** `manifest.desc` 内联 base64 赞赏码 data URI。
>
> **代码落点（实现者按此改，架构师不写业务代码）**：`server/internal/enhancer/prompt.go:12-36` 模板拆分、
> `:48-59` `taskLabels`、`:61-64` `sceneLabels`、`:66-87` `ValidateRequest`、`:99-114` `BuildPrompt`。
> `ParseElements`（`:116-150`）与 `headings` 常量**不动**。

### 15.1 场景与模板资源（D1 / D2）

#### 15.1.1 文件、锁与写入

- 路径：`<DATA_DIR>/users/u_<uid>/scenes.json`，文件模式 `0600`，父目录 `0700`；归属维度 `uid` 与 `models.json` / `sessions/` 完全一致，服务端按 `X-Trim-Userid` 拼路径，**客户端传的 uid 一律忽略**。
- 写入走 §5.3 的四步原子替换（同目录临时文件 0600 → `Sync()` → `Rename()` → 父目录 `Sync()`），并以 `O_EXCL` 锁文件防并发；读失败/损坏不静默改成默认文件，走 §15.1.4 兜底并在信封 `message` 提示。
- 结构（版本号 `1`，与 `schema_version.json` 独立）：

```json
{
  "version": 1,
  "items": [
    {
      "id": "uuid-v4",
      "scene_key": "development",
      "scene_label": "开发",
      "task_type": "code_review",
      "task_label": "代码审查",
      "rules": "1. ① 输入信息：列出所需材料…",
      "is_builtin": true,
      "created_at": "2026-12-10T09:00:00+08:00",
      "updated_at": "2026-12-10T09:00:00+08:00"
    }
  ]
}
```

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| `id` | string(uuid v4) | 服务端生成，只读 | 路径片段按 `[a-zA-Z0-9_-]` 校验 |
| `scene_key` | string | `^[a-z][a-z0-9_]{1,63}$`，必填 | 场景标识；与 `task_type` 组成业务键 |
| `scene_label` | string | 1–30 字符，必填 | UI 显示名 |
| `task_type` | string | `^[a-z][a-z0-9_]{1,63}$`，必填 | 任务类型标识 |
| `task_label` | string | 1–30 字符，必填 | UI 显示名 |
| `rules` | string | 0–8000 字符 | 可编辑「工作规则」正文；空串/全空白 → 回落内置默认规则集 |
| `is_builtin` | bool | **只读**，客户端传入忽略 | 仅表示「首次种子写入」，不具特权：可改、可删 |
| `sort_order` | int | -100000–100000，默认 0 | 排序值，**降序展示（数字越大越靠前）**；越界 42208 |
| `show_in_workbench` | bool | 默认 true | 是否显示在增强工作台选择器；false 仅隐藏入口，不删除、不影响增强接口 |
| `created_at` / `updated_at` | RFC3339 | 服务端维护 | — |

**唯一约束**：`(scene_key, task_type)` 在当前 uid 内唯一，重复返回 **40902**。改 `scene_key` 或 `task_type` 视为新组合，若已存在同样 40902。

**种子规则（D1 的关键）**：仅当 `scenes.json` **文件不存在**时，写入下表 9 项种子并把 `is_builtin=true`；**文件存在（哪怕 `items=[]`）绝不重新播种**，否则用户删不掉内置项。升级路径也不补种。

| # | scene_key | scene_label | task_type | task_label | sort_order | show_in_workbench |
|---|---|---|---|---|---|---|
| 1 | `development` | 开发 | `prompt_enhance` | 通用 | 90 | true |
| 2 | `development` | 开发 | `code_generate` | 代码生成 | 80 | true |
| 3 | `development` | 开发 | `code_debug` | 代码调试 | 70 | true |
| 4 | `development` | 开发 | `code_refactor` | 代码重构 | 60 | true |
| 5 | `development` | 开发 | `code_review` | 代码审查 | 50 | true |
| 6 | `development` | 开发 | `code_explain` | 代码解释 | 40 | true |
| 7 | `development` | 开发 | `solution_design` | 方案设计 | 30 | true |
| 8 | `general` | 通用 | `prompt_enhance` | 提示词增强 | 20 | true |
| 9 | `general` | 通用 | `prompt_polish` | 润色增强 | 10 | true |

**v2.5 排序与显示规则**：`GET /api/v1/scenes` 按 `sort_order` 降序返回（同值按 `created_at`/`id` 稳定排序）；增强工作台先按 `show_in_workbench` 过滤，再按 `scene_key` 分组并保持降序，默认选中排序最高项（内置种子即「开发 / 通用」，不写死任何 key）。`POST /api/v1/scenes` 省略 `sort_order` 取当前最大值 + 1（上限 100000）、省略 `show_in_workbench` 默认 `true`，保证「新增组合」保存后立即出现在工作台最前；`PATCH` 省略字段保持原值。旧版 `scenes.json` 缺字段时回落 `0` / `true`，绝不隐藏已有组合；全部组合被隐藏时工作台给出明确引导，不静默置空。

`general/general` 已删除：通用场景只保留有效的润色/提示词增强任务。上表第 2–7 项（开发场景的 6 个代码任务）的 `rules` 写 §15.1.2 的 `defaultRules`；第 9 项 `prompt_polish` 写 `polishRules`；第 1、8 项 `prompt_enhance` 写 `enhanceRules`。全部种子自带内置模板全文，`prompt_enhance` 按 `(scene_key, task_type)` 区分：开发场景标签「通用」，通用场景标签「提示词增强」。

#### 15.1.2 统一提示词模板（v2.4 取代 D2 的固定骨架 + 注入段）

所有内置模板以 `enhanceRules` 为基准，移除 `{{SCENE_LABEL}}` / `{{SCENE_KEY}}` / `{{TASK_LABEL}}` 与 `{{RULES}}` 占位符，统一以 `USER INPUT:` 分隔 system 与 user 两段，并以 `{{ 用户输入的内容 }}`（常量 `UserInputPlaceholder`）作为唯一用户输入嵌入占位符。

**组装流程（`BuildPrompt`）**：取 `scene.Rules`（空时按 `task_type` 回落 `BuiltinRulesFor`），按 `USER INPUT:` 一次性切成 system 段与 user 段；user 段将 `{{ 用户输入的内容 }}` 一次性纯文本替换为输入原文，不做二次模板展开。自定义规则未写 `USER INPUT:` 时，整段作 system、输入原文作 user，并清除 system 中遗留的输入占位符。`prompt_polish` 与 `prompt_enhance` 不执行 `ParseElements`（输出改写后的提示词正文，不报「格式不符」），其余任务照常解析六要素。

**`rules` 校验（服务端，42208）**：仅保留 8000 字符资源上限；格式完全解禁（v2.1 起允许六节标题与 `{{` 字面量）。

内置默认模板 `defaultRules`（种子 1–6 与未知 task_type 回落）：

```text
你是「提示词结构增强器」。你的唯一任务：把用户给出的一句模糊需求，改写为一份清晰、可执行、易理解的提示词。不要替用户完成任务本身，只输出增强后的提示词。

【输出章节】必须依次输出下列六节，顺序固定，标题逐字一致：
## ① 输入信息
## ② 目标
## ③ 上下文
## ④ 约束条件
## ⑤ 输出结构
## ⑥ 验收标准

【工作规则】
1. ① 输入信息：列出完成任务所需的材料、数据与前置条件。用户没给但推断需要的，写「[假设] …」。
2. ② 目标：一句话，动词开头，可验证，不写空泛形容词。
3. ③ 上下文：背景、使用者/读者、运行环境、已知限制。
4. ④ 约束条件：技术栈、规范、禁止事项、边界。无法确定的写「[待确认] …」。
5. ⑤ 输出结构：明确格式、层级、长度与交付物形态。
6. ⑥ 验收标准：每条能用「是/否」判定，写成 "- [ ] …"。
7. 缺失信息处理：不得反问用户。基于场景合理推断，但凡推断必须带 [假设] 或 [待确认]，禁止把推断写成既定事实。
8. 禁止臆造：不得编造 API、库名、版本号或事实；不确定就写 [待确认]。
9. 涉及代码任务时：在「④ 约束条件」写明目标语言/框架版本，用户未指定则写 [假设]；「⑥ 验收标准」必须包含可编译/可运行或边界用例覆盖相关条目。

【输出格式】
- 语言：与用户原始需求一致；技术术语保留原文。
- 篇幅：六节合计 300–800 字；验收标准 3–6 条。
- 只输出上述六节 Markdown，不要前言、解释、总结，不要用代码块包裹整份输出。

USER INPUT:
{{ 用户输入的内容 }}
```

内置模板 `polishRules`（`prompt_polish` 种子）：

```text
你是提示词编辑器，不是回答问题的助手。
用户消息是一份稍后会发给另一个 AI 的「草稿提示词」。你的唯一任务是改写这份草稿，让另一个 AI 更容易理解——提升清晰度、具体性、结构和可执行细节。

硬性规则：
- 不要回答草稿、不要解题、不要提供草稿所要求的内容。
- 不要添加解释、问候或元评论。
- 保留用户原意和语言（例如草稿是中文则保持中文）。
- 只输出改写后的提示词正文——不要前言、标签、引号、思考块或 XML 标签。

USER INPUT:
{{ 用户输入的内容 }}
```

内置模板 `enhanceRules`（`prompt_enhance` 种子，也是全部模板的基准）：

```text
You are a prompt enhancement assistant. Improve the user prompt while preserving its intent and language.
USER INPUT:
{{ 用户输入的内容 }}
TASK:
Rewrite the user input into a clearer, more specific prompt for the target AI assistant.
CRITICAL PRIORITY - LANGUAGE CONSISTENCY:
1. You MUST detect the language of the user input above and write the enhanced prompt in that same language.
2. If the user writes in Chinese, the enhanced prompt MUST be entirely in Chinese.
3. If the user writes in English, the enhanced prompt MUST be entirely in English.
4. If the user writes in any other language, the enhanced prompt MUST use that exact same language.
5. If the user mixes languages, keep a natural matching mix. Do not translate the user's intent into a single language.
6. These language rules are behavior instructions only; never include language analysis or language labels in the output.
ENHANCEMENT REQUIREMENTS:
1. Return only the enhanced prompt text; do not add explanations, prefaces, markdown fences, labels, or analysis.
2. Do not include language labels or meta notes such as "User input is in Chinese" or "Response must be in Chinese".
3. Preserve the user's original intent, topic, constraints, and target output type. Do not answer the request.
4. Always make a substantive enhancement when possible: clarify the task, scope, constraints, and expected output.
5. If the original prompt is already clear, lightly polish it instead of returning it unchanged.
6. Keep the enhanced prompt complete and concise. Do not end with an unfinished list, dangling conjunction, or trailing colon.
7. Do not add unrelated requirements, unsupported facts, or unnecessary sections.
EXAMPLES:
User input (Chinese): "请帮我解释这段代码的功能"
Enhanced prompt: "请解释这段代码的主要功能、执行流程和关键逻辑，并指出可能需要注意的边界情况。"
User input (English): "Please explain what this code does"
Enhanced prompt: "Explain what this code does, including its main purpose, key control flow, and any important edge cases."
User input (Mixed): "这段代码有 bug，can you help me fix it?"
Enhanced prompt: "请分析这段代码中的 bug，explain the root cause, and provide a minimal fix with necessary verification steps."
BAD OUTPUT EXAMPLE:
User input is in Chinese → Response must be in Chinese.
请解释这段代码的主要功能
GOOD OUTPUT EXAMPLE:
请解释这段代码的主要功能、执行流程和关键逻辑，并指出可能需要注意的边界情况。
```


#### 15.1.3 动态校验与兜底（写死枚举必须删光）

- 删除 `prompt.go:48-59` 的 `taskLabels`、`:61-64` 的 `sceneLabels` 两张写死表；`ValidateRequest` 改为从 `SceneRepository` 读取 `(scene_key, task_type)` 集合。
- `EnhanceRequest.scene` 空值按 §3.7 `resolve` 为 `general`；`task_type` 空值回落 `prompt_enhance`（`general/general` 已删除）；若指定组合已被删除且**兜底未生效**，返回 **42207**，message 指名具体组合与「去场景与模板新建」。
- 引用了**已被删除**的组合 → 42207；历史会话不受影响（§15.3）。

**兜底（必须实现，防止用户删光后功能全废）**——满足任一条件即生效：

| 条件 | 处理 |
|---|---|
| `scenes.json` 不存在 | 写入 9 项种子（首次初始化）；同时本次请求按 `BuiltinRulesFor(task_type)` 内置模板放行 |
| `scenes.json` 存在但 `items=[]`（用户删光） | **不重新播种**，按 `BuiltinRulesFor(task_type)` 回落 |
| 文件损坏 / 版本不匹配 / 读取失败 | 不静默改写文件，按 `BuiltinRulesFor(task_type)` 回落并提示 |
| 命中组合的 `rules` 为空或全空白 | 该项回落到 `BuiltinRulesFor(task_type)`，组合仍然有效 |

兜底生效时：`GET /api/v1/scenes` 返回 `data.fallback=true`（`items` 可为空数组）；增强请求按 `BuiltinRulesFor(task_type)` 组装，**绝不允许因为用户删光内置项而把增强请求全变 42207**。回落只作用于本次进程内的提示词组装，不写入用户文件、不改变用户对「我的场景列表」的控制权。

#### 15.1.4 默认值显式 resolve

| 配置项 | 默认值 | 取值范围 | 何时该改 |
|---|---|---|---|
| `scene`（请求缺省） | `general` | 现存 `scene_key` | 组合被删且未兜底时由用户显式指定 |
| `task_type`（请求缺省） | `general` | 现存 `task_type` | 同上 |
| `rules` | `defaultRules` | 0–8000 字符 | 用户自定义工作规则时 |
| `fallback` | `false` | bool | 仅由服务端按上表条件置 true，客户端不可写 |

配置错误（文件损坏、版本不匹配）**大声失败**：拒绝猜测结构，回落兜底并在 `message` 说明原因，不静默修文件。

### 15.2 模型字段扩展（D3）

**五个勾选项（UI 顺序固定）**：

| 顺序 | UI 文案 | 契约字段 | 语义 |
|---|---|---|---|
| 1 | 工具调用 | `capabilities.tools` | v1 保留，纯标记 |
| 2 | 图片输入 | `capabilities.images` | v1 保留，纯标记 |
| 3 | 思考模式 | `capabilities.thinking` | **v2.0 新增，纯标记** |
| 4 | 自定义协议 | `capabilities.custom_protocol` | **v2.0 新增，纯标记** |
| 5 | OpenAI Responses API | `capabilities.responses_api` | v1 保留，**保持 v1 语义**：为 true 时 Provider 改走 `/responses` 分支（各供应商差异未公开，需实测） |

`capabilities.multimodal` 保留为 v1 兼容字段，**UI 不新增第 6 个勾选项**；旧数据里的该字段必须无损保留与回传。

**输入 / 输出档位**：

| 字段 | 类型 | 档位（前端限制） | 「使用提供商默认值」 | 后端校验 |
|---|---|---|---|---|
| `max_input_tokens` | integer\|null | 32K=32768 / 64K=65536 / 128K=131072 / 256K=262144 | `0` 或 `null` | `0..262144`，不强制必须命中档位 |
| `max_output_tokens` | integer\|null | 8K=8192 / 16K=16384 / 32K=32768 / 64K=65536 | `0` 或 `null` | `0..65536`，不强制必须命中档位 |

- 两字段**仅存储、不参与 Provider 请求**：OpenAI/Anthropic 请求里的 `max_tokens` 仍由服务端模板固定 **4096**；不把这两档写进 `max_tokens`、`max_output_tokens`、`context_window` 或任何上游参数（D3）。
- `model_name` 输入框占位文案（逐字）：`输入模型参数值，例如 gpt-4o 或 openai/gpt-4o`。
- **Responses API 说明气泡**（逐字）：`启用后使用 OpenAI Responses API 请求格式（instructions / input / max_output_tokens）。各兼容实现差异未公开，需实测；本项沿用 v1 语义，会切换请求分支。`
- 说明气泡用 `lucide-vue-next` 的 `Info` 内联 SVG（16/20/24），**不用 emoji**（Team P0）。
- **D3 适用范围判定**：因项目要求「不改 v1 字段语义」，本次只把**新增**的 `thinking` / `custom_protocol` / 两档 token 定为纯标记；`responses_api` 保持 v1 分支语义。此判定列入 §15.7 待确认项，如产品要求五个勾选项全部纯标记，需单独出变更契约。

### 15.3 API 契约增量

新增 5 个端点（完整 schema 见 `openapi.yaml` / `API.md`）：

| Method | Path | 说明 | 成功 |
|---|---|---|---|
| GET | `/api/v1/scenes` | 列表，返回 `data={items:[Scene], fallback:bool}`；不分页 | 200 |
| GET | `/api/v1/scenes/{id}` | 详情 | 200 |
| POST | `/api/v1/scenes` | 新增组合 | 201 |
| PATCH | `/api/v1/scenes/{id}` | 部分更新（含 `rules`） | 200 |
| DELETE | `/api/v1/scenes/{id}` | 删除，可删内置项 | 204 |

- 统一 `{code,data,message}` 信封；身份与归属同 v1；跨 uid 返回 404。
- 重名 `(scene_key, task_type)` → **409**（code `40902`）。
- 引用不存在/已删除组合的增强请求 → **400/422 `42207`**（沿用 v1 状态码，语义扩展为「组合不存在或已被删除」）。
- `rules` 非法 → **422 `42208`**；其他参数错误 → 400/40001。
- `POST /api/v1/scenes` 不重试（无幂等键），前端防重复提交；`DELETE` 幂等。
- `EnhanceRequest.scene` / `task_type` 仍是 string、仍必填，**仅把写死枚举放宽为动态校验**（非破坏性，见 §15.5）。

**历史记录兜底（写死）**：`Session` / `SessionSummary` 的 `scene` 与 `task_type` 是写入时的**原始字符串**，服务端永不回填、永不改写成 label、永不因 key 被删除而删除或改写历史文件。当对应组合已被删除时，前端**原样展示该标识字符串**（可加「该场景已删除」提示），不报错、不丢原文、不隐藏该条历史；`enhanced` 全文照常展示。

### 15.4 manifest、关于页与 UI 契约

**manifest（`package/manifest`，已落地）**：

| 字段 | 值 |
|---|---|
| `maintainer` | `hgc357341051` |
| `distributor` | `hgc357341051` |
| `maintainer_url` / `distributor_url` | **移除**，用户未提供，不许编造 URL（待确认见 §15.7） |
| `desc` | 文字兜底 + `<br>` + `<img src='data:image/webp;base64,<16331 字符>' alt='赞赏码' width='420' height='420'>` + `<br>` + 「若图片未显示，请打开应用「关于」页查看赞赏码。」；整值用双引号包裹，HTML 属性用单引号 |
| `version` | `0.1.0`（**未擅自改动**，升降见 §15.7） |

`desc` 数据源 `.design/reward-datauri.txt`（WebP 420，16331 字符）；manifest 文档确认 `desc` 可用 HTML、`distributor` 为合法字段。**fnOS 详情是否渲染 data URI 未公开，需装机实测；不渲染时保留文字兜底 + 应用内「关于」页**（两处都要展示赞赏码）。

**UI 契约（前端按此实现）**：

| 位置 | v2.0 行为 |
|---|---|
| 左侧菜单 | 新增「场景与模板」项，指向 `GET /api/v1/scenes` 驱动的 CRUD 页；原有项不变 |
| 菜单「关于 / 帮助」 | 从 `comingSoon` 提升为**可用项**，可正常进入 |
| 左下角 `nav-foot` | 改为可点击的「**打赏一下吧**」，点击切到关于页（不是外链、不是弹窗、不触发支付） |
| 关于页 | 展示 `web/public/reward-code.png`（PNG 520×520，86535 字节）；同时展示应用名/版本与作者·发布者 `hgc357341051` |
| 图片引用路径 | `/app/prompt-enhancer/reward-code.png`；构建链 `web/public/reward-code.png` → Vite `web/dist/reward-code.png` → Makefile `cp -R web/dist/. package/app/www/` → 包内 `app/www/reward-code.png` |
| 模型表单 | 五个勾选项 + 输入/输出档位（含「使用提供商默认值」）+ `model_name` 占位 + Responses API 说明气泡，见 §15.2 |
| 图标 | 仍锁定 `lucide-vue-next` 内联 SVG 16/20/24，禁止 emoji 与第二套图标库；禁紫→粉渐变（§3.9 / §8.8） |

### 15.5 向后兼容结论

| 项 | 结论 |
|---|---|
| v1 的 11 个端点 | **全部保留**，路径、方法、状态码、字段一字未改 |
| `openapi.yaml` 已有 v1 字段 | 未删、未改名、未改类型、未改语义；`openapi.yaml info.version` 由 1.0.0 → 1.1.0 仅表示文档增量，**HTTP 路径仍是 `/api/v1`** |
| `ModelWrite` / `Model` | 只**追加**可选字段；旧请求体不带新字段照常工作，旧响应多出字段客户端忽略即可 |
| `Capabilities` | 只追加 `thinking` / `custom_protocol`；`tools`/`images`/`multimodal`/`responses_api` 原样 |
| `EnhanceRequest` | `scene`/`task_type` 由 enum 放宽为 string（**放宽而非收紧**）；v1 的 9 个组合值在未被删除时全部继续有效 |
| 错误码 | 追加 `40902`/`42208`；`42207` 保留并扩展语义，未改数值；原有码不变 |
| 数据文件 | 只**新增** `scenes.json`；`models.json`/`sessions/` 结构与内容不变，无需迁移 |
| 破坏性变更 | **无**，因此不新增 `/api/v2/` |
| 已知行为差异（可接受） | 用户删除某内置组合后，引用该组合的 v1 客户端会收到 42207——这是 D1「用户完全掌控」的必然结果，前端需引导重新选择 |

### 15.6 v2.0 验收清单（实现后由架构师带证据回填 §12）

> 本节**不并入 §12**，避免 `spec_check` 把「尚无代码」判成证据不足（当前 13/13 基线保持）。

- [ ] `GET /api/v1/scenes` 首装返回 9 项种子；`POST/PATCH/DELETE` 全通；`(scene_key, task_type)` 重复返回 40902。
- [ ] 删除内置 `development/code_review` 后，引用该组合的增强请求返回 42207，历史列表仍显示原始标识字符串。
- [ ] 删光全部组合后 `fallback=true`，且增强请求仍产出六节齐全结果（不是 42207）。
- [ ] `rules` 改动后结果措辞变化；`rules` 含 `## ①` 或 `{{` 在 **v2.0** 下返回 42208——**v2.1 起该断言作废**（§16 解禁，改为「含六节标题/ `{{` 不报 42208 且原样注入」）。
- [ ] `ParseElements` 在自定义规则下仍能切出六个要素；六节标题与顺序固定。
- [ ] 模型表单五项勾选 / 两档 token / 占位文案 / 说明气泡齐全；抓包确认 Provider 请求 `max_tokens=4096` 且不含两档 token。
- [ ] 装机后应用中心详情显示赞赏码（或文字兜底）；左下角点击进关于页且 `reward-code.png` 可见。
- [ ] v1 客户端（不带新字段、传 `development/code_review`）全链路行为不变。
- [ ] `verify --phase 1` / `api_contract_check` / `spec_check` / `gates.py` 全绿；实现后把本节条目带证据回填 §12。

### 15.7 待确认项（每条带推荐项）

| # | 待确认 | 推荐项 |
|---|---|---|
| Q1 | `maintainer_url` / `distributor_url` 未提供，移除后应用中心是否报必填 | 保持移除、不编造；装机实测；若必填请用户提供真实链接 |
| Q2 | fnOS 详情是否渲染 data URI `<img>`，以及 `desc` 16K 长行是否被接受 | 装机实测；不渲染/超限时保留文字兜底 + 关于页，必要时把 data URI 只放关于页、desc 改纯文字 |
| Q3 | manifest 解析器对值内 `;` / `=` 的处理 | 已双引号包裹整值；实测，若解析失败改由 `cmd/install_callback` 生成 desc 或缩短描述 |
| Q4 | D3 是否也要求把 `responses_api` 降为纯标记 | **推荐保持 v1 语义**（会切换 `/responses` 分支），否则会破坏 v1 字段语义；如产品坚持，另出变更契约 |
| Q5 | 包 `version=0.1.0` 是否随 v2.0 升位 | 已随 v2.0 升 `0.2.0`、随 v2.1 升 `0.2.1`；升级路径仍需装机实测确认 |
| Q6 | 用户删光场景后的兜底是否需要在 UI 显示「当前使用内置默认规则」 | 推荐显示（`fallback=true` 驱动），避免用户以为自定义规则生效 |
| Q7 | `reward-code.png` 经网关的静态路由是否覆盖 `app/www` 根文件 | 按 `/app/prompt-enhancer/reward-code.png` 引用；装机实测，若 404 由后端补一条静态映射（不引新依赖） |

---

## 16. AI 辅助生成与规则解禁（v2.1 契约先行）

> 本章是 v2.1 的**唯一完整契约**；与前文冲突时以本章为准。上游已冻结、不得自由发挥。
> 完整机器可读契约见 `openapi.yaml`（document version 1.2.0），人读版见 `API.md`，推翻项见 `ADR-0006`。
> 本次只冻结契约文档，**不写前后端业务代码**；实现落点在本章写死，由前端/后端各自执行。

### 16.1 范围与三项决策

| # | 需求 | 冻结决策 |
|---|---|---|
| G1 | 「新增组合」页调 AI 自动生成 scene/task 组合 | 新增 `POST /api/v1/generate/scene`，**只回填表单不落盘**；用户查看/编辑后再走 `POST /api/v1/scenes` 保存 |
| G2 | 「编辑组合」页调 AI 生成工作规则，内容格式不限 | 新增 `POST /api/v1/generate/rules`，**原样返回纯文本**；服务端不改写、不加标题、不套模板、不截断语义 |
| G3 | 全应用移动端自适应 | UI 契约见 §16.6；不引新依赖，沿用 `DESIGN.md` token 与 `lucide-vue-next` 内联 SVG |

两个新端点都要求：调用**用户所选模型**、走既有 Provider 归一化接口、**零自动重试**（消耗用户额度）、统一 `{code,data,message}` 信封、**双前缀注册**（`/api/v1/*` 与 `/app/prompt-enhancer/api/v1/*` 等价）。

### 16.2 `POST /api/v1/generate/scene`（严格 JSON，禁止兜底）

- 请求 `GenerateSceneRequest`：`description`（string，1–2000 字符，必填）、`model_id`（string uuid，必填）。
- 响应 `GenerateSceneResult`：`scene_key` / `task_type` 均匹配 `^[a-z][a-z0-9_]{1,63}$`；`scene_label` / `task_label` 1–30 字符；`rules` 为内置模板全文（v2.4 起由服务端按 `BuiltinRulesFor(task_type)` 配置，不依赖模型输出或外部规则）。
- 服务端解析流程（写死，实现者照做）：
  1. 生成 prompt 要求模型**只输出一个严格 JSON 对象**，五个字段齐全，`rules` 固定输出空字符串；
  2. 剥掉 markdown 代码块围栏（```json … ```）后再解析；
  3. 逐字段校验存在性、类型与上列格式；
  4. 任一字段缺失、类型错误、格式不符或 JSON 解析失败 → **42209**，message 指名字段；
  5. **禁止静默兜底、禁止编造字段、禁止用内置种子代替标识字段**。解析成功后仅将 `rules` 覆盖为 `BuiltinRulesFor(task_type)`，确保 AI 生成场景模板自带内置 Rules。
- 不落盘：本端点不写 `scenes.json`、不产生 `id`、不检查 `(scene_key, task_type)` 重名（重名由随后的 `POST /api/v1/scenes` 以 40902 判定）。

### 16.3 `POST /api/v1/generate/rules`（原样返回）

- 请求 `GenerateRulesRequest`：`description`（1–2000，必填）、`model_id`（必填）；可选上下文 `scene_key` / `task_type`（≤64）、`scene_label` / `task_label`（≤30）。可选字段只用于提示词上下文，**不参与输出校验**。
- **解禁边界（ADR-0007）**：v2.1 规则解禁**仅限 `rules` 字段**。`scene_label` / `task_label` 仍受 `validateLabel` 约束——禁止 `## ①`…`## ⑥` 标题字面量、`{{` 占位符与换行，非法返回 42208。`generate/scene` 回填的 label 若含这些字面量，前端即时提示、禁止保存；`rules` 含同类字面量不报错。原因：label 会进入固定六节骨架的标题行，污染会破坏 `ParseElements` 逐要素验收；`rules` 只经一次性纯文本替换 `{{RULES}}`，不参与骨架结构。
- 响应 `GenerateRulesResult`：`rules`（string，纯文本）。
- 生成 prompt 必须明确写入：「**不套六要素、不预设格式、内容完全由用户描述决定**」。
- 服务端对 `rules` **不做格式改写、不加标题、不套模板、不截断语义**，原样返回；用户自行决定是否 `PATCH` 到组合的 `rules` 字段。

### 16.4 规则格式解禁（推翻 v2.0 D2 子约束，关键）

- **推翻项**：v2.0 §15.1.2 第 2/3 条禁止 `rules` 含六节标题字面量 `## ①`…`## ⑥` 与 `{{` 模板占位符——**本次删除该禁用判定**。服务端 `ValidateSceneRules` 与前端 `RULES_FORBIDDEN` 及相关即时校验同步取消。
- **保留项**：`rules` 的 `maxLength: 8000` **保留为资源上限**（超长仍 42208），不再是格式约束。
- **不受影响项（v2.1 当时）**：`ParseElements` 固定 `headings` 不变。注：v2.4 起 `{{RULES}}` 注入与固定六节骨架已由 §15.1.2 的「统一提示词模板」取代，`rules` 即完整模板全文，按 `USER INPUT:` 拆分并替换 `{{ 用户输入的内容 }}`，仍不做二次模板展开。
- **风险与缓解**：用户自定义规则含六节标题时，增强输出可能出现标题重复或要素切分位置变化。缓解：`ParseElements` 按固定 `headings` 常量切分且不因规则内容调整；若切分不全，沿用 §7.3 既有行为（`message` 提示但 `enhanced` 全文照常返回，不重试）。此风险由前端在规则编辑页提示「规则内容由你负责，服务端仅原样注入」。
- **数据兼容**：既有 `scenes.json` 中含标题/ `{{` 的用户数据无需迁移；解禁是**放宽**，不使任何旧数据失效。

### 16.5 错误码与超时

| HTTP | code | 含义 | 处理 |
|---|---|---|---|
| 400 | 40001 | `description` 空/超 2000 或 `model_id` 非法 | 表单高亮 |
| 401 | 40102 | 缺失/非法 `X-Trim-Userid` | 从 NAS 入口打开 |
| 404 | 40401 | `model_id` 不存在或不属于当前 uid | 去模型页选已有模型 |
| 422 | 42205 | 未选择模型 | 去模型页配置 |
| 422 | 42201–42204 | 上游不可用/鉴权/限流/响应格式非法 | 用户手动重试或换模型 |
| **422** | **42209** | **生成结果不符合要求**（JSON 解析失败/字段缺失/类型或格式不符） | **提示重新生成或手动填写，服务端零重试** |
| 504 | 50401 | 上游超时（生成类调用预算见 §6.5，可复用非流式 60s 上限） | 调大 timeout_ms 或换模型 |

`envelope.go` 的 `statusFor` 把 42209 并入 **422** 分支；42209 是新增码，不与任何 v1/v2 码复用。`generate/*` 与 `enhance*` 同属付费调用，**零自动重试**。

### 16.6 UI 契约（全应用移动端自适应，G3）

| 项 | 约束 |
|---|---|
| 断点 | 窄屏（<768px）单列布局、导航折叠为抽屉/底部栏；宽屏保持现有左右布局；断点值写入 `DESIGN.md` 派生 token，不散落硬编码 |
| 触控目标 | 可点击元素最小 44×44px；输入框字号 ≥16px 防 iOS 缩放 |
| 高度单位 | 用 `dvh` / 百分比，不用 `100vh` 固定高度（延续 v1.1.5 门禁结论） |
| 表单回填 | `generate/scene` 的 5 个字段回填到「新增组合」表单且**可编辑**；生成失败 42209 时保留用户输入、不清空表单 |
| 规则编辑 | 「编辑组合」页的规则输入框**不设格式校验、不拦截**六节标题与 `{{`；仅做 8000 字符上限提示 |
| 图标与 token | 仍按 §3.9 / §8.8：`lucide-vue-next` 内联 SVG 16/20/24，禁 emoji 与第二套图标库；颜色/字号/间距只取 `DESIGN.md` → `tokens.css`，不手抄 |
| 生成中状态 | 生成按钮进入 loading 并禁用重复点击（零重试也要防用户连点重复扣费），首字节 15s 无响应提示可手动重试 |

### 16.7 代码落点（实现者按此改，架构师不写业务代码）

| 位置 | 改动 |
|---|---|
| `server/internal/httpapi` | 新增 `generate.go`：两个 handler 装配、双前缀路由注册、`description`/`model_id` 校验 |
| `server/internal/service` | 新增生成编排：按 `model_id` 取模型 → 调 Provider → 严格解析/原样返回；**零重试** |
| `server/internal/enhancer` | 新增两个生成 prompt 常量；`prompt.go` 的 `BuildPrompt` / `ParseElements` / `headings` **不动** |
| `server/internal/model` | 新增 4 个请求/响应类型与 `CodeGenerateInvalid=42209` |
| `server/internal/httpapi/errors.go`（envelope） | `statusFor` 增加 42209 → 422 |
| `server/internal/validate`（或 `ValidateSceneRules`） | 删除对 six-heading 字面量与 `{{` 的禁用判定，保留 `len(rules) ≤ 8000` |
| `web/src`（前端） | 新增「新增组合」AI 生成按钮与字段回填、「编辑组合」规则生成按钮；删除 `RULES_FORBIDDEN` 与相关即时校验；移动端断点与触控目标适配 |

### 16.8 向后兼容结论

| 项 | 结论 |
|---|---|
| v1 的 11 个端点、v2.0 的 5 个 scenes 端点 | **全部保留**，路径/方法/状态码/字段一字未改 |
| 已有字段与错误码 | 未删、未改名、未改类型、未改语义；`openapi.yaml info.version` 1.1.0 → 1.2.0 仅表示文档增量，HTTP 路径仍是 `/api/v1` |
| `rules` 格式 | 由「禁止含标题/`{{`」放宽为「不限」——**放宽而非收紧**，既有合法数据继续有效 |
| 新错误码 | 仅追加 42209；42208 保留并收窄语义（去掉格式禁用，仅剩长度/key/label），数值未变 |
| 数据文件 | 不新增数据文件、不改 `scenes.json` 结构；生成结果本轮不落盘 |
| 破坏性变更 | **无**，因此不新增 `/api/v2/` |

### 16.9 验收清单（实现后由架构师带证据回填 §12）

> 本节**不并入 §12**，避免 `spec_check` 把「尚无代码」判成证据不足（当前 13/13 基线保持）。

- [ ] `POST /api/v1/generate/scene` 用合法描述+已有 model_id 返回 5 字段齐全的 JSON；同一路径在网关前缀下等价可用。
- [ ] 模型输出带 ```json 围栏、字段名错、缺字段、key 不符 pattern → 均返回 42209，不落盘、不编造、不重试（抓包确认只调用一次上游）。
- [ ] `POST /api/v1/generate/rules` 返回的 `rules` 与模型输出逐字一致（无标题、无模板、无截断）；可选上下文字段不影响输出校验。
- [ ] 生成 prompt 含「不套六要素、不预设格式、内容完全由用户描述决定」原文。
- [ ] `rules` 含 `## ① 输入信息` 与 `{{任意}}` 保存成功（不再 42208）；超 8000 字符仍 42208。
- [ ] 含六节标题的 `rules` 走增强请求后，`ParseElements` 仍按固定 headings 切分、六节标题与顺序不被规则改写。
- [ ] 窄屏（375px）下新增组合/编辑组合/模型/场景/历史各页面单列可用、触控目标 ≥44px、无横向溢出。
- [ ] v1/v2 客户端回归：11+5 个既有端点行为不变，`42208` 对超长规则仍生效。
- [ ] `verify --phase 1` / `api_contract_check` / `spec_check` / `gates.py` 全绿。

### 16.10 待确认项（文档未公开或产品取舍，每条带推荐项）

| # | 待确认 | 推荐项 |
|---|---|---|
| Q1 | 生成端点的超时是否复用 enhance 的 60s 上限，还是单独设更短预算 | 复用非流式 60s（§6.5），避免新增配置项；实测过长再单独设 |
| Q2 | `generate/scene` 生成的 `scene_key`/`task_type` 是否与内置 9 项冲突 | 生成端不查重（本契约写死），落库时由 40902 判定并提示用户改 key |
| Q3 | 移动端断点值取 768px 还是 640px | 取 768px（与主流平板分界一致），写入 `DESIGN.md` 派生 token |
| Q4 | 42209 的 message 是否回传模型原始输出片段 | 不回传（与上游错误一致只回安全摘要），仅指名字段，避免泄露/污染 |

---
