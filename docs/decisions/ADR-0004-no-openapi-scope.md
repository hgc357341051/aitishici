# ADR-0004: 本期不声明 api-scope、不调用平台开放 API

- 状态：已接受
- 日期：2026-12-09
- 决策者：高见远（首席架构师）

## 背景

fnOS 开放 API 允许应用通过前端 JS SDK / 后端 Unix Socket 读平台配置、访问用户文件、做路径转换与权限检查。团队提供的资料中提到后端 Socket 与 `TRIM_API_TOKEN`，但已抓取的 `llms-full.txt` 快照只包含 `/api/calling` 的索引与更新日志引用，**不含正文**，具体 scope 声明方式与请求结构无法逐字核实。本应用的全部功能——模型 CRUD、提示词增强、会话管理——都只用自己的 JSON 文件与用户配置的模型服务，不需要任何平台能力。

## 决策

我们将采用 **最小必要原则**：本期不声明任何 `api-scope`，不读取 `TRIM_API_TOKEN`，不调用 `/var/run/trim_open_gateway_apiscope.socket`，不安装前端 JS SDK；身份只使用统一网关转发的 `X-Trim-Userid`。需要读平台配置或文件能力时，先取回 `/api/calling` 正文、单独出 ADR 再实现。

## 后果

- 变容易的：无授权跳转流程、无 scope 审核面、无 token 泄露风险；安装体验更短。
- 变困难的：若 v2 要做"从文件管理器选代码文件来审查"这类功能，必须补做授权流程与后端 ACL 校验，不能复用本期设计。
- 引出的新决策：`manifest.disable_authorization_path=true`；`config/resource` 仅声明 `data-share`；网关 Header 是唯一身份来源（见 SPEC §8.7）。

## 备选方案

| 方案 | 为什么没选 |
|---|---|
| 预先声明常用 scope 以便扩展 | 违反最小必要；扩大权限面；且未核实的 scope 名可能导致安装失败 |
| 直接按团队提供的 Socket 路径实现 | 快照无正文，无法核实请求结构与错误语义，属于假设未公开接口 |

> **不可变**：已接受后不得修改本文件；改变主意请新建 ADR 并标注「取代」。
