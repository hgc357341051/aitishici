# 门禁与检查点工具

零依赖，纯 Python 标准库。**复制到生成的项目里**，不是留在专家包里。

```
项目根/
├── scripts/gates/
│   ├── verify.py                 # 入口：按阶段跑齐
│   ├── gates.py                  # G01–G20 界面/前端门禁
│   ├── gates_engineering.py      # E01–E26 后端/数据/安全/集成门禁
│   ├── layout_variety_check.py   # 版式纪律
│   ├── craft_baseline_check.py   # 工艺底线（浏览器表面 + 拒绝清单）
│   ├── design_presence_check.py  # 设计存在感
│   ├── visual_align_check.py     # 视觉对齐
│   ├── responsive_check.py       # 响应式
│   ├── ux_score.py               # UX 证据表（只列证据，不打分）
│   ├── checkpoint.py             # best_so_far + 平台期
│   ├── review_coverage.py        # 评审替代覆盖率
│   ├── backup_check.py           # 备份与恢复十项（无数据项目判不适用）
│   └── handbook_check.py         # 交付说明书
└── gates.config.json             # 配置（可选）
```

## 0. verify.py —— 一键验收（推荐入口）

各脚本单独也能跑，但「记得跑哪个」本身就是失败点。

```bash
python3 scripts/gates/verify.py --phase 3   # 开工/开发中：门禁 + 检查点
python3 scripts/gates/verify.py --phase 4   # 验收：+ 评审替代覆盖率
python3 scripts/gates/verify.py --phase 5   # 交付：+ 交付说明书
python3 scripts/gates/verify.py --all
```

任一阻断项 FAIL → `exit 1`，并打印缺口。

```
界面门禁（G01–G20）           PASS
工程门禁（E01–E20）           FAIL
版式纪律（四项）                SKIP
...
```

**界面类检查只在项目有页面时执行**：纯后端 / CLI / 数据管道项目自动 SKIP，不判失败。
跳过会明确写「未执行」并说明原因——**静默通过是最危险的结果**。

## 1. gates.py —— 界面门禁（G01–G20）

```bash
python3 scripts/gates/gates.py              # 跑全部
python3 scripts/gates/gates.py G01 G13      # 只跑指定
python3 scripts/gates/gates.py --list       # 列出
python3 scripts/gates/gates.py --json       # 机器可读
python3 scripts/gates/gates.py --root ../app
```

退出码：`0` 全过 / `1` 有失败 / `2` 参数错误。

| 码 | 门禁 | 判定 |
|----|------|------|
| G01 | emoji 作为图标 | 源码出现 emoji 字符 |
| G02 | 硬编码颜色 | 组件里写字面色值（Token 文件豁免） |
| G03 | 单文件行数 | >300 行 |
| G04 | 分层依赖方向 | repository→service/controller、service→controller |
| G05 | 双主题定义 | 有 `:root` 变量但无暗色块 |
| G06 | 字号种类 | 单文件 >5 种 |
| G07 | 圆角越界 | 不在 R4/8/12/16/20/28 |
| G08 | 图标库混用 | >1 个图标库 |
| G09 | 浮层未 portal | `role=dialog` 但无 portal/Teleport |
| G10 | 测试反作弊 | `it.skip/only`、`xit`、`fit` |
| G11 | 按文件覆盖率 | 读 coverage-summary.json，低于阈值 |
| G12 | 孤儿文件 | 未被任何文件引用 |
| G13 | 视觉缺陷 | 间距非刻度 / z-index 非阶层 / 缺中文字体栈 |
| G14 | AI 味签名 | 单文件命中 >2 类 |
| G15 | 改动范围 | git diff 文件数/行数超阈值 |
| G16 | 动效纪律 | transition:all / ease-in / 布局属性 / >300ms / scale(0) / 循环无 reduce |
| G17 | 排版纪律 | 全站字号 >6 种 / 标题字面量 >48 字 |
| G18 | 触控与表单 | h-screen / input 无 label / 阻止粘贴 / 图标按钮无 aria-label |
| G19 | 浏览器兼容风险 | 100vh / 缺 playsinline / :has 无 @supports / backdrop-filter 缺前缀 / 只有 webkit 滚动条 / 未配 browserslist |
| G20 | 数据管道风险 | 裸 INSERT（非幂等）/ 硬编码日期 / dropna 未记数 |

## 2. gates_engineering.py —— 工程门禁（E01–E26）

界面门禁管「看起来对不对」，这一套管**「跑起来会不会出事」**。

```bash
python3 scripts/gates/gates_engineering.py                  # 跑全部
python3 scripts/gates/gates_engineering.py E02 E07 E09      # 只跑指定
python3 scripts/gates/gates_engineering.py --list
python3 scripts/gates/gates_engineering.py --min-sev P0     # 只看 P0
python3 scripts/gates/gates_engineering.py --json
```

