# K04 · 平台开放 API 最小必要原则

- 类别：平台 / 权限
- 状态：当前有效
- 来源：ADR-0004

## 结论

1. 本期**不声明任何 `api-scope`**、不读取 `TRIM_API_TOKEN`、不调用 `/var/run/trim_open_gateway_apiscope.socket`、不安装前端 JS SDK。
2. 身份只使用统一网关转发的 `X-Trim-Userid`；manifest 设 `disable_authorization_path=true`；`config/resource` 仅声明 `data-share`。
3. 需要读取平台配置或用户文件能力时，先取回 `/api/calling` 正文、单独评审再实现——**不许假设未公开接口**。

## 约束与风险

- 已抓取的官方文档快照只包含 `/api/calling` 的索引与更新日志引用，**不含正文**，scope 声明方式与请求结构无法逐字核实；按最小必要原则不实现。
- 若后续版本要做「从文件管理器选代码文件来审查」这类功能，必须补做授权流程与后端 ACL 校验，不能复用本期设计。
- 不预先声明常用 scope 以便扩展：违反最小必要、扩大权限面，且未核实的 scope 名可能导致安装失败。

## 验证

- 安装无授权跳转；manifest 无 api-scope；服务端未引用开放 API Socket 与 token；身份来源只有网关注入 Header。
