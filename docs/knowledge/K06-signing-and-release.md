# K06 · fnpack 官方签名与发布

- 类别：发布 / 供应链
- 状态：当前有效（已在 CI 与 Release 实测通过）
- 来源：ADR-0009
- 实测：2026-12-10 首次签名 tag 发布，产物独立校验通过

## 结论

1. `--nosign` 官方定位为 "For local debugging only"，**未签名包无法发布到官方开发者平台**。发布链路一律 `fnpack build --key <key> --cert <cert>`，签名后包内自动写入 `META-INF/signature.json`、`META-INF/checksums.json`、`META-INF/developer.crt` 三件套。
2. **证书链路**：本地 `openssl` 生成 `developer.key` + `developer.csr` → 开发者在官方平台用 CSR 签发 `developer.crt` → 拿回 crt 即可本地/CI 签名打包。证书有有效期，需关注续期；平台对同一开发者的有效证书数量有限制。
3. **CI 密钥注入**：仓库 Secrets 配 `FNPACK_KEY_B64` / `FNPACK_CERT_B64`，内容为 PEM 文件的 `base64 -w0` 单行值（多行 PEM 会被 Secrets 尾部 trim 损坏）。工作流用 `base64 -d` 还原到 `$RUNNER_TEMP`，随后自检非空、PEM 头、`openssl x509` 可解析。任一 Secret 缺失或非法**立即失败，绝不回退 `--nosign`**。
4. **私钥边界**：私钥只保存在本地 `.signing/`（已 gitignore）与 GitHub Secrets，绝不进仓库；CI 上只落一次性临时目录。
5. **签名包禁改归档**：任何重打 tar / 改 tar header 的事后修档（如权限修正 + checksum 重算）都会破坏签名。签名发布必须由 fnpack 一次成型——CI 用 Linux 原生 fnpack，权限真实可读，本就不依赖本地 Windows 的归档修正脚本。
6. **校验闭环**：产物校验脚本加 `--require-signature` 开关，校验三件套存在且非空，缺失即阻断上传 Release；本地未签名调试构建不加该开关。

## 约束与风险

- 签名是上架官方平台的硬门槛，没有备选路径。
- Secrets 用 base64 而非原样 PEM；解码后用 PEM 头自检兜底。
- 残余风险：签名包能否通过官方平台审核需首次提交实测；若平台另有格式要求，按官方 app-signing 文档修订。

## 验证

- CI 日志中签名 build 与 `--require-signature` 校验全 PASS。
- 从 Release 下载产物独立复核：三件套齐全、包内证书指纹与本地证书一致、`signature.json` 算法与摘要正确、双 ELF 与权限正常。
