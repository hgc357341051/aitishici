# K05 · 场景模板、工作规则与 AI 辅助生成

- 类别：领域 / 提示词引擎
- 状态：当前有效（含两次范围变更后的最终结论）
- 来源：ADR-0005（v2.0，其中 rules 格式约束部分已被取代）、ADR-0006（v2.1 解禁）、ADR-0007（解禁边界澄清）

## 结论

1. **统一提示词模板（v2.4，取代 v2.0 的固定骨架 + 注入段）**：`DefaultRules` / `PolishRules` / `EnhanceRules` 以 `EnhanceRules` 为基准，移除所有 `{{SCENE_LABEL}}`/`{{SCENE_KEY}}`/`{{TASK_LABEL}}`/`{{RULES}}`/`{{USER_INPUT}}` 占位符，统一以 `USER INPUT:` 分隔 system/user，并以 `{{ 用户输入的内容 }}` 作唯一输入嵌入占位符；`BuildPrompt` 按该标记一次性纯文本替换，不二次展开。内置种子 9 项：`general/general` 已删除，新增 `development/prompt_enhance`（标签「通用」），通用场景保留 `prompt_polish`（润色增强）与 `prompt_enhance`（提示词增强）。`prompt_polish` 与 `prompt_enhance` 不执行 `ParseElements`，结果按原文展示；其余任务照常解析六要素，`ParseElements` 的 `headings` 不变。
2. **场景/任务动态化**：从 `<DATA_DIR>/users/u_<uid>/scenes.json` 读取，内置项仅作首次种子、用户可增删改（含删除）；文件空/损坏/规则空时按 `BuiltinRulesFor(task_type)` 回落对应内置模板并返回 `fallback:true`，不让增强请求整体失败；空 `task_type` 回落 `prompt_enhance`。
3. **模型新增字段仅作能力标记**：`thinking` / `custom_protocol` / `max_input_tokens` / `max_output_tokens` 只存储不驱动 Provider 请求，`max_tokens` 仍固定；不得改变既有 v1 字段语义。
4. **`rules` 格式已解禁**：不禁止六节标题字面量与 `{{` 占位符，`maxLength: 8000` 仅作资源上限（超长仍报错）；AI 生成的 rules **原样返回纯文本**，不改写、不加标题、不套模板、不截断语义。
5. **解禁边界仅限 `rules` 字段**：`scene_label` / `task_label` 仍受 `validateLabel` 约束——禁止六节标题字面量、`{{` 占位符与换行，非法返回 42208。原因：label 会拼进固定骨架标题行，污染会破坏逐要素切分与兼容；rules 不参与骨架结构。前端对 label 做专用即时校验，不恢复 rules 的禁用校验。
6. **两个 AI 辅助生成端点**：`POST /api/v1/generate/scene` 与 `POST /api/v1/generate/rules`，双前缀注册，统一信封，调用用户所选模型、走既有 Provider 归一化接口、**零自动重试**。`generate/scene` 要求严格 JSON、剥 markdown 围栏后逐字段校验，非法输出返回专用错误码，**禁止静默兜底或编造标识字段**；解析成功后 `rules` 由服务端按 `BuiltinRulesFor(task_type)` 填充内置模板，不依赖模型输出或外部规则；结果只回填表单不落盘，落库仍走 scenes 端点。`generate/rules` 仍原样返回纯文本。
7. **排序与工作台显示开关（v2.5）**：`Scene` 新增 `sort_order`（-100000–100000，降序，数字越大越靠前）与 `show_in_workbench`（bool，默认 true）。`GET /api/v1/scenes` 按 `sort_order` 降序返回；增强工作台先按开关过滤再分组，默认选中排序最高项（内置种子 `development/prompt_enhance`「通用」排序 90，故默认「开发 / 通用」，不写死 key）。`POST /scenes` 省略 `sort_order` 取当前最大值 + 1、省略 `show_in_workbench` 默认 `true`，使「新增组合」与 AI 生成回填保存后立刻出现在工作台最前；`PATCH` 省略保持原值；越界 42208。旧 `scenes.json` 缺字段时回落 `0` / `true`，不隐藏既有组合；开关只隐藏工作台入口，不删组合、不影响增强与历史。

## 约束与风险

- rules 含六节标题时，增强输出可能出现标题重复或要素切分位置变化，属用户自担范围（前端提示「规则内容由你负责」）。
- 生成端点与增强同属付费调用：零重试、失败明确指出字段、不回传上游原文避免泄露。
- 新增纯增量变更保持在 `/api/v1` 追加，不开 `/api/v2`；v1/v2 既有端点、字段名、类型、语义不变。

## 验证

- rules 含六节标题/占位符可保存且增强不破坏骨架；label 含同类字面量被 42208 拒绝且前端即时提示。
- generate/scene 非法模型输出（围栏外文本、字段缺失、pattern 不符）均返回明确错误且不落盘。
- v2.5：默认列表首项为「开发 / 通用」（sort_order=90）；PATCH 调高排序值与关闭开关生效；POST 省略两字段得到 `max+1` / `true` 并置顶；越界 42208；旧 scenes.json 缺字段回落 `0` / `true` 且不重新播种（Go 集成测试 `integration_scenes_order_test.go`）。

## 变更记录

- v2.0：固定骨架 + rules 可编辑 + 场景动态化（当时的 rules 格式限制已被 v2.1 取代）。
- v2.1：rules 格式解禁；新增两个 AI 生成端点与专用错误码；明确 label 不解禁。
- v2.2：新增内置 `general/prompt_polish`（润色增强），种子 7→8；按 `task_type` 以 `polishRules` 全文作为 system message、user message 原样发送草稿，跳过六要素解析与格式告警；前后端流式/历史详情均按原文展示。
- v2.3：新增内置 `general/prompt_enhance`（提示词增强），种子 8→9；英文模板按 `USER INPUT:` 拆成 system/user，`{{ 用户输入的内容 }}` 一次性纯文本替换，跳过六要素解析与格式告警。
- v2.4：统一三套内置模板、移除场景/任务占位符、统一 `{{ 用户输入的内容 }}`；删除 `general/general`、新增 `development/prompt_enhance`（通用），种子维持 9 项；`BuiltinRulesFor` 按 task_type 回落；`generate/scene` 产出模板配置内置 Rules。
- v2.5：新增 `sort_order` 降序与 `show_in_workbench` 显示开关；种子按排序值重排使工作台默认「开发 / 通用」；新增组合默认最高排序 +1 且可见；旧数据缺字段回落 `0` / `true`。
- v2.6：新增 `GET /api/v1/models/available/{id}` 上游模型目录（OpenAI 兼容 `/models`、Anthropic `/v1/models`，id 去重升序；上游失败 ok=false 业务结果）；前端模型表单 / AI 生成面板 / 工作台统一经 `useModelCatalog` + `ModelCatalogSelect` 提供上游模型下拉，默认选中当前已配置模型，目录不可用回落手输。
