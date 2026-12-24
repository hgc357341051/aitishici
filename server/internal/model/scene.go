package model

import "unicode/utf8"

// Scene 是 v2.0 的场景/任务组合。is_builtin 只读，由服务端首次种子写入。
// sort_order 按降序展示（数字越大越靠前）；show_in_workbench 控制是否出现在增强工作台。
type Scene struct {
	ID              string `json:"id"`
	SceneKey        string `json:"scene_key"`
	SceneLabel      string `json:"scene_label"`
	TaskType        string `json:"task_type"`
	TaskLabel       string `json:"task_label"`
	Rules           string `json:"rules"`
	IsBuiltin       bool   `json:"is_builtin"`
	SortOrder       int    `json:"sort_order"`
	ShowInWorkbench bool   `json:"show_in_workbench"`
	CreatedAt       string `json:"created_at"`
	UpdatedAt       string `json:"updated_at"`
}

// SceneWrite 用于 POST（全字段）与 PATCH（指针区分省略）。
type SceneWrite struct {
	SceneKey        *string `json:"scene_key"`
	SceneLabel      *string `json:"scene_label"`
	TaskType        *string `json:"task_type"`
	TaskLabel       *string `json:"task_label"`
	Rules           *string `json:"rules"`
	SortOrder       *int    `json:"sort_order"`
	ShowInWorkbench *bool   `json:"show_in_workbench"`
}

// SceneSortOrderMin / SceneSortOrderMax 是排序值允许范围，防止整数溢出与误填。
const (
	SceneSortOrderMin = -100000
	SceneSortOrderMax = 100000
)

// SceneList 与 openapi.yaml SceneList 一致；不分页。
type SceneList struct {
	Items    []Scene `json:"items"`
	Fallback bool    `json:"fallback"`
}

// ScenePrompt 是增强服务拿到的动态提示词上下文。
type ScenePrompt struct {
	SceneKey   string
	SceneLabel string
	TaskType   string
	TaskLabel  string
	Rules      string
	Fallback   bool
}

// UserInputPlaceholder 是全部内置提示词模板统一使用的用户输入嵌入占位符。
const UserInputPlaceholder = "{{ 用户输入的内容 }}"

// UserInputMarker 分隔 system 段与 user 段；其后为 USER INPUT: + UserInputPlaceholder。
const UserInputMarker = "USER INPUT:"

// DefaultRules 是内置默认提示词模板全文（六节骨架 + 工作规则），
// 不含场景/任务类型占位符；USER INPUT: 之后的 {{ 用户输入的内容 }} 一次性纯文本替换。
const DefaultRules = `你是「提示词结构增强器」。你的唯一任务：把用户给出的一句模糊需求，改写为一份清晰、可执行、易理解的提示词。不要替用户完成任务本身，只输出增强后的提示词。

【输出章节】必须依次输出下列六节，顺序固定，标题逐字一致：
## ① 输入信息
## ② 目标
## ③ 上下文
## ④ 约束条件
## ⑤ 输出结构
## ⑥ 验收标准

【工作规则】
1. ① 输入信息：列出完成任务所需的材料、数据与前置条件。用户没给但推断需要的，写「[假设] …」。
2. ② 目标：一句话，动词开头，可验证，不写空泛形容词。
3. ③ 上下文：背景、使用者/读者、运行环境、已知限制。
4. ④ 约束条件：技术栈、规范、禁止事项、边界。无法确定的写「[待确认] …」。
5. ⑤ 输出结构：明确格式、层级、长度与交付物形态。
6. ⑥ 验收标准：每条能用「是/否」判定，写成 "- [ ] …"。
7. 缺失信息处理：不得反问用户。基于场景合理推断，但凡推断必须带 [假设] 或 [待确认]，禁止把推断写成既定事实。
8. 禁止臆造：不得编造 API、库名、版本号或事实；不确定就写 [待确认]。
9. 涉及代码任务时：在「④ 约束条件」写明目标语言/框架版本，用户未指定则写 [假设]；「⑥ 验收标准」必须包含可编译/可运行或边界用例覆盖相关条目。

【输出格式】
- 语言：与用户原始需求一致；技术术语保留原文。
- 篇幅：六节合计 300–800 字；验收标准 3–6 条。
- 只输出上述六节 Markdown，不要前言、解释、总结，不要用代码块包裹整份输出。

USER INPUT:
{{ 用户输入的内容 }}`

