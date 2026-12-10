# ADR-0001: Go 静态二进制按 x86/arm 分别打包，不使用 platform=all

- 状态：已接受
- 日期：2026-12-09
- 决策者：高见远（首席架构师）

## 背景

fnOS 的 `manifest.platform` 只有 `x86`/`arm`/`all` 三种取值，文档明确 `all` **仅当应用包不包含特定架构二进制时使用**；FAQ 进一步说明如果双架构产物导致包较大，建议分别打包。本应用后端已定为 Go 编译型二进制，必然是架构相关的；而 fnOS 官方运行时依赖列表只有 python312/nodejs_v22/java-21-openjdk，没有 Go，所以二进制必须随包分发并静态链接。必须在「双包」与「单包双二进制 + 运行时选择」之间定案，否则打包脚本与生命周期脚本无法开工。

## 决策

我们将采用 **两个 `.fpk` 包**：`platform=x86` 与 `platform=arm`，每包内仅放一个 `CGO_ENABLED=0 GOOS=linux GOARCH=amd64|arm64` 编译的静态二进制；不使用 `all`，不在 `install_callback` 中按架构选择二进制；不声明 `install_dep_apps`。

## 后果

- 变容易的：manifest 语义完全合规；无运行时架构判断逻辑；单包体积最小；启动路径短，失败原因好定位。
- 变困难的：CI 要维护两条构建矩阵；开发者中心一次版本要传两个包、占两个审核名额；本地测试需按设备架构选包。
- 引出的新决策：`cmd/install_callback` 的职责被限定为数据目录初始化（见 SPEC §8.6）；架构切换只能通过重新下载对应包完成，需在商店说明中写清。

## 备选方案

| 方案 | 为什么没选 |
|---|---|
| 单包双二进制 + `platform=all` + `install_callback` 按 `uname -m` 软链 | 违反 `all` 的语义定义；包体积翻倍；文档未给出 `TRIM_SYS_ARCH` 取值枚举，映射逻辑不可核实；多一个必须幂等的生命周期脚本，故障面扩大 |
| Node.js + `install_dep_apps=nodejs_v22`，纯 JS 单包 | 与官方 Native 案例一致且能 `platform=all`，但团队骨架已定 Go；且 SSE 与并发更依赖运行时版本 |

> **不可变**：已接受后不得修改本文件；改变主意请新建 ADR 并标注「取代」。
