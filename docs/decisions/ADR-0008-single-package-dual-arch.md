# ADR-0008: 单包双架构二进制（推翻 ADR-0001 双包决策）

- 状态：已接受
- 日期：2026-12-10
- 决策者：产品方（用户）明确要求 + 架构评审
- 与 ADR-0001 的关系：**推翻 ADR-0001（Go 双包：x86/arm 分别打两个 .fpk）**。ADR-0001 的其余技术内容（Go 静态编译、CGO_ENABLED=0、仅标准库）继续有效。

## 背景

ADR-0001 决定 x86 与 arm 分别打两个 `.fpk`，依据是当时对 `platform=all` 的理解（「仅适用于不含架构二进制的包」）。产品方提出新需求：**只打一个 `.fpk`，包内同时包含 AMD64 与 ARM64 两个 Go 服务端二进制，装机/启动时按设备 CPU 架构选用**，避免用户装错架构、简化发布物。

## 官方文档证据

- `developer.fnnas.com/docs/core-concepts/manifest`：`all`：同时支持 x86 和 ARM 设备。**仅当应用包不包含特定架构二进制时使用。**
- `docs/quick-started/create-application`：「当前应用可适配不同设备架构，因此 platform 设置为 all。**如果应用包含原生二进制或特定架构依赖，请将 platform 设置为支持的架构**。」（示例为 Python 解释型应用）
- `docs/examples/native`（Notepad）：`platform=all`「表示当前包不包含平台相关二进制」，示例依赖 `nodejs_v22` 解释执行。
- **官方没有「单包内含多架构原生二进制」的样例或明文背书。**

## 决策

1. 一个 `.fpk`，manifest `platform=all`；包内 `app/server/` 下同时放 `prompt-enhancer-amd64`（GOARCH=amd64）与 `prompt-enhancer-arm64`（GOARCH=arm64）两个静态 ELF。
2. `cmd/main` 启动时按 `uname -m` 解析 `APP_BIN`：`x86_64 → prompt-enhancer-amd64`；`aarch64|arm64 → prompt-enhancer-arm64`；**其他架构 fail loud 报错退出，绝不回退**。
3. CI 出单产物 `prompt-enhancer-all-<version>.fpk`；`ci_verify_fpk.py` 校验两个二进制的 ELF `e_machine`（62=EM_X86_64、183=EM_AARCH64），架构配错直接 FAIL。
4. 版本升 0.3.0。

## 理由与风险

- `all` 的存在理由是「让两种设备都能安装」——我们两种架构的二进制都带齐了，这个目的被满足；官方字面「仅当不包含特定架构二进制时使用」针对的是「单架构二进制却标 all 导致另一架构装了跑不起来」的场景，本包不存在该问题。
- **残余风险（需装机实测）**：官方未承诺 fnpack/安装器接受「all 包内含架构二进制」。若实测被拒（安装失败或应用中心不展示），回退方案是恢复 ADR-0001 双包。
- 包体积代价：两个约 7MB 的 ELF，包体积约增大一倍（压缩后 ~5MB），可接受。

## 备选方案

| 方案 | 为什么没选 |
|---|---|
| 维持双包（ADR-0001） | 产品方明确要求单包；发布物多、用户易装错 |
| manifest 只标 x86（主推 x86 包） | ARM 设备将无法在应用中心安装，等同放弃 ARM |
| 安装时（install_init）按架构删掉另一份二进制 | 增加安装失败面；磁盘占用差异仅 ~7MB，不值得引入安装期风险 |

## v0.3.2 装机实测更新（2026-12-10）

- **TRIM_SYS_ARCH 实锤**：x86_64 内核真机注入值为 `x86`（非 x86_64/amd64）。v0.3.1 因 case 未含 `x86` 触发 fail loud，应用启用失败——本 ADR 预留的「取值枚举未公开」残余风险落地。证据：`/var/log/apps/prompt-enhancer.log`「启动失败: 不支持的 CPU 架构: x86（TRIM_SYS_ARCH=x86）」。
- **加固（v0.3.2）**：`match_arch` 小写归一化匹配（`x86|x86_64|amd64` → amd64；`aarch64|arm64` → arm64）；`TRIM_SYS_ARCH` 不认识自动落 `uname -m` 兜底；双源都识别不了才 fail loud（报错带两个原始值）。`report_failure` 双写系统临时日志与 `app.log`，启动时向 `app.log` 写一行架构观测记录。ARM 设备注入值仍待实测，uname 兜底已覆盖。
- **装机目录布局实测**：`/var/apps/<appname>/` 为元数据目录，`TRIM_APPDEST` → `target` 符号链接（`/vol1/@appcenter/<appname>`），`TRIM_PKGVAR` → `var`（`/vol1/@appdata/<appname>`），系统级日志在 `/var/log/apps/<appname>.log` 与 journalctl（TRIMEVENT）。