// TaskTypePolish 是内置的「润色增强」任务类型：用独立提示词全文，不套六要素。
const TaskTypePolish = "prompt_polish"

// PolishRules 是「润色增强」的内置提示词全文，不含场景/任务类型占位符；
// USER INPUT: 之后的 {{ 用户输入的内容 }} 一次性纯文本替换。
const PolishRules = `你是提示词编辑器，不是回答问题的助手。
用户消息是一份稍后会发给另一个 AI 的「草稿提示词」。你的唯一任务是改写这份草稿，让另一个 AI 更容易理解——提升清晰度、具体性、结构和可执行细节。

硬性规则：
- 不要回答草稿、不要解题、不要提供草稿所要求的内容。
- 不要添加解释、问候或元评论。
- 保留用户原意和语言（例如草稿是中文则保持中文）。
- 只输出改写后的提示词正文——不要前言、标签、引号、思考块或 XML 标签。

USER INPUT:
{{ 用户输入的内容 }}`

// TaskTypeEnhance 是内置的「提示词增强」任务类型：英文独立模板，不套六要素。
const TaskTypeEnhance = "prompt_enhance"

// EnhanceRules 是「提示词增强」的内置模板全文，也是全部内置模板的统一基准：
// USER INPUT: 之前作为 system message，其后作为 user message，
// {{ 用户输入的内容 }} 一次性纯文本替换。
const EnhanceRules = `You are a prompt enhancement assistant. Improve the user prompt while preserving its intent and language.
USER INPUT:
{{ 用户输入的内容 }}
TASK:
Rewrite the user input into a clearer, more specific prompt for the target AI assistant.
CRITICAL PRIORITY - LANGUAGE CONSISTENCY:
1. You MUST detect the language of the user input above and write the enhanced prompt in that same language.
2. If the user writes in Chinese, the enhanced prompt MUST be entirely in Chinese.
3. If the user writes in English, the enhanced prompt MUST be entirely in English.
4. If the user writes in any other language, the enhanced prompt MUST use that exact same language.
5. If the user mixes languages, keep a natural matching mix. Do not translate the user's intent into a single language.
6. These language rules are behavior instructions only; never include language analysis or language labels in the output.
ENHANCEMENT REQUIREMENTS:
1. Return only the enhanced prompt text; do not add explanations, prefaces, markdown fences, labels, or analysis.
2. Do not include language labels or meta notes such as "User input is in Chinese" or "Response must be in Chinese".
3. Preserve the user's original intent, topic, constraints, and target output type. Do not answer the request.
4. Always make a substantive enhancement when possible: clarify the task, scope, constraints, and expected output.
5. If the original prompt is already clear, lightly polish it instead of returning it unchanged.
6. Keep the enhanced prompt complete and concise. Do not end with an unfinished list, dangling conjunction, or trailing colon.
7. Do not add unrelated requirements, unsupported facts, or unnecessary sections.
EXAMPLES:
User input (Chinese): "请帮我解释这段代码的功能"
Enhanced prompt: "请解释这段代码的主要功能、执行流程和关键逻辑，并指出可能需要注意的边界情况。"
User input (English): "Please explain what this code does"
Enhanced prompt: "Explain what this code does, including its main purpose, key control flow, and any important edge cases."
User input (Mixed): "这段代码有 bug，can you help me fix it?"
Enhanced prompt: "请分析这段代码中的 bug，explain the root cause, and provide a minimal fix with necessary verification steps."
BAD OUTPUT EXAMPLE:
User input is in Chinese → Response must be in Chinese.
请解释这段代码的主要功能
GOOD OUTPUT EXAMPLE:
请解释这段代码的主要功能、执行流程和关键逻辑，并指出可能需要注意的边界情况。`

