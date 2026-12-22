# ai提示词增强器 · 飞牛 fnOS 应用

把一句模糊需求按六要素（输入信息 / 目标 / 上下文 / 约束条件 / 输出结构 / 验收标准）补全为清晰、可执行、易理解的提示词。面向不同职业与岗位，首版以开发场景为主（代码生成 / 调试 / 重构 / 审查 / 解释 / 方案设计），预留其他岗位扩展。

- 运行方式：Native 应用（非 Docker）
- 后端：Go 1.23，仅标准库，静态二进制
- 前端：Vue 3.5 + Vite 5.4 + Pinia + TypeScript
- 模型协议：OpenAI 兼容 / Anthropic 原生，用户在应用内「模型管理」自行添加
- 最低系统版本：`os_min_version=1.1.3100`（统一网关要求）

## 目录结构

```
web/         Vue3 + Vite 前端
server/      Go 后端（cmd + internal 分包）
package/     fnpack 应用包模板（manifest / config / wizard / cmd / app/ui）
docs/decisions/  ADR-0001~0004（不可变决策）
scripts/gates/   门禁脚本
SPEC.md      架构规格（唯一实现契约）
openapi.yaml API 契约（OpenAPI 3.0.3，11 端点）
API.md       八维契约 + 错误码
DESIGN.md    视觉契约（token 唯一来源）
```

## 本地开发（三条命令跑起来）

需要 Node.js 22、Go 1.23+、一款浏览器。

```bash
# 1. 前端依赖
cd web && npm install

# 2. 启动后端（终端 A）
cd server
PORT=8080 DEV_UID=1000 TRIM_DATA_SHARE_PATHS="../.dev-data" \
TRIM_SYS_MACHINE_ID=local-dev-machine go run ./cmd/prompt-enhancer

# 3. 启动前端（终端 B）
cd web && npm run dev
```

打开 `http://localhost:5173/app/prompt-enhancer/`。

Vite 已配置代理：`/app/prompt-enhancer/api/**` → `http://localhost:8080/api/**`。本地无统一网关，后端用 `DEV_UID` 模拟登录用户；**打包环境禁止设置 `DEV_UID` 和 `PORT`**，此时后端监听 Unix Socket。

有 `make` 的环境可直接用 `make dev` / `make test`。Windows 无 `make` 时按上面的原生命令执行即可。

## 接入本地 Ollama

OpenAI 兼容方式按以下配置填写：

- 接口地址：`http://127.0.0.1:11434/v1`（与本应用同机时）或 `http://<Ollama所在机器IP>:11434/v1`（跨机时）
- API Key：任意非空字符串，例如 `ollama`；Ollama 本地服务不校验 Key，但本应用要求该字段非空
- 模型名称：必须与 `ollama list` 输出一致，例如 `qwen2.5:7b`
- 高级选项：保持 `OpenAI Responses API` 关闭；Ollama 的兼容端点是 `/v1/chat/completions`，不是 `/responses`

Ollama 默认只绑定 `127.0.0.1:11434`。跨机或容器访问时，必须显式放开监听并放行防火墙，例如 Linux systemd：

```bash
sudo systemctl edit ollama
# 在 [Service] 下加入：Environment="OLLAMA_HOST=0.0.0.0:11434"
sudo systemctl daemon-reload && sudo systemctl restart ollama
```

本应用对"本机网卡 IP 写成本地服务地址、但服务只监听回环"的情况做了拨号回退：目标 IP 属于本机且首次连接失败时，改用 `127.0.0.1` 同端口重试。该回退发生在请求体发出之前，不会产生两次模型调用。跨机地址不做任何改写。

最小自检：

```bash
curl -sS http://127.0.0.1:11434/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"qwen2.5:7b","messages":[{"role":"user","content":"ping"}]}'
```

## 构建与打包

```bash
cd web && npm run build          # 产出 web/dist
cd server && go vet ./... && go test -count=1 ./...
```

