# K01 · Go 静态分发与单包双架构打包

- 类别：架构 / 打包
- 状态：当前有效
- 来源：ADR-0008（单包双架构，取代早期双包决策）、ADR-0001（仅 Go 静态编译原则部分继续有效）
- 实测：2026-12-10 x86_64 真机；2026-12-10 CI 产物独立校验

## 结论

1. **后端以静态二进制随包分发**：fnOS 官方运行时只有 python312 / nodejs_v22 / java-21-openjdk，**没有 Go 运行时**，故不声明 `install_dep_apps`。用 `CGO_ENABLED=0 GOOS=linux GOARCH=amd64|arm64 go build -trimpath -ldflags="-s -w"` 编译，仅用 Go 标准库，静态链接、无第三方依赖。
2. **一个 `.fpk` 同时含两个架构的 ELF**：manifest `platform=all`，`app/server/` 下放 `<bin>-amd64` 与 `<bin>-arm64`。产物命名 `<appname>-all-<version>.fpk`。
3. **启动脚本按架构选二进制，绝不静默回落**：
   - 读官方变量 `TRIM_SYS_ARCH`，小写归一化 + 去空白后匹配；
   - 匹配不到再读 `uname -m` 归一化后匹配；
   - 两个来源都识别不了才 `report_failure` + `return 1` 大声失败，报错同时带两个原始值；**任何情况下都不默认选某一个二进制**。
4. **映射表**：`x86|x86_64|amd64` → amd64；`aarch64|arm64` → arm64。未知简写（如 `arm`/`aarch`）交给 `uname -m` 判定：64 位设备返回 `aarch64/x86_64` 会命中，32 位设备返回 `armv7l` 不命中而失败——本应用没有 32 位产物，失败是正确行为。
5. **实测回填**：x86_64 内核真机 `TRIM_SYS_ARCH=x86`（非 `x86_64`/`amd64`）；早期版本因 case 未含 `x86` 触发 fail loud 导致启用失败，v0.3.2 已修正。ARM 设备的注入值仍待实测，`uname -m` 兜底已覆盖。
6. **ELF 门禁**：CI 校验两个二进制的 ELF `e_machine`（62=EM_X86_64 / 183=EM_AARCH64），架构配错直接 FAIL；权限须为 0755。

## 约束与风险

- 官方 manifest 文档字面定义 `all` 为「仅当包不含特定架构二进制时使用」；FAQ 另留「必要时分别提供对应产物并在运行时选择」的口子。**单包含双架构原生二进制无官方明文背书，审核放行需装机/过审实测**；若被拒，回退为按 `platform=x86/arm` 打两个包，本条其余架构检测与日志加固可保留。
- 包体积代价：两个约 7MB 的 ELF，压缩后增加约 5MB。
- 装机目录布局（实测）：`/var/apps/<appname>/` 为元数据目录；`TRIM_APPDEST` → `target` 符号链接（`/vol1/@appcenter/<appname>`）；`TRIM_PKGVAR` → `var`（`/vol1/@appdata/<appname>`）；系统日志在 `/var/log/apps/<appname>.log` 与 `journalctl` 的 TRIMEVENT。
- 生命周期脚本必须 LF（`.gitattributes` 强制），CRLF 会导致 fnOS 上 shebang 失效。

## 验证

- 本地：架构分支门禁 AB01–AB05 + 行为自测（已知值/大小写/空值/未知值兜底/双源失败退出码/报错含原始值）。
- CI：交叉编译双 ELF → `e_machine` 校验 → 产物校验脚本全 PASS。

## 变更记录

- 初版：单包双架构（取代早期双包打包决策）。
- v0.3.2：加入 `x86` 实测值、小写归一化、`uname -m` 兜底与失败信息双写。