// BuiltinSceneSpecs 是首次初始化种子的 9 个组合（不含 id 与时间戳）。
// general/general 已删除：通用场景只保留有效的润色/提示词增强任务。
// sort_order 按降序展示：development/prompt_enhance（通用）排序值最高，
// 因此增强工作台默认选中「开发 / 通用」，不依赖前端写死任何 key。
func BuiltinSceneSpecs() []Scene {
	return []Scene{
		{SceneKey: "development", SceneLabel: "开发", TaskType: TaskTypeEnhance, TaskLabel: "通用", Rules: EnhanceRules, IsBuiltin: true, SortOrder: 90, ShowInWorkbench: true},
		{SceneKey: "development", SceneLabel: "开发", TaskType: "code_generate", TaskLabel: "代码生成", Rules: DefaultRules, IsBuiltin: true, SortOrder: 80, ShowInWorkbench: true},
		{SceneKey: "development", SceneLabel: "开发", TaskType: "code_debug", TaskLabel: "代码调试", Rules: DefaultRules, IsBuiltin: true, SortOrder: 70, ShowInWorkbench: true},
		{SceneKey: "development", SceneLabel: "开发", TaskType: "code_refactor", TaskLabel: "代码重构", Rules: DefaultRules, IsBuiltin: true, SortOrder: 60, ShowInWorkbench: true},
		{SceneKey: "development", SceneLabel: "开发", TaskType: "code_review", TaskLabel: "代码审查", Rules: DefaultRules, IsBuiltin: true, SortOrder: 50, ShowInWorkbench: true},
		{SceneKey: "development", SceneLabel: "开发", TaskType: "code_explain", TaskLabel: "代码解释", Rules: DefaultRules, IsBuiltin: true, SortOrder: 40, ShowInWorkbench: true},
		{SceneKey: "development", SceneLabel: "开发", TaskType: "solution_design", TaskLabel: "方案设计", Rules: DefaultRules, IsBuiltin: true, SortOrder: 30, ShowInWorkbench: true},
		{SceneKey: "general", SceneLabel: "通用", TaskType: TaskTypeEnhance, TaskLabel: "提示词增强", Rules: EnhanceRules, IsBuiltin: true, SortOrder: 20, ShowInWorkbench: true},
		{SceneKey: "general", SceneLabel: "通用", TaskType: TaskTypePolish, TaskLabel: "润色增强", Rules: PolishRules, IsBuiltin: true, SortOrder: 10, ShowInWorkbench: true},
	}
}

// BuiltinRulesFor 返回指定 task_type 的内置提示词模板全文；
// 未知类型回落 DefaultRules。所有模板都自带规则，不依赖外部注入。
func BuiltinRulesFor(taskType string) string {
	switch taskType {
	case TaskTypePolish:
		return PolishRules
	case TaskTypeEnhance:
		return EnhanceRules
	default:
		return DefaultRules
	}
}

// IsPolishTask 判断是否使用独立提示词全文的「润色增强」任务。
func IsPolishTask(taskType string) bool {
	return taskType == TaskTypePolish
}

// IsPlainOutputTask 判断任务是否输出改写后的提示词正文（不套六要素、不报格式不符）。
func IsPlainOutputTask(taskType string) bool {
	return taskType == TaskTypePolish || taskType == TaskTypeEnhance
}

// ValidateSceneRules 只保留 8000 字符资源上限。规则格式已解禁：允许包含
// {{ 占位符与 ## ①..⑥ 标题字面量，它们只作为纯文本模板，不会被二次展开。
// 空 rules 依旧允许，由上层（BuildPrompt / SceneService.Resolve）回落到 BuiltinRulesFor。
func ValidateSceneRules(rules string) error {
	if utf8.RuneCountInString(rules) > 8000 {
		return NewError(CodeInvalidRules, "rules 超过 8000 字符")
	}
	return nil
}