| 码 | 门禁 | 判定 | 级别 |
|----|------|------|:---:|
| E01 | 入口参数未校验 | 读 `req.body`/`request.json` 但全项目无校验库 | P0 |
| E02 | SQL 与命令拼接 | 插值串进入 `query/execute/shell`（含「先拼后传」） | P0 |
| E03 | 金额用浮点类型 | `price float/double` 列；金额走 `parseFloat`/`toFixed` | P0 |
| E04 | 多写无事务 | service/handler 内 ≥2 处写操作，无事务边界 | P1 |
| E05 | 循环内 IO | `for/forEach` 内 `await` 数据库或网络（N+1） | P1 |
| E06 | 静默吞异常 | `catch{}` / `except: pass` / 返回假值 | P1 |
| E07 | 硬编码密钥 | key/secret/token 赋字面值，或真实密钥前缀 | P0 |
| E08 | 路由无鉴权 | 路由文件零鉴权判断 | P0 |
| E09 | 越权（IDOR） | 按请求 id 直取，无归属过滤 | P0 |
| E10 | 列表查询无上限 | `findMany`/`SELECT` 无 `take/limit` | P1 |
| E11 | 外部调用无超时 | `fetch`/`axios`/`requests` 无 `timeout`/`signal` | P1 |
| E12 | 扣减无守卫 | `SET stock=stock-1` 无 `where >=` 守卫（超卖） | P0 |
| E13 | 无界重试 | `while(true)` 重试无次数与退避 | P1 |
| E14 | 时间未带时区 | `datetime.now()`/`time.time()` 无 tz | P1 |
| E15 | 资金写无幂等 | 动钱接口无幂等键（P0）；建单/预约无幂等键（P1） | P0/P1 |
| E16 | 日志泄敏 | 日志打印 token/密码/身份证/手机号 | P0 |
| E17 | 关联列无外键索引 | 建表 `xxx_id` 无 `REFERENCES` 且无索引 | P1 |
| E18 | 环境变量静默兜底 | `SECRET/URL` 带字面默认值（配置错也不报错） | P1 |
| E19 | 破坏性迁移无回滚 | `DROP/TRUNCATE/ALTER TYPE` 无 down/备份 | P0 |
| E20 | 调试残留 | `debugger` / `pdb` / 硬编码 `localhost:port` | P1 |
| E21 | 上传未限大小/类型 | 有上传处理器但缺大小上限或魔数嗅探 | P0 |
| E22 | 文件名参与路径 | `originalname` 拼进 path/存储键（穿越、双扩展名） | P0 |
| E23 | 上传目录在 Web 根 | `public/uploads` 或 static 暴露上传目录 | P0 |
| E24 | 事务内发消息 | `transaction` 块内调邮件/短信/推送 | P0 |
| E25 | 回调未验签 | 对外 webhook 路由无 HMAC/签名校验 | P0 |
| E26 | OAuth 缺 state | 授权流程无 `state`/PKCE | P0 |

**共同点：这些缺陷语法完全合法、跑起来也不报错。**
注入只在特定输入下炸；越权只在两个账号之间暴露；金额误差只在第 1000 单累积。
所以只能靠模式匹配逼到明面上，再由人判断是不是误报。

判定为误报时的正确做法：**在代码里写一句为什么安全**，而不是从脚本里删掉规则。

### 实测基线（2026-10-19）

| 样本 | 结果 |
|------|------|
| 故意做坏的后端（13 类问题、5 文件） | **20/20 FAIL**，P0 13 · P1 15，全部定位到 `文件:行` |
| 干净后端（TS + SQL，含事务/幂等/超时/归属过滤/回滚） | **0 命中**（零误报） |
| 干净 Python/FastAPI 服务 | **0 命中** |
| 上传/消息/集成坏样本（4 文件） | E21–E26 **六条全中**，P0 11 |

修过三个真实误报（都已写进回归样本）：`session_scope()` 未识别为事务；
`>= :a` 参数化守卫未识别；`httpx.post` 被当成路由。
另修两个：`is_test` 用子串匹配会把 `latest/`、`contest/` 判成测试目录；
E25 把「出站调用 `/hook` 地址」误判成入站回调（规则改为只认路由定义）。

## 3. checkpoint.py —— best_so_far

解决「越改越差没人察觉」（强制二次修订会让正确率 0.820→0.673）。

```bash
python3 scripts/gates/checkpoint.py init
python3 scripts/gates/checkpoint.py save before-fix
# ……改代码……
python3 scripts/gates/checkpoint.py check      # 与 best 比，变差则 exit 1
python3 scripts/gates/checkpoint.py diff <a> <b>
python3 scripts/gates/checkpoint.py best
python3 scripts/gates/checkpoint.py plateau    # 连续 3 次同分 → 遗忘协议，exit 1
```

| 结论 | 含义 | 动作 |
|------|------|------|
| 更好 | 分数提升 | 更新 best_so_far |
| 未变差（无进展） | 分数不变 | 连续 2 轮 → 停止修订，升级 |
| **变差** | 有检查由过转过 | **回退到 best，不要继续叠加修改** |
| **[PLATEAU]** | 连续 3 次同分（原地打转） | **执行遗忘协议**：归档 → 只留 best 结论/验收标准/失败路径 → 开新上下文 → 换策略 |

平台期按**文件指纹去重**判定——同一份代码重复检查三次不算三次尝试；全满分也不算平台期。

