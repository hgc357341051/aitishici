# ADR-0009: fnpack 官方签名发布（弃用 --nosign 打包）

- 状态：已接受
- 日期：2026-12-11
- 决策者：运维评审（用户反馈驱动）
- 相关：ADR-0008（单包双架构，签名不影响其形态）

## 背景

此前所有 `.fpk` 均用 `fnpack build --nosign` 打包。fnpack 官方对 `--nosign` 的定位是
"For local debugging only"——未签名包带不出 `META-INF/` 签名三件套，**用户反馈无法
发布到官方开发者平台**（上架审核拒收）。

fnpack 1.3.4 官方示例支持显式签名：

```bash
fnpack build --key ./developer.key --cert ./developer.crt
```

签名后 fpk 内自动写入 `META-INF/signature.json`、`META-INF/checksums.json`、
`META-INF/developer.crt` 三件套。

证书链路：本地 `openssl` 生成 `developer.key` + `developer.csr` → 开发者在官方
开发者平台用 CSR 签发 `developer.crt` → 拿回 crt 后即可本地/CI 签名打包。本 ADR
落地时 crt 尚未签发，故只改工作流与校验脚本，不做端到端签名验证（属预期）。

## 决策

1. **`--nosign` 弃用**：release.yml 中 fnpack build 改为显式
   `fnpack build --key "$RUNNER_TEMP/developer.key" --cert "$RUNNER_TEMP/developer.crt"`。
   `--nosign` 仅保留给本地调试，绝不进入发布链路。
2. **CI 密钥注入**：仓库 Secrets 配 `FNPACK_KEY_B64` / `FNPACK_CERT_B64`
   （内容为 developer.key / developer.crt 的 `base64 -w0` 编码——PEM 多行文本会被
   GitHub Secrets 尾部 trim 损坏，必须 base64）。workflow 用 `base64 -d` 还原到
   `$RUNNER_TEMP` 下临时文件，随后自检（非空、key 含 `BEGIN` 头、crt 含
   `BEGIN CERTIFICATE` 头、`openssl x509` 可解析）。任一 Secret 缺失或文件非法
   **立即 fail loud**，输出「缺少签名 Secrets：请配置 FNPACK_KEY_B64 /
   FNPACK_CERT_B64（内容为 developer.key / developer.crt 的 base64）」——
   **不允许静默回退到 `--nosign`**。
3. **私钥边界**：`developer.key` 只保存在本地 `.signing/`（已加入 `.gitignore`）
   与 GitHub Secrets 两处，**绝不进入仓库**；CI 上只落 `$RUNNER_TEMP`（runner
   一次性，运行结束即销毁）。
4. **签名包禁改归档**：签名包带 `META-INF/` 清单，任何重打 tar / 改 tar header 的
   事后修档（如 `scripts/pack_fpk.py` 的权限修正 + checksum 重算）都会破坏签名。
   签名发布必须由 fnpack 一次成型（CI 用 Linux 原生 fnpack，权限真实可读，本就
   不依赖 pack_fpk.py）；`pack_fpk.py` 仅限本地 Windows `--nosign` 调试包。
5. **CI 校验闭环**：`ci_verify_fpk.py` 新增 `--require-signature` 开关，release.yml
   启用——校验外层 `META-INF/signature.json` / `checksums.json` / `developer.crt`
   三件存在且非空，缺失即阻断上传 Release。本地未签名构建不加该开关，行为不变。

## 理由与风险

- 签名是上架官方开发者平台的硬门槛，无签名即无发布，没有备选。
- Secrets 用 base64 而非原样 PEM：GitHub Secrets 不保证多行文本原样保留（尾部
  换行会被 trim），base64 单行无损；解码后用 PEM 头自检兜底。
- 残余风险：`--key/--cert` 的签名包能否通过官方平台审核，需等 crt 签发后首次
  tag 发布实测；若 fnpack 对签名包另有格式要求，按官方 app-signing 文档修订。

## 备选方案

| 方案 | 为什么没选 |
|---|---|
| 继续 `--nosign` | 官方定位仅限本地调试，开发者平台拒收，等于无法发布 |
| 把 developer.key 明文存仓库 | 私钥入库是不可逆事故；仓库公开后任何人可冒签 |
| CI 内临时生成自签证书 | 平台签发的 crt 才算官方信任链，自签等于未签名 |