打包 `.fpk` 需要 [fnpack 1.3.4](https://developer.fnnas.com/docs/cli/fnpack/)（本机已放在 `.tools/fnpack.exe`）与开发者证书（本地调试包用 `--nosign`）：

```bash
# 1. 交叉编译 amd64 静态二进制（无 make 时直接跑）
cd server && CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build \
  -trimpath -ldflags="-s -w" -o ../package/app/server/prompt-enhancer ./cmd/prompt-enhancer

# 2. 铺前端产物（先清空，避免旧 hash 资产混入；剔除 diag.html 等调试残留）
rm -rf package/app/www && mkdir -p package/app/www
cp -R web/dist/. package/app/www/ && rm -f package/app/www/diag.html

# 3. 出包 + 修权限 + 重算校验（一条命令，见下方说明）
python scripts/pack_fpk.py --output dist/prompt-enhancer-all-0.3.0.fpk
```

**`scripts/pack_fpk.py` 不能省。** Windows 版 fnpack 读 Windows 文件属性，感知不到 Git Bash 的 `chmod +x`，会把包内所有文件写成 `0666`、目录 `0777`。`cmd/main` 里的 `[ ! -x "$APP_BIN" ]` 会在缺执行位的 ELF 上确定性失败，装机后应用起不来；官方文档未承诺安装器自动补执行位。脚本在 fnpack 出包后修正两层 tar header（`cmd/*` 与 `server/prompt-enhancer` 置 `0755`，目录 `0755`，其余 `0644`），并按 `checksum = md5(app.tgz 的 gzip 字节)` 重算 manifest 里的校验值，最后回读自验。

若在 **Linux 原生文件系统**（非 `/mnt/d`、非 drvfs）上用 Linux 版 fnpack 打包，Go `os.Stat` 能读到真实 POSIX mode，可改用 `--no-permission-fix` 保留 fnpack 原始归档；但打包前仍需 `chmod 755 cmd/* server/prompt-enhancer`。

**`manifest` 的 `desc` 必须用反引号包裹，不能用双引号。** fnpack 用 INI 解析器重写 manifest，`data:image/webp;base64,` 里的分号会被当作注释符——双引号写法会把 `desc` 截断到 111 字符、整段 base64 丢失，应用详情里的赞赏码不会显示。实测反引号是唯一能让 16KB data URI 完整保真的写法（`desc_len=16492`，解码出 12230 字节合法 WebP）。

**静态资源由应用自己提供。** 统一网关只把 `/app/prompt-enhancer/**` 原样转发到 `app.sock`，没有「系统托管 `app/www`」这一层。后端 `httpapi/static.go` 负责把前缀映射到 `${TRIM_APPDEST}/www`（`WWW_DIR` 由 `cmd/main` 注入），并同时兼容「网关保留前缀」与「网关剥掉前缀」两种形态。禁止改用 `http.FileServer`——它的自动 301 会在 iframe 里丢前缀或形成重定向循环。

**单包双架构（ADR-0008）**：一个 `.fpk` 内同时含 `server/prompt-enhancer-amd64` 与 `server/prompt-enhancer-arm64` 两个静态 ELF，manifest `platform=all`，`cmd/main` 启动时按 `TRIM_SYS_ARCH`（官方系统架构变量，取值枚举未公开）优先、`uname -m` 兜底选择二进制，未知架构大声失败绝不回退。官方 FAQ 为此留有口子（「必要时分别提供对应产物，并在运行时选择」），但 Manifest 页对 `all` 的严格定义是「仅当不包含特定架构二进制时使用」——**审核是否放行需装机/过审实测，若被拒回退方案是恢复双包**。fnOS 未提供 Go 运行时，不声明 `install_dep_apps`，二进制随包分发。

### 官方签名发布（ADR-0009）

`--nosign` 包官方定位为 "For local debugging only"，无法发布到官方开发者平台。正式发布流程（ADR-0009）：

1. **本地签发链路**：`openssl` 生成 `developer.key` + CSR（私钥只保本地 `.signing/`，已 gitignore，绝不入库）→ 在官方开发者平台签发 `developer.crt` → `fnpack cert import` 导入证书；
2. **本地签名打包**：`fnpack build --key .signing/developer.key --cert .signing/developer.crt -d package`，签名后 fpk 内自动含 `META-INF/signature.json` / `checksums.json` / `developer.crt` 三件套；
3. **CI 签名打包**：把两个文件的 base64（`base64 -w0 developer.key developer.crt`）分别配到仓库 Secrets `FNPACK_KEY_B64` / `FNPACK_CERT_B64`，release.yml 自动还原到 `$RUNNER_TEMP` 并显式传给 fnpack；任一 Secret 缺失直接 fail loud，**绝不静默回退 `--nosign`**；
4. **签名包禁改归档**：签名包带 `META-INF/` 校验清单，**不能**用 `pack_fpk.py` 改 tar header / 重算 checksum（会破坏签名），必须由 fnpack 一次成型；`pack_fpk.py` 仅限本地 Windows 未签名调试包。

## GitHub Release 自动打包（单包双架构）

目标仓库：`https://github.com/hgc357341051/aitishici`。工作流在 `.github/workflows/release.yml`：

- 触发：推送 `v*` tag（如 `v0.2.1`），或手动 `workflow_dispatch` 并填写 tag。版本从 tag 名剥掉 `v` 得到。
- 单产物：一个 job 内交叉编译 `amd64`/`arm64` 两个二进制（均进包）→ `prompt-enhancer-all-<version>.fpk`。前端产物与架构无关，build 一次。
- 顺序要点：先用 `scripts/ci_prepare_manifest.py` 写回 `version`/`platform`（前端 build 会读 manifest 注入 `__APP_VERSION__`，顺序不能反）→ `npm ci && npm run build` → **清空后**重铺 `package/app/www` → 交叉编译 → `chmod 755` → 从 Secrets `FNPACK_KEY_B64` / `FNPACK_CERT_B64` 还原签名材料（缺失 fail loud）→ 官方 Linux 版 fnpack 1.3.4 显式签名打包 `--key/--cert`（下载带 SHA256 校验）→ `scripts/ci_verify_fpk.py --require-signature` 校验签名三件套 → 产物关联到同一 tag 的 Release（`gh release create/upload --clobber`，幂等可重跑）。
- `ci_prepare_manifest.py` 只按行替换 `version=` / `platform=`，绝不重写反引号包裹的 16KB `desc` data URI——fnpack 的 INI 解析器会把 `;base64` 的分号当注释，改写会截断赞赏码。`ci_verify_fpk.py` 用标准库核对 checksum / 权限 / desc / 版本，任一失败即阻断上传。
- 打包环境**禁止** `PORT` / `DEV_UID`：一旦设置 `PORT`，后端会监听 TCP 而非网关 Unix Socket。
- 首次使用：先推一个测试 tag（如 `v0.2.1-test`）验证 Release 关联与两包校验；ARM 包需真机装机验证。

## 门禁自检

```bash
python3 scripts/gates/gates.py --root .            # 20 项，退出码 0 为通过
python3 scripts/gates/spec_check.py --root .      # 必做项证据对账
python3 scripts/gates/api_contract_check.py --root .
cd server && go vet ./... && go test -count=1 ./...
cd web && npm run build
```

## fnOS 规范落点（依据 llms.txt / llms-full.txt）

| 规范 | 落点 |
|---|---|
| 统一网关 `/app/<appname>` + Unix Socket | `package/app/ui/config` 的 `gatewayPrefix` / `gatewaySocket`；`cmd/main` 创建 `${TRIM_APPDEST}/app.sock` |
| 网关注入 `X-Trim-Userid` | `server/internal/gateway/identity.go`，uid 严格 `[0-9]+`，缺失返回 40102，按 uid 分目录隔离 |
| 权限 `run-as: package` | `package/config/privilege` |
| 数据目录 `data-share` | `package/config/resource`；运行时读 `TRIM_DATA_SHARE_PATHS` 第一段 |
| 向导仅收集必要值 | `package/wizard/config` 只有 `tips`；模型与 API Key 走应用内配置页，不进环境变量 |
| 生命周期脚本 | `package/cmd/main`（start/stop/status，PID + TERM→10s→KILL + 清理 socket）、`install_callback` / `upgrade_callback` 幂等 |
| `micro_app=true` | 本应用不调用 JS SDK，未声明；如后续要读平台配置再补，并在 `config/resource` 声明对应 `api-scope` |

**最小必要原则**：本应用不读取平台配置、不访问用户文件，因此不声明任何 `api-scope`、不调用 `/api/v1/trimapp` 后端 API、不使用 `TRIM_API_TOKEN`。

## 安全边界（必读）

- API Key 以 AES-256-GCM 密文落盘，密钥由 `TRIM_SYS_MACHINE_ID` + 固定 salt 派生。机器 ID 缺失时**启动即失败**，绝不回落明文。
- 密文文件 `0600`、目录 `0700`，但 fnOS 的 data-share 使用系统 ACL，**不要把 0600 当作唯一访问控制边界**。
- 列表接口只返回 `api_key_masked`，明文只写不回。
- 机器 ID 变化（换机 / 系统重置）会导致旧密文不可解，返回 42206 提示重新录入，不会静默清空。
- 增强请求消耗用户模型额度，**零自动重试**，失败由用户手动重试。

## 接口速查

`GET /health` · `GET|POST /models` · `PATCH|DELETE /models/{id}` · `POST /models/test` · `POST /enhance` · `POST /enhance/stream`（SSE）· `GET /sessions` · `GET|DELETE /sessions/{id}` · `GET|POST /scenes` · `GET|PATCH|DELETE /scenes/{id}` · `POST /generate/scene` · `POST /generate/rules`

基路径 `/app/prompt-enhancer/api/v1`（网关）；本地开发同时注册 `/api/v1`。统一信封 `{code,data,message}`。完整字段见 `openapi.yaml`，错误码见 `API.md`。

## 端口占用核查（已核实：装机不占 TCP 端口）

用户关心「安装后是否一直占用 8080」。核查结论：**不会占用任何 TCP 端口，8080 仅存在于本地开发**。证据链（逐环闭合）：

- `package/manifest` 无 `service_port` 且 `checkport=false`——官方明确允许「不监听固定端口的应用省略 `service_port`」；`package/app/ui/config` 只有 `gatewayPrefix` + `gatewaySocket`，无 `port`；`package/wizard/config` 只有一条tips，无端口项。
- `package/cmd/main` 生产启动只注入 `WWW_DIR` / `TRIM_DATA_SHARE_PATHS` / `GATEWAY_PREFIX` / `SOCKET_PATH`，**不注入 `PORT`**。
- `runtime/config.go` 的 `IsLocalDev()` 仅当 `PORT` 非空为真；`cli.go:102` 据此分流：本地 dev → `net.Listen("tcp","127.0.0.1:"+PORT)`，生产 → `net.Listen("unix", app.sock)` 并 `chmod 0666`。全项目唯一 `PORT=8080` 在 `Makefile` 的本地开发命令里，不进安装包。
- 官方 `gateway-registration` 明确：统一网关入口忽略 `port` 字段、转发到应用 Unix Socket；`examples/native` 明确网关应用**不需要声明 `service_port`**。图「访问端口」为空是网关型应用的正常表现（访问地址是 `/app/prompt-enhancer`），Octop 显示 8089 属端口服务型应用，是另一种架构。

因此**不新增 `service_port`、不改默认端口为 19636、不加 wizard 端口项**。理由：声明端口会触发 `checkport` 占用检查、真占住一个 TCP 端口，且必须把入口从统一网关切走——那会丢失 NAS 登录态与 `X-Trim-Userid`，而多用户数据隔离正依赖该 Header，等于为一个不存在的冲突推翻已冻结架构。若真机观察到 8080 被占用，应排查 NAS 上其他应用，与本包无关。

> 文档未公开项：fnOS「访问端口」UI 字段与 `service_port` 的严格映射、fnpack 是否有端口参数——如需对外断言请标注「需装机实测」。

## 待确认 / 未验证（勿假设可用）

1. **装机实测仍缺**（本次交付的是本地构建包，未在真实 NAS 上验证）：网关到底保不保留 `gatewayPrefix`、静态资源与赞赏码能否显示、`app.sock` 的 `0666` 是否消除 502、应用详情里的内联 data URI 是否被详情页渲染、安装器是否按 tar header 落执行位。装机后先查 `TRIM_TEMP_LOGFILE` / `app.log` 是否出现「不存在或不可执行」，这是判断安装器有无自动补 x 位的最快信号。
2. **流式经统一网关的缓冲行为未实测**：前端已实现「15s 无首字节自动回退非流式」，装机后需实测 SSE。
3. **OpenAI `responses_api` 各供应商差异未公开**：默认关闭，标注「需实测」，不作为首版验收项。
4. **`/api/calling` 后端开放 API 未接入**：本期不需要；若 v2 要读平台配置，先取回该页正文并出 ADR。
5. **RPO / RTO 未由业务方确认**：建议值「RPO=最近一次成功写入、RTO≤5min」，需确认后回填 `SPEC.md §5.5`。
6. **图标为占位素材**：`ICON.PNG` 仅 238 字节，尺寸合规（64/256，sRGB）但装机后图标显示可能异常，上架前替换为正式图标。
7. **`privilege` 的 `username=promptenhancer`** 与任务描述里的 `prompt-enhancer` 不一致，待架构师确认是否影响安装；不阻塞本次测试包。
8. AI 生成的代码仍需在 fnOS 测试设备上验证文件权限、数据清理与生命周期脚本行为（见 `docs/ai-guide` 的提示）。

## 已验证（本地端到端）

- 前端 `npm run build` 通过；后端 `go vet` / `go build` / `go test -count=1` 通过；门禁 `gates.py` 20/20 退出码 0。
- 浏览器真渲染：桌面 1440 / 移动 390 均无横向溢出，弹窗、五态、无 console 错误。
- 前后端打通：浏览器「添加模型」→ POST → 密文落盘 → GET 刷新 → 下拉出现新模型，API Key 全程掩码。
- 错误语义：40102 非法 uid、40901 同名、42205 未选模型、42207 非法枚举、50401 上游超时且无自动重试。
- v2.0：`/api/v1/scenes` 五端点、动态元提示词、模型四新字段往返无损、历史场景字符串删光内置项后仍原样保留，均有 Go 集成测试覆盖；静态兜底 16 组测试覆盖带/不带网关前缀两种形态、目录穿越 403、API 不被静态吞掉、`reward-code.png` 正确 Content-Type。
- v2.1：`POST /generate/scene` 与 `POST /generate/rules` 有 Go 集成测试覆盖（合法/围栏 JSON、非法字段、rules 原样返回、规则解禁后仍可保存、跨 uid、上游错误不吞、零重试）；前端新增组合页 AI 生成回填、编辑页 AI 生成规则、label 专用即时校验（rules 字段仍完全解禁）、移动端 390px 真渲染无横向溢出。
- **amd64 测试包已产出**：`dist/prompt-enhancer-x86-0.2.1.fpk`（2.93 MiB，sha256 `ea92beb0453da264e35459e2ef69a4b6ae1dd212e488a8828d21a86366063799`）。独立拆包复核 12/12 PASS：外层 19 / 内层 16 entry，`cmd/*` 9 个脚本与 `server/prompt-enhancer` 均 `0755`，无异常 mode，`checksum` 与 `app.tgz` 一致，`version=0.2.1` 与包、“关于页”一致，`desc` 内联 12230 字节合法 WebP，`www/` 四个文件与 `web/dist` 逐字节一致、`index.html` 引用全部命中，二进制为 `GOOS=linux GOARCH=amd64 CGO_ENABLED=0` 的 ELF 且与磁盘编译产物逐字节一致。