## 4. review_coverage.py —— 评审替代覆盖率

6 个风险域 × 4 类证据（测试 / 对抗审查 / 用户确认 / 机械门禁）。

```bash
python3 scripts/gates/review_coverage.py
python3 scripts/gates/review_coverage.py --allow-none   # 确认本项目确实无风险域
```

P0 域覆盖 <50% → `exit 1` 拒绝交付。**一个风险域都没识别出来也是 `exit 1`**——
「没检测到风险」不等于「没有风险」，静默通过是最坏的结论。

## 5. backup_check.py —— 备份与恢复十项

**这是唯一「出事不可逆」的检查项。** 代码写错能改，数据删了就是没了。

```bash
python3 scripts/gates/backup_check.py --init    # 生成 BACKUP.md 模板
python3 scripts/gates/backup_check.py           # 检查
python3 scripts/gates/backup_check.py -f 备份方案.md
```

| 码 | 检查 | 必填 |
|----|------|:---:|
| B01 | 备份方案文件存在 | 是 |
| B02 | RPO 有可判定数字（如「≤5 分钟」） | 是 |
| B03 | RTO 有可判定数字 | 否 |
| B04 | 六类资产覆盖：数据库/对象存储/配置/密钥/定时任务/第三方 | 是（缺 ≤3 项） |
| B05 | 全量保留 ≥14 天，且有 30 天以上归档 | 否 |
| B06 | 异地/跨区副本声明 | 是 |
| B07 | 恢复步骤 ≥3 步 | 是 |
| B08 | 90 天内有演练记录 | 是 |
| B09 | 演练记录含行数/校验和校验 | 否 |
| B10 | 备份脚本质量：pipefail / `-Fc` / 校验和 / 保留策略 | 否 |

**退出码 3 = 不适用**：项目里没有数据存储（无 `.sql` / ORM schema / 连接串）时返回 3，
编排器显示 SKIP 而不是 PASS——「不用备」和「备好了」是两件事。

**它证明不了备份能恢复。** 只有演练能证明。门禁防的是「忘记写」，不是「假装做了」。

## 6. handbook_check.py —— 交付说明书检查

```bash
python3 scripts/gates/handbook_check.py --init      # 生成 DELIVERY.md 模板
python3 scripts/gates/handbook_check.py            # 检查
python3 scripts/gates/handbook_check.py -f 说明书.md
```

检查 10 项：六节是否齐全且有内容、「暂时做不到」≥3 条、数据节含备份与恢复、附件三项（可用地址/账号归属/系统图）、八项签字是否勾选，以及**用户可见章节里有没有术语泄漏**。

**实测**：空模板 0/10；填完整 10/10；把「不需要安装」改成「采用 JWT 鉴权，接口幂等，灰度发布」→ 立刻报 `出现术语：JWT、幂等、灰度、鉴权`。

## 7. gates.config.json

```json
{
  "src": ["src", "app", "tests"],
  "maxFileLines": 300,
  "maxChangedFiles": 10,
  "maxChangedLines": 400,
  "coverageFile": "coverage/coverage-summary.json",
  "coverageMin": 60,
  "engineering": { "exclude": ["vendor"], "minSev": "P0" },
  "verify": [
    { "name": "gates", "cmd": "python3 scripts/gates/gates.py --json" },
    { "name": "engineering", "cmd": "python3 scripts/gates/gates_engineering.py --json" },
    { "name": "typecheck", "cmd": "npm run typecheck" },
    { "name": "test", "cmd": "npm test -- --coverage --silent" }
  ]
}
```

`verify` 决定 checkpoint 跑哪些命令。**至少包含两条门禁 + 类型检查 + 测试**。

## 8. 规则晋升（Rule of Three）

`pitfalls.jsonl` 记录每次踩坑。同一类问题出现三次 → 升级为门禁。

```jsonl
{"date":"2026-10-19","project":"demo","phase":3,"what":"退款接口直接按 id 查单","why":"AI 不区分「有 id」和「有权限」","fix":"E09","hits":1}
```

| 次数 | 处置 |
|:---:|------|
| 1 次 | 只记进 `pitfalls.jsonl`，不建规则 |
| 2 次 | 写进对应知识库的反模式节 |
| 3 次 | 升级为 G/E 编号门禁 |

## 9. 注意事项

- **扫描后缀要够全**：`.ts .tsx .js .jsx .vue .svelte .html .css .scss .py .sql .go .java .rb .php`。
  早期只有前端后缀，导致 `Python/SQL` 的后端与管道代码完全绕过所有门禁。
- **G11 需要覆盖率报告**：没有 `coverage-summary.json` 时静默跳过，不算通过也不算失败。
- **G15 需要 git**：非 git 目录静默跳过。
- **G12 是启发式**：动态 import / 字符串拼路径可能漏判，结果里写的是「疑似」。
- **G14 是计数不是禁用**：紫渐变在正确语境下合理，规则是「单页不超过 2 类」。
- **门禁只覆盖已知模式**：业务规则、权限矩阵、金额规则仍需人确认。
- 脚本随项目走，**升级专家包不会自动更新已生成项目里的副本**。
