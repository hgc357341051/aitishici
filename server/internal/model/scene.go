package model

import "unicode/utf8"

// Scene 是 v2.0 的场景/任务组合。is_builtin 只读，由服务端首次种子写入。
type Scene struct {
	ID         string `json:"id"`
	SceneKey   string `json:"scene_key"`
	SceneLabel string `json:"scene_label"`
	TaskType   string `json:"task_type"`
	TaskLabel  string `json:"task_label"`
	Rules      string `json:"rules"`
	IsBuiltin  bool   `json:"is_builtin"`
	CreatedAt  string `json:"created_at"`
	UpdatedAt  string `json:"updated_at"`
}

// SceneWrite 用于 POST（全字段）与 PATCH（指针区分省略）。
type SceneWrite struct {
	SceneKey   *string `json:"scene_key"`
	SceneLabel *string `json:"scene_label"`
	TaskType   *string `json:"task_type"`
	TaskLabel  *string `json:"task_label"`
	Rules      *string `json:"rules"`
}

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

// DefaultRules 是 SPEC §15.1.2 的内置默认规则集，逐字内置。
const DefaultRules = `1. ① 输入信息：列出完成任务所需的材料、数据与前置条件。用户没给但推断需要的，写「[假设] …」。
2. ② 目标：一句话，动词开头，可验证，不写空泛形容词。
3. ③ 上下文：背景、使用者/读者、运行环境、已知限制。
4. ④ 约束条件：技术栈、规范、禁止事项、边界。无法确定的写「[待确认] …」。
5. ⑤ 输出结构：明确格式、层级、长度与交付物形态。
6. ⑥ 验收标准：每条能用「是/否」判定，写成 "- [ ] …"。
7. 缺失信息处理：不得反问用户。基于场景合理推断，但凡推断必须带 [假设] 或 [待确认]，禁止把推断写成既定事实。
8. 禁止臆造：不得编造 API、库名、版本号或事实；不确定就写 [待确认]。
9. 代码场景（scene=development）额外要求：在「④ 约束条件」写明目标语言/框架版本，用户未指定则写 [假设]；「⑥ 验收标准」必须包含可编译/可运行或边界用例覆盖相关条目。`

// BuiltinSceneSpecs 是首次初始化种子的 7 个组合（不含 id 与时间戳）。
func BuiltinSceneSpecs() []Scene {
	return []Scene{
		{SceneKey: "development", SceneLabel: "开发", TaskType: "code_generate", TaskLabel: "代码生成", Rules: DefaultRules, IsBuiltin: true},
		{SceneKey: "development", SceneLabel: "开发", TaskType: "code_debug", TaskLabel: "代码调试", Rules: DefaultRules, IsBuiltin: true},
		{SceneKey: "development", SceneLabel: "开发", TaskType: "code_refactor", TaskLabel: "代码重构", Rules: DefaultRules, IsBuiltin: true},
		{SceneKey: "development", SceneLabel: "开发", TaskType: "code_review", TaskLabel: "代码审查", Rules: DefaultRules, IsBuiltin: true},
		{SceneKey: "development", SceneLabel: "开发", TaskType: "code_explain", TaskLabel: "代码解释", Rules: DefaultRules, IsBuiltin: true},
		{SceneKey: "development", SceneLabel: "开发", TaskType: "solution_design", TaskLabel: "方案设计", Rules: DefaultRules, IsBuiltin: true},
		{SceneKey: "general", SceneLabel: "通用", TaskType: "general", TaskLabel: "通用", Rules: DefaultRules, IsBuiltin: true},
	}
}

// ValidateSceneRules 只保留 8000 字符资源上限。规则格式已解禁：允许包含
// {{ 占位符与 ## ①..⑥ 标题字面量，它们只作为纯文本注入固定骨架，不会被二次展开。
// 空 rules 依旧允许，由上层（BuildPrompt / SceneService.Resolve）回落到 DefaultRules。
func ValidateSceneRules(rules string) error {
	if utf8.RuneCountInString(rules) > 8000 {
		return NewError(CodeInvalidRules, "rules 超过 8000 字符")
	}
	return nil
}
